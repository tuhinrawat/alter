# Use PolyStrata from Alter Switcher on Windows

Switcher can load Strata on port 8080 or PolyStrata on port 8081. It stops its active model before loading the other engine. Strata is the default, and **Start last Strata model** uses its saved preset. While PolyStrata is running, use its own page or local API. Alter's Chat, Code, and Analytics use the Strata server at port 8080. Open Alter again after switching back.

These steps use `F:\alter` for the source checkout, `F:\Strata` for the active installation, and `F:\PolyStrata` for the optional engine. Finish active Alter tasks before restarting Switcher or changing engines.

## 1. Update and restart Switcher

Paste this block into PowerShell. It updates both Alter checkouts and restarts only Switcher. It works when PowerShell requires signed scripts.

```powershell
git -C F:\alter pull --ff-only origin main
if ($LASTEXITCODE -ne 0) { throw 'Could not update F:\alter.' }

git -C F:\Strata pull --ff-only origin main
if ($LASTEXITCODE -ne 0) { throw 'Could not update F:\Strata.' }

$port = 8091
if (Test-Path 'F:\Strata\alter.json') {
    $cfg = Get-Content 'F:\Strata\alter.json' -Raw | ConvertFrom-Json
    if ($cfg.switcher_port) { $port = [int]$cfg.switcher_port }
}
$base = "http://127.0.0.1:$port"
$old = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
    Select-Object -First 1 -ExpandProperty OwningProcess
if ($old) {
    $status = Invoke-RestMethod "$base/api/status" -TimeoutSec 6
    if ($status.job.busy) { throw 'Wait for Switcher to finish its current action.' }
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$old"
    if ($proc.CommandLine -notlike '*F:\Strata\switcher\switcher.py*') {
        throw 'The Switcher port is used by a different process. Check the active installation.'
    }
    Stop-Process -Id $old -ErrorAction Stop
    Wait-Process -Id $old -ErrorAction SilentlyContinue
}
Start-Process 'F:\Strata\terminal\current\python\pythonw.exe' -ArgumentList 'F:\Strata\switcher\switcher.py' -WorkingDirectory 'F:\Strata\switcher'
$ready = $false
for ($i = 0; $i -lt 20 -and -not $ready; $i++) {
    try { $ready = [bool](Invoke-RestMethod "$base/api/status" -TimeoutSec 6).polystrata }
    catch { Start-Sleep -Milliseconds 250 }
}
if (-not $ready) { throw 'The updated Switcher did not start.' }
Start-Process $base
```

Refresh the Switcher tab with **Ctrl+F5** if you already had it open. Check that **Strata (default)** is selected and your current model is shown under **Running now**.

## 2. Prepare the PolyStrata model

For a fresh install, run the following. This pins the upstream release and prepares **Qwen4-35B-A3B UD-IQ4_XS**, **256K** context, one request at a time, with MTP and text input. The weights take about 32 GB, plus space for the engine and prepared files. The install step leaves the current model serving.

```powershell
git clone --depth 1 --branch v0.2.20-poly.16 https://github.com/simplexai-labs/PolyStrata.git F:\PolyStrata
if ($LASTEXITCODE -ne 0) { throw 'Could not clone PolyStrata.' }
Set-Location F:\PolyStrata
.\START-HERE.bat --family qwen4 --model UD-IQ4_XS --backend cuda --context 262144 `
    --mtp on --parallel 1 --vision no --basinkv --vram-reserve-mib 2048 `
    --host 127.0.0.1 --port 8081 --yes --no-start
if ($LASTEXITCODE -ne 0) { throw 'PolyStrata setup did not finish.' }
```

An existing source checkout can be reused by running the setup command from that folder. If it lives elsewhere, set `polystrata_dir` in the active `F:\Strata\alter.json` and restart Switcher. A context change for a PolyStrata preset is made in PolyStrata setup and then appears in Switcher.

## 3. Verify both directions

1. In Switcher, select **PolyStrata**, choose **Qwen4-35B-A3B UD-IQ4_XS**, and click **Switch**. **Running now** should show **PolyStrata**, **256k**, and **Open PolyStrata**. If load fails, look at the Switcher log under the buttons or `F:\Strata\switcher\polystrata.log`.
2. With PolyStrata loaded, run a text request in PowerShell.

   ```powershell
   $poly = Invoke-RestMethod 'http://127.0.0.1:8081/health'
   $poly | Select-Object loaded, model, max_context
   $body = @{
       model = $poly.model
       messages = @(@{ role = 'user'; content = 'Reply only with READY.' })
       max_tokens = 64
       reasoning_effort = 'none'
   } | ConvertTo-Json -Depth 5
   $reply = Invoke-RestMethod 'http://127.0.0.1:8081/v1/chat/completions' -Method Post -ContentType 'application/json' -Body $body
   $reply.choices[0].message.content
   ```

   Expect `loaded = True`, `max_context = 262144`, and a reply of `READY`.
3. In Switcher, click **Start last Strata model**. If you originally loaded your model outside Switcher and have no saved preset there, choose **Strata → Qwen4 Compact → 256K → Switch**. **Running now** should show **Strata** and **Open Alter**. Open Alter, refresh it with **Ctrl+F5**, and send a short Chat message.

[PolyStrata Qwen4 model documentation](https://github.com/simplexai-labs/PolyStrata/blob/main/docs/models/qwen4.md)
