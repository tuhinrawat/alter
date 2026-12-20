# audio.ps1 - the volume of the speaker or headset Windows uses now.  get | volume <0-100> | mute <0|1>   -> {"volume":35,"mute":false}
param([string]$Do = 'get', [int]$Value = 0)
$ErrorActionPreference = 'Stop'
Add-Type -TypeDefinition @'
using System; using System.Runtime.InteropServices;
[Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IVolume { int a(); int b(); int c(); int d(); int SetLevel(float v, Guid g); int e(); int GetLevel(out float v); int f(); int g(); int h(); int i(); int SetMute([MarshalAs(UnmanagedType.Bool)] bool m, Guid g); int GetMute([MarshalAs(UnmanagedType.Bool)] out bool m); }
[Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IDevice { int Activate(ref Guid id, int ctx, IntPtr p, [MarshalAs(UnmanagedType.IUnknown)] out object o); }
[Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IDevices { int a(); int Default(int flow, int role, out IDevice d); }
[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class Devices { }
public static class Sound {
    static IVolume V() { IDevice d; Marshal.ThrowExceptionForHR(((IDevices)new Devices()).Default(0, 1, out d)); var id = typeof(IVolume).GUID; object o; Marshal.ThrowExceptionForHR(d.Activate(ref id, 23, IntPtr.Zero, out o)); return (IVolume)o; }
    public static int Get() { float v; Marshal.ThrowExceptionForHR(V().GetLevel(out v)); return (int)Math.Round(v * 100); }
    public static void Set(int n) { Marshal.ThrowExceptionForHR(V().SetLevel(Math.Max(0, Math.Min(100, n)) / 100f, Guid.Empty)); }
    public static bool Muted() { bool m; Marshal.ThrowExceptionForHR(V().GetMute(out m)); return m; }
    public static void Mute(bool m) { int r = V().SetMute(m, Guid.Empty); if (r < 0) Marshal.ThrowExceptionForHR(r); }
}
'@
if ($Do -eq 'volume') { [Sound]::Set($Value) } elseif ($Do -eq 'mute') { [Sound]::Mute($Value -ne 0) }
@{ volume = [Sound]::Get(); mute = [Sound]::Muted() } | ConvertTo-Json -Compress
