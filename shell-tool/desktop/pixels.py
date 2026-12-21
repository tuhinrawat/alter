"""pixels.py - what Windows itself can do with a picture, for sight.py: cut it into tiles at full detail, and read its text with Windows' own
OCR (Windows.Media.Ocr: built in, on this PC, about 50 ms a picture, with where each word is).

One PowerShell process stays open and does the work, so a cut or a reading costs milliseconds, not the second PowerShell takes to start.
Pictures go through files in a private temporary folder; nothing leaves the PC.
"""
import json
import os
import shutil
import struct
import subprocess
import tempfile
import threading
import uuid

WORKER = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType = WindowsRuntime]
$as = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Wait($op, $t) { $task = $as.MakeGenericMethod($t).Invoke($null, @($op)); $task.Wait(); $task.Result }
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
function Ocr($path) {
  $f = Wait ([Windows.Storage.StorageFile]::GetFileFromPathAsync($path)) ([Windows.Storage.StorageFile])
  $s = Wait ($f.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
  $d = Wait ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($s)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $b = Wait ($d.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $r = Wait ($engine.RecognizeAsync($b)) ([Windows.Media.Ocr.OcrResult])
  $s.Dispose()
  @($r.Lines | ForEach-Object { @{text = $_.Text; words = @($_.Words | ForEach-Object { @{t = $_.Text; x = $_.BoundingRect.X; y = $_.BoundingRect.Y; w = $_.BoundingRect.Width; h = $_.BoundingRect.Height} })} })
}
function Dark($bmp) {   # mostly dark pictures are read better by Windows' OCR in negative
  $n = 0; $sum = 0
  for ($y = 0; $y -lt $bmp.Height; $y += [Math]::Max(1, [int]($bmp.Height / 24))) { for ($x = 0; $x -lt $bmp.Width; $x += [Math]::Max(1, [int]($bmp.Width / 24))) { $c = $bmp.GetPixel($x, $y); $sum += ($c.R + $c.G + $c.B) / 3; $n++ } }
  ($sum / [Math]::Max(1, $n)) -lt 110
}
while ($true) {
  $line = [Console]::In.ReadLine()
  if ($null -eq $line) { break }
  try {
    $q = $line | ConvertFrom-Json
    if ($q.op -eq 'tiles') {
      $b = [Drawing.Bitmap]::FromFile($q.src); $w = $b.Width; $h = $b.Height; $out = @()
      $tw = [int][Math]::Ceiling($w / $q.cols) + $q.overlap; $th = [int][Math]::Ceiling($h / $q.rows) + $q.overlap
      for ($r = 0; $r -lt $q.rows; $r++) { for ($c = 0; $c -lt $q.cols; $c++) {
        $x = [Math]::Max(0, [Math]::Min([int]($c * $w / $q.cols) - [int]($q.overlap / 2), $w - $tw)); $y = [Math]::Max(0, [Math]::Min([int]($r * $h / $q.rows) - [int]($q.overlap / 2), $h - $th))
        $t = $b.Clone((New-Object Drawing.Rectangle $x, $y, ([Math]::Min($tw, $w)), ([Math]::Min($th, $h))), $b.PixelFormat)
        $p = Join-Path $q.dir ("tile-$r-$c.png"); $t.Save($p, [Drawing.Imaging.ImageFormat]::Png); $t.Dispose()
        $out += @{path = $p; x = $x; y = $y; w = [Math]::Min($tw, $w); h = [Math]::Min($th, $h)} } }
      $b.Dispose()
      @{ok = $true; tiles = $out} | ConvertTo-Json -Compress -Depth 5
    } elseif ($q.op -eq 'ocr') {
      $src = $q.src; $neg = $false
      $b = [Drawing.Bitmap]::FromFile($src)
      if ($false) {                                      # measured: in negative it read dark screens worse (6/30 against 11/30)
        $neg = $true; $inv = New-Object Drawing.Bitmap $b.Width, $b.Height; $g = [Drawing.Graphics]::FromImage($inv)
        $m = New-Object Drawing.Imaging.ColorMatrix
        $m.Matrix00 = -1; $m.Matrix11 = -1; $m.Matrix22 = -1; $m.Matrix33 = 1; $m.Matrix44 = 1; $m.Matrix40 = 1; $m.Matrix41 = 1; $m.Matrix42 = 1
        $ia = New-Object Drawing.Imaging.ImageAttributes; [void]$ia.SetColorMatrix($m)
        [void]$g.DrawImage($b, (New-Object Drawing.Rectangle 0, 0, $b.Width, $b.Height), 0, 0, $b.Width, $b.Height, [Drawing.GraphicsUnit]::Pixel, $ia); $g.Dispose()
        $src = Join-Path $q.dir 'negative.png'; $inv.Save($src, [Drawing.Imaging.ImageFormat]::Png); $inv.Dispose()
      }
      $b.Dispose()
      $sw = [Diagnostics.Stopwatch]::StartNew(); $lines = @(Ocr $src); $sw.Stop()
      @{ok = $true; ms = $sw.ElapsedMilliseconds; negative = $neg; lines = $lines} | ConvertTo-Json -Compress -Depth 6
    } else { @{ok = $false; error = 'unknown op'} | ConvertTo-Json -Compress }
  } catch { @{ok = $false; error = "$($_.Exception.Message)"} | ConvertTo-Json -Compress }
}
"""
lock = threading.Lock()
_proc = None


class PixelsError(Exception):
    pass


def size(png):
    """(width, height) of PNG bytes, from the header."""
    if png[:8] != b"\x89PNG\r\n\x1a\n":
        raise PixelsError("not a PNG picture")
    return struct.unpack(">II", png[16:24])


def _worker():
    global _proc
    if _proc is None or _proc.poll() is not None:
        script = os.path.join(tempfile.gettempdir(), "alter-pixels-worker.ps1")
        with open(script, "w", encoding="utf-8-sig") as f:              # its own file, so that its input is free for the requests
            f.write(WORKER)
        _proc = subprocess.Popen(["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return _proc


def _ask(q, timeout=60):
    with lock:
        p = _worker()
        p.stdin.write(json.dumps(q) + "\n")
        p.stdin.flush()
        box = {}
        t = threading.Thread(target=lambda: box.update(line=p.stdout.readline()), daemon=True)
        t.start()
        t.join(timeout)
        line = box.get("line")
        if not line:
            p.kill()
            raise PixelsError("Windows' picture helper did not answer")
    try:
        d = json.loads(line, strict=False)                         # OCR text may hold control characters
    except ValueError:
        raise PixelsError("Windows' picture helper gave no answer it could read: " + line.strip()[:200]) from None
    if not d.get("ok"):
        raise PixelsError(d.get("error") or "failed")
    return d


class Folder:
    """A private temporary folder for one picture's files, removed afterwards."""
    def __enter__(self):
        self.path = tempfile.mkdtemp(prefix="alter-pixels-")
        return self.path

    def __exit__(self, *a):
        shutil.rmtree(self.path, ignore_errors=True)


def tiles(png, cols, rows, overlap=48):
    """The picture cut into cols x rows tiles at full detail, overlapping a little. -> [(png bytes, x, y, w, h)]"""
    with Folder() as d:
        src = os.path.join(d, f"{uuid.uuid4().hex}.png")
        with open(src, "wb") as f:
            f.write(png)
        out = _ask({"op": "tiles", "src": src, "dir": d, "cols": cols, "rows": rows, "overlap": overlap})["tiles"]
        if isinstance(out, dict):
            out = [out]
        res = []
        for t in out:
            with open(t["path"], "rb") as f:
                res.append((f.read(), t["x"], t["y"], t["w"], t["h"]))
        return res


def ocr(png):
    """Windows' OCR of the picture: {"text": all lines, "lines": [{"text", "words": [{"t", "x", "y", "w", "h"}]}], "ms", "negative"}"""
    with Folder() as d:
        src = os.path.join(d, f"{uuid.uuid4().hex}.png")
        with open(src, "wb") as f:
            f.write(png)
        r = _ask({"op": "ocr", "src": src, "dir": d})
    lines = r.get("lines") or []
    if isinstance(lines, dict):
        lines = [lines]
    for ln in lines:
        if isinstance(ln.get("words"), dict):
            ln["words"] = [ln["words"]]
    return {"text": "\n".join(ln.get("text", "") for ln in lines), "lines": lines, "ms": r.get("ms"), "negative": r.get("negative")}


def find(png, words):
    """Where a short text is in the picture, by Windows' OCR: [(fx, fy)] as fractions of the picture, one per place it is written."""
    w, h = size(png)
    want = [x.casefold() for x in str(words).split()]
    if not want:
        return []
    hits = []
    for ln in ocr(png)["lines"]:
        ws = ln.get("words") or []
        for i in range(len(ws) - len(want) + 1):
            if all(ws[i + k]["t"].casefold().strip(".,:;!?\"'()") == want[k].strip(".,:;!?\"'()") for k in range(len(want))):
                a, b = ws[i], ws[i + len(want) - 1]
                hits.append(((a["x"] + b["x"] + b["w"]) / 2 / w, (a["y"] + a["h"] / 2) / h))
    return hits
