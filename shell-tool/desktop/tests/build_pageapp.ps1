# build_pageapp.ps1 - compiles AlterPageTest.exe, a dummy window around a web page (as WhatsApp is), for testing Alter's desktop helper.
# Uses Microsoft's signed WebView2 files if some program on this PC brought them; exit code 3 if none did. Nothing is downloaded.
param([Parameter(Mandatory = $true)][string]$Out, [string]$From = '')
$ErrorActionPreference = 'Stop'
$dir = Split-Path -Parent $Out
if (-not $From) { foreach ($d in "$env:ProgramFiles\Microsoft Office\root\Office16\ADDINS\Microsoft Power Query for Excel Integrated\bin", "$env:ProgramFiles\Logi\LogiPluginService") { if (Test-Path -LiteralPath "$d\Microsoft.Web.WebView2.WinForms.dll") { $From = $d; break } } }
if (-not $From) { exit 3 }
foreach ($f in 'Microsoft.Web.WebView2.Core.dll', 'Microsoft.Web.WebView2.WinForms.dll', 'WebView2Loader.dll') {
    $s = Get-AuthenticodeSignature -LiteralPath "$From\$f"; if ($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notmatch 'O=Microsoft Corporation') { exit 3 }
    Copy-Item -LiteralPath "$From\$f" -Destination $dir
}
Add-Type -OutputAssembly $Out -OutputType WindowsApplication -ReferencedAssemblies 'System.Windows.Forms', 'System.Drawing', "$dir\Microsoft.Web.WebView2.Core.dll", "$dir\Microsoft.Web.WebView2.WinForms.dll" -TypeDefinition @'
using System; using System.Drawing; using System.Windows.Forms; using System.Runtime.InteropServices; using Microsoft.Web.WebView2.WinForms; using Microsoft.Web.WebView2.Core;
public class PageForm : Form {
    const string Html = @"<!doctype html><title>Page</title><style>body{font:16px Segoe UI;background:linear-gradient(90deg,#fed,#def)}</style><h1>Chats</h1><button id=f aria-pressed=false>Unread</button> <button id=b>Go dark</button><div id=l role=grid></div><script>
      const l=document.getElementById('l'),f=document.getElementById('f');
      function draw(n){l.innerHTML=Array.from({length:n},()=>'<div role=row><div role=gridcell tabindex=0>&nbsp;</div></div>').join('');requestAnimationFrame(()=>requestAnimationFrame(()=>{[...l.querySelectorAll('[role=gridcell]')].forEach((c,i)=>c.textContent=(f.ariaPressed=='true'?'Unread chat ':'Chat ')+(i+1))}))}
      f.onclick=()=>{setTimeout(()=>{f.ariaPressed=f.ariaPressed=='true'?'false':'true';l.innerHTML='';setTimeout(()=>draw(f.ariaPressed=='true'?3:12),300)},1200)};
      document.getElementById('b').onclick=()=>{const c=document.createElement('div');c.style='position:fixed;inset:0;background:#000';document.body.append(c);setTimeout(()=>c.remove(),1200)};draw(12)</script>";
    protected override bool ShowWithoutActivation { get { return true; } }
    protected override CreateParams CreateParams { get { var c = base.CreateParams; c.ExStyle |= 0x08000000; return c; } }       // never takes the keyboard
    public PageForm(string data) {
        Text = "Alter page test"; ClientSize = new Size(700, 600); StartPosition = FormStartPosition.Manual; Location = new Point(80, 80);
        var v = new WebView2 { Dock = DockStyle.Fill, CreationProperties = new CoreWebView2CreationProperties { UserDataFolder = data } }; Controls.Add(v);
        v.CoreWebView2InitializationCompleted += (s, e) => { if (!e.IsSuccess) { Console.Out.WriteLine("failed"); Console.Out.Flush(); return; } v.NavigateToString(Html); };
        v.NavigationCompleted += delegate { Console.Out.WriteLine("ready " + Handle.ToInt64()); Console.Out.Flush(); };
        Shown += async delegate { await v.EnsureCoreWebView2Async(null); };
    }
    [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr v);
    [STAThread] public static void Main(string[] a) { SetProcessDpiAwarenessContext(new IntPtr(-4)); Application.EnableVisualStyles(); Application.Run(new PageForm(a[0])); }
}
'@
