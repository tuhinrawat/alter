# helper.ps1 - Alter's native Windows "hands and eyes" (no install, no admin): one JSON request per line on stdin, one JSON
# answer per line on stdout. Started and supervised by desktop.py; it never decides anything and never asks for approval.
#   {"id":1,"op":"windows"}                                   open windows: hwnd, app, title, blocked
#   {"id":2,"op":"read","hwnd":123}                           the window's controls: ref, role, name, value, enabled, actions
#   {"id":3,"op":"shot","hwnd":123,"path":"C:\\x.png"}        a picture of that window only (not what covers it)
#   {"id":4,"op":"act","ref":"s2e7","action":"press|set_text|set_number|choose|open|close|scroll","text":"...","number":5,"dir":"down","item":"Large",
#    "role":"Button","name":"Save"}                           -> done, finished, now (the value read back), as_asked (true, false, or null: nothing to read)
#   {"id":9,"op":"look","hwnd":123}  "spot"  "click_at"       by sight: the window's picture, what is at a point, a click at a point (fx, fy: 0..1)
#   {"id":5,"op":"apps"}                                      installed apps Alter may open, by name
#   {"id":6,"op":"launch","name":"Calculator"}                starts one of those (never a path or arguments) and finds its window
#   {"id":7,"op":"show","hwnd":123}                           a minimized window comes back, behind the others and without taking the keyboard
#   {"id":10,"op":"tuck"}                                    windows that came back this way are minimized again, unless the person is using them
#   {"id":8,"op":"shape","hwnd":123}                          are the controls still the ones of the last read? (values do not count)
# Controls are used through UI Automation patterns, so the mouse and keyboard are not touched. Acting goes through
# Windows' newer automation interface with AutoSetFocus off, because the .NET one brings the app to the front and what the person is
# typing would land in it. A list or menu does not stay open in the background, so choosing from one is a single action. role and name are what the
# person approved: if the control is no longer that, its value has changed since, or the window has moved to another document,
# nothing happens. An action is never repeated here: when it is not known whether it happened, the answer says so ("unclear").
# Refused here whatever the caller says: the apps in Blocked (they could get around Alter's approvals) and password fields.
$ErrorActionPreference = 'Stop'
$refs = 'UIAutomationClient', 'UIAutomationTypes', 'WindowsBase', 'System.Drawing', 'System.Web.Extensions', 'System.Core', 'Microsoft.CSharp'
# the interface's definitions, made once from Windows' own UIAutomationCore.dll and kept next to this file (not in the repository)
$core = "$env:windir\System32\UIAutomationCore.dll"
$uia = Join-Path $PSScriptRoot ('cache\Uia-' + (Get-Item $core).VersionInfo.FileVersionRaw + '.dll')
if (-not (Test-Path -LiteralPath $uia)) {
    Add-Type -TypeDefinition @'
using System; using System.IO; using System.Reflection; using System.Runtime.InteropServices;
public class AlterNoSink : ITypeLibImporterNotifySink { public void ReportEvent(ImporterEventKind k, int c, string m) { } public Assembly ResolveRef(object t) { return null; } }
public static class AlterTypes {
    [DllImport("oleaut32.dll", CharSet = CharSet.Unicode, PreserveSig = false)] static extern void LoadTypeLibEx(string f, int kind, [MarshalAs(UnmanagedType.Interface)] out object lib);
    public static void Make(string from, string to) {
        object lib; LoadTypeLibEx(from, 2, out lib);
        string dir = Path.Combine(Path.GetDirectoryName(to), Guid.NewGuid().ToString("N")); Directory.CreateDirectory(dir);
        string home = Environment.CurrentDirectory;
        try {                                                                    // made aside and moved in whole: two helpers may start together
            Environment.CurrentDirectory = dir;
            new TypeLibConverter().ConvertTypeLibToAssembly(lib, Path.Combine(dir, "Uia.dll"), 0, new AlterNoSink(), null, null, "Uia", null).Save("Uia.dll");
            try { File.Move(Path.Combine(dir, "Uia.dll"), to); } catch (IOException) { if (!File.Exists(to)) throw; }
        } finally { Environment.CurrentDirectory = home; Directory.Delete(dir, true); }
    }
}
'@
    [AlterTypes]::Make($core, $uia)
}
[void][Reflection.Assembly]::LoadFrom($uia)
$refs += $uia
Add-Type -ReferencedAssemblies $refs -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Automation;

public static class AlterDesk {
    [DllImport("user32.dll")] static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out RECT r);
    [DllImport("user32.dll")] static extern bool IsWindow(IntPtr h);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
    [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr v);
    delegate bool EnumProc(IntPtr h, IntPtr l);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc f, IntPtr l);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr h, uint flags);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder s, int max);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int max);
    [DllImport("user32.dll")] static extern IntPtr GetParent(IntPtr h);
    [DllImport("user32.dll")] static extern int GetDlgCtrlID(IntPtr h);
    [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr h, int index);
    [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr h, uint msg, IntPtr w, IntPtr l);
    [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr h, EnumProc f, IntPtr l);
    [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr h, int how);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll", CharSet = CharSet.Unicode, EntryPoint = "SendMessageW")] static extern IntPtr SendText(IntPtr h, uint msg, IntPtr w, StringBuilder l);
    [DllImport("kernel32.dll")] static extern IntPtr OpenProcess(uint access, bool inherit, uint pid);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern int GetApplicationUserModelId(IntPtr process, ref uint length, StringBuilder id);
    static string Title(IntPtr h) { var s = new StringBuilder(512); GetWindowText(h, s, 512); return s.ToString(); }
    [StructLayout(LayoutKind.Sequential)] struct RECT { public int L, T, R, B; }

    const int MaxControls = 250;
    static readonly HashSet<string> Blocked = new HashSet<string>(StringComparer.OrdinalIgnoreCase) {
        // terminals, editors with terminals and script hosts: a command must go through the Run / Deny card
        "powershell", "pwsh", "powershell_ise", "cmd", "conhost", "OpenConsole", "WindowsTerminal", "wsl", "wslhost", "mintty", "bash",
        "Code", "Cursor", "devenv", "rider64", "pycharm64", "idea64", "wscript", "cscript", "mshta", "python", "pythonw", "node",
        // browsers (Alter's own page with its approval buttons lives there) and Claude
        "chrome", "msedge", "msedgewebview2", "firefox", "brave", "opera", "vivaldi", "arc", "claude",
        // Windows itself: the shell, settings, policy, sign-in and security prompts
        "explorer", "SystemSettings", "ApplicationFrameHost", "StartMenuExperienceHost", "SearchHost", "ShellExperienceHost", "taskmgr",
        "regedit", "mmc", "control", "msconfig", "gpedit", "services", "consent", "CredentialUIBroker", "LockApp", "LogonUI",
        "SecurityHealthSystray", "SecHealthUI", "msiexec", "rundll32",
        // password managers
        "1Password", "Bitwarden", "KeePass", "KeePassXC", "LastPass", "Dashlane", "keepersecurity", "NordPass", "ProtonPass",
        // buying, other computers, other automation
        "WinStore.App", "mstsc", "quickassist", "PAD.Console.Host", "studio64", "chrome_proxy", "msedge_proxy", "git-bash", "git-cmd", "git-gui",
        "tailscale-ipn", "wslsettings", "winpath", "LM Studio", "ollama", "ollama app",
        // disks, drivers, overclocking and stress tests: a wrong press here can damage data or hardware
        "partitionwizard", "EPMUI", "npe", "dfrgui", "cleanmgr", "RecoveryDrive", "RadeonSoftware", "AMDInstallManager", "NVIDIA App", "nvcplui",
        "MSIAfterburner", "FurMark", "FurMark_GUI", "ArmouryCrate", "PCManager", "MSPCManager"
    };

    // apps that keep several documents in tabs: only the one in front exists for Alter, the others are not even listed
    static readonly HashSet<string> DocumentTabs = new HashSet<string>(StringComparer.OrdinalIgnoreCase) { "Notepad", "notepad++", "Acrobat", "AcroRd32", "Obsidian", "Typora" };

    class Known { public AutomationElement El; public IntPtr Hwnd; public string Role, Name, Title, Raw; public bool Password; }
    static readonly Dictionary<string, Known> refs = new Dictionary<string, Known>();
    static int snap = 0;

    class Refuse : Exception { public string Code; public Refuse(string code, string msg) : base(msg) { Code = code; } }

    static string ProcessName(uint pid) {
        if (pid == 0) throw new Refuse("gone", "that window is closed");
        try { using (var p = Process.GetProcessById((int)pid)) return p.ProcessName; }
        catch (ArgumentException) { throw new Refuse("gone", "that window is closed"); }
    }
    // Calculator, Clock and similar run inside a frame that belongs to Windows: the app is the process of the part inside it.
    // While that part is not there (starting, minimized) the frame keeps its own name, which is blocked: Settings uses it too.
    static uint PidOf(IntPtr h) {
        uint pid; GetWindowThreadProcessId(h, out pid); uint inner = 0, frame = pid;
        if (pid != 0 && ProcessName(pid) == "ApplicationFrameHost")
            EnumChildWindows(h, delegate(IntPtr c, IntPtr l) {
                var b = new StringBuilder(64); GetClassName(c, b, 64); uint q; GetWindowThreadProcessId(c, out q);
                if (b.ToString() == "Windows.UI.Core.CoreWindow" && q != 0 && q != frame) { inner = q; return false; }
                return true;
            }, IntPtr.Zero);
        return inner != 0 ? inner : pid;
    }
    static string AppOf(IntPtr h) { return ProcessName(PidOf(h)); }
    static IntPtr Window(object v) {
        IntPtr h = new IntPtr(Convert.ToInt64(v));
        if (!IsWindow(h)) throw new Refuse("gone", "that window is closed");
        string app = AppOf(h);
        if (Blocked.Contains(app)) throw new Refuse("blocked", app + " is blocked: Alter never reads or controls it");
        return h;
    }
    static string Role(AutomationElement e) { return e.Current.ControlType.ProgrammaticName.Replace("ControlType.", ""); }
    static string Cut(string s, int n) { s = s ?? ""; return s.Length > n ? s.Substring(0, n) + "..." : s; }
    static bool Has(AutomationElement e, AutomationPattern p, out object o) { return e.TryGetCurrentPattern(p, out o); }

    // a document's "not saved yet" mark comes and goes with every change; it is still the same document
    static string Doc(string title) { return title.Trim().Trim('*', '\u25CF', '\u2022').Trim(); }
    static string Num(double d) { return Math.Round(d, 6).ToString(CultureInfo.InvariantCulture); }
    static bool Same(string a, string b) { return Lines(a) == Lines(b); }
    static string Lines(string s) { return (s ?? "").Replace("\r\n", "\n").Replace('\r', '\n'); }
    // what the control holds now, as text: field text, number, On/Off, selected, or null when there is nothing to read
    static string Raw(AutomationElement e) {
        object o;
        if (Has(e, TogglePattern.Pattern, out o)) return ((TogglePattern)o).Current.ToggleState.ToString();
        if (Has(e, SelectionItemPattern.Pattern, out o)) return ((SelectionItemPattern)o).Current.IsSelected ? "selected" : "not selected";
        if (Number(e, out o)) return Num(((RangeValuePattern)o).Current.Value);
        if (Has(e, ValuePattern.Pattern, out o)) return ((ValuePattern)o).Current.Value ?? "";
        if (e.Current.ControlType == ControlType.ComboBox && Has(e, SelectionPattern.Pattern, out o)) {        // a pick-only drop-down
            var s = ((SelectionPattern)o).Current.GetSelection(); if (s.Length == 1) return s[0].Current.Name ?? "";
        }
        return null;
    }
    // sliders, number boxes and progress bars; a scroll bar also has a "value", but that is scrolling
    static bool Number(AutomationElement e, out object o) { o = null; return e.Current.ControlType != ControlType.ScrollBar && Has(e, RangeValuePattern.Pattern, out o); }
    static string Scrolled(ScrollPattern p) {
        var c = p.Current; var s = new List<string>();
        if (c.VerticallyScrollable) s.Add(Math.Round(c.VerticalScrollPercent) + "% down");
        if (c.HorizontallyScrollable) s.Add(Math.Round(c.HorizontalScrollPercent) + "% across");
        return string.Join(", ", s.ToArray());
    }

    static object Windows() {
        var list = new List<object>();
        foreach (AutomationElement w in AutomationElement.RootElement.FindAll(TreeScope.Children, Condition.TrueCondition)) {
            try {
                IntPtr h = new IntPtr(w.Current.NativeWindowHandle);
                string title = w.Current.Name;
                if (h == IntPtr.Zero || string.IsNullOrEmpty(title)) continue;
                string app = AppOf(h); bool b = Blocked.Contains(app);
                // a blocked app's title can be private (a page, a document): only its name is given
                list.Add(new { hwnd = h.ToInt64(), app = app, title = b ? "" : Cut(title, 200), blocked = b, minimized = IsIconic(h) });
            } catch (ElementNotAvailableException) { } catch (Refuse) { }
        }
        return new { windows = list };
    }

    class App { public string Name, Id, Exe; }
    static List<App> apps; static DateTime appsAt;
    static readonly string[] NotStoreApps = { "Microsoft.WindowsTerminal", "Microsoft.PowerShell", "windows.", "MicrosoftWindows.", "Microsoft.WindowsStore", "Microsoft.SecHealthUI",
        "Microsoft.MicrosoftEdge", "PythonSoftwareFoundation", "CanonicalGroup", "Claude_", "Microsoft.PowerAutomate", "MicrosoftCorporationII.", "Microsoft.MicrosoftPCManager", "NVIDIACorp.", "B9ECED6F." };
    static readonly HashSet<string> WindowsFolder = new HashSet<string>(StringComparer.OrdinalIgnoreCase) { "notepad", "mspaint", "charmap", "calc", "win32calc", "write" };
    // the Start menu's apps, without links, documents, games, uninstallers, Windows' own tools and everything in Blocked
    static List<App> Apps() {
        if (apps != null && DateTime.UtcNow - appsAt < TimeSpan.FromMinutes(5)) return apps;
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("Shell.Application"));
        var list = new SortedDictionary<string, App>(StringComparer.OrdinalIgnoreCase);
        string win = Environment.GetFolderPath(Environment.SpecialFolder.Windows) + "\\";
        foreach (dynamic i in shell.NameSpace("shell:AppsFolder").Items()) {
            string name = (string)i.Name, id = (string)i.Path, to = i.ExtendedProperty("System.Link.TargetParsingPath") as string, exe = null;
            if (string.IsNullOrEmpty(name) || string.IsNullOrEmpty(id) || list.ContainsKey(name)) continue;
            if (System.Text.RegularExpressions.Regex.IsMatch(name, "uninstall|reset|command prompt|updater|error report", System.Text.RegularExpressions.RegexOptions.IgnoreCase)) continue;
            if (string.IsNullOrEmpty(to)) {
                if (id.IndexOf('!') < 0 || Array.Exists(NotStoreApps, x => id.StartsWith(x, StringComparison.OrdinalIgnoreCase))) continue;
            } else {
                if (!to.EndsWith(".exe", StringComparison.OrdinalIgnoreCase) || to.IndexOf("://") >= 0) continue;
                exe = Path.GetFileNameWithoutExtension(to);
                if (Blocked.Contains(exe) || exe.StartsWith("unins", StringComparison.OrdinalIgnoreCase) || exe.Equals("setup", StringComparison.OrdinalIgnoreCase)) continue;
                if (to.StartsWith(win, StringComparison.OrdinalIgnoreCase) && !WindowsFolder.Contains(exe)) continue;
            }
            list[name] = new App { Name = name, Id = id, Exe = exe };
        }
        apps = new List<App>(list.Values); appsAt = DateTime.UtcNow;
        return apps;
    }
    static string StoreId(uint pid) {
        IntPtr p = OpenProcess(0x1000, false, pid); if (p == IntPtr.Zero) return "";
        try { uint n = 512; var b = new StringBuilder(512); return GetApplicationUserModelId(p, ref n, b) == 0 ? b.ToString() : ""; } finally { CloseHandle(p); }
    }
    static List<IntPtr> TopWindows() {
        var l = new List<IntPtr>();
        EnumWindows(delegate(IntPtr w, IntPtr x) { if (IsWindowVisible(w) && GetAncestor(w, 3) == w && Title(w).Length > 0) l.Add(w); return true; }, IntPtr.Zero);
        return l;
    }
    static bool Belongs(IntPtr h, App a) {
        try {
            uint pid = PidOf(h); string name = ProcessName(pid);
            if (Blocked.Contains(name)) return false;
            return a.Exe != null ? name.Equals(a.Exe, StringComparison.OrdinalIgnoreCase) : StoreId(pid).Split('!')[0].Equals(a.Id.Split('!')[0], StringComparison.OrdinalIgnoreCase);
        } catch (Refuse) { return false; }
    }
    static object Launch(string name) {
        App a = Apps().Find(x => x.Name.Equals(name, StringComparison.OrdinalIgnoreCase));
        if (a == null) throw new Refuse("noapp", "no app called \"" + name + "\" that Alter may open");
        var before = new HashSet<IntPtr>(TopWindows());
        // started by Windows itself, as from the Start menu: not a child of Alter, and without extra rights
        using (Process.Start(new ProcessStartInfo("explorer.exe", "\"shell:AppsFolder\\" + a.Id + "\"") { UseShellExecute = false })) { }
        var t = Stopwatch.StartNew(); IntPtr found = IntPtr.Zero; bool isNew = false;
        while (t.ElapsedMilliseconds < 20000) {
            var mine = TopWindows().FindAll(w => Belongs(w, a));
            found = mine.Find(w => !before.Contains(w)); isNew = found != IntPtr.Zero;
            if (isNew) break;
            // an app that was already open may just come to the front instead of opening a second window
            if (t.ElapsedMilliseconds > 3000 && mine.Count > 0) { IntPtr f = GetForegroundWindow(); found = mine.Contains(f) ? f : mine[0]; break; }
            Thread.Sleep(50);
        }
        if (found == IntPtr.Zero) throw new Refuse("nowindow", a.Name + " was started, but no window of it has appeared that Alter may use");
        string app = AppOf(found);
        return new { hwnd = found.ToInt64(), app = app, title = Cut(Title(found), 200), isNew = isNew, documents = DocumentTabs.Contains(app) };
    }

    // what can be pressed or filled in, without values: changes when a dialog, menu or other page appears
    static readonly Dictionary<IntPtr, HashSet<string>> shapes = new Dictionary<IntPtr, HashSet<string>>();
    static bool SameShape(IntPtr h) {
        HashSet<string> was; if (!shapes.TryGetValue(h, out was)) return false;
        var now = new HashSet<string>();
        foreach (AutomationElement e in Found(h)) {
            try {
                object o; if (e.Current.ControlType == ControlType.Text) continue;       // Calculator's display can be pressed, and changes with every key
                if (Has(e, InvokePattern.Pattern, out o) || Has(e, TogglePattern.Pattern, out o) || Has(e, SelectionItemPattern.Pattern, out o) || Has(e, ValuePattern.Pattern, out o) || Has(e, ExpandCollapsePattern.Pattern, out o))
                    now.Add(Role(e) + "|" + Cut(e.Current.Name, 160));
            } catch (ElementNotAvailableException) { }
        }
        return now.IsSubsetOf(was);
    }

    // Some apps are a shell around a web page (WhatsApp, for one). The page is drawn by a helper process of the app, in a window of its own that
    // Windows does not list below the app's: without it only the frame is seen. Taken only if that process was started by this very app and
    // the page lies inside this window.
    [StructLayout(LayoutKind.Sequential)] struct PBI { public IntPtr Exit, Peb, Mask, Prio, Pid, Parent; }
    [DllImport("ntdll.dll")] static extern int NtQueryInformationProcess(IntPtr p, int kind, ref PBI i, int size, out int got);
    static uint ParentOf(uint pid) {
        IntPtr p = OpenProcess(0x1000, false, pid); if (p == IntPtr.Zero) return 0;
        try { var i = new PBI(); int got; return NtQueryInformationProcess(p, 0, ref i, Marshal.SizeOf(typeof(PBI)), out got) == 0 ? (uint)i.Parent.ToInt64() : 0; } finally { CloseHandle(p); }
    }
    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int w, int t, uint flags);
    static readonly HashSet<IntPtr> back = new HashSet<IntPtr>(), noPage = new HashSet<IntPtr>();
    static void Back(IntPtr h) {
        if (!IsIconic(h)) return;
        ShowWindow(h, 4); SetWindowPos(h, new IntPtr(1), 0, 0, 0, 0, 0x13);       // shown without the keyboard, then behind the others: not moved, sized or activated
        back.Add(h); noPage.Remove(h);
    }
    static object Tuck() {
        int n = 0; foreach (IntPtr h in back) if (IsWindow(h) && !IsIconic(h) && GetForegroundWindow() != h) { ShowWindow(h, 7); n++; }
        back.Clear(); return new { tucked = n };
    }
    static List<IntPtr> Pages(IntPtr h) {
        var t = Stopwatch.StartNew(); bool shell; List<IntPtr> p;
        // a window that has just come back needs a moment to put its page in place; one without such a page is waited for only once
        while ((p = PagesNow(h, out shell)).Count == 0 && shell && !IsIconic(h) && !noPage.Contains(h)) { if (t.ElapsedMilliseconds > 2000) noPage.Add(h); else Thread.Sleep(50); }
        return p;
    }
    // an app around a web page shows a change later than other apps, most of all while its window is hidden
    static bool IsPage(IntPtr h) {
        bool page = false; EnumChildWindows(h, delegate(IntPtr c, IntPtr l) { page = ClassOf(c).StartsWith("chrome_widgetwin_"); return !page; }, IntPtr.Zero); return page;
    }
    // nothing but one colour below the title bar: the page has not been drawn (yet)
    static bool Blank(Bitmap b) {
        var n = new Dictionary<int, int>(); int all = 0, most = 0, top = Math.Min(70, b.Height / 4);
        for (int i = 1; i < 40; i++) for (int j = 1; j < 30; j++) { int c = b.GetPixel(b.Width * i / 40, top + (b.Height - top) * j / 30).ToArgb(); int k; n.TryGetValue(c, out k); n[c] = k + 1; most = Math.Max(most, k + 1); all++; }
        return most > all * 0.985;
    }
    static void Draw(IntPtr h, Bitmap bmp) {
        using (var g = Graphics.FromImage(bmp)) {
            IntPtr dc = g.GetHdc(); bool ok; try { ok = PrintWindow(h, dc, 2); } finally { g.ReleaseHdc(dc); }
            if (!ok) throw new Refuse("shot", "Windows could not draw that window");
        }
    }
    static List<IntPtr> PagesNow(IntPtr h, out bool isShell) {
        var pages = new List<IntPtr>(); bool shell = false; uint app = PidOf(h);
        EnumChildWindows(h, delegate(IntPtr c, IntPtr l) { uint q; GetWindowThreadProcessId(c, out q); if (q == app && ClassOf(c) == "chrome_widgetwin_0") shell = true; return !shell; }, IntPtr.Zero);
        isShell = shell;
        if (!shell || IsIconic(h)) return pages;
        RECT a; GetWindowRect(h, out a);
        EnumWindows(delegate(IntPtr w, IntPtr l) {
            if (ClassOf(w) != "chrome_widgetwin_1") return true;
            RECT r; GetWindowRect(w, out r); if (r.R - r.L < 40 || r.B - r.T < 40 || r.L < a.L - 12 || r.T < a.T - 12 || r.R > a.R + 12 || r.B > a.B + 12) return true;
            uint q; GetWindowThreadProcessId(w, out q);
            try { if (ProcessName(q) == "msedgewebview2" && ParentOf(q) == app) pages.Add(w); } catch (Refuse) { }
            return true;
        }, IntPtr.Zero);
        return pages;
    }

    static List<AutomationElement> Found(IntPtr h) {
        var cond = new AndCondition(new PropertyCondition(AutomationElement.IsControlElementProperty, true),
                                    new PropertyCondition(AutomationElement.IsOffscreenProperty, false));
        var found = new List<AutomationElement>();
        foreach (AutomationElement e in AutomationElement.FromHandle(h).FindAll(TreeScope.Descendants, cond)) found.Add(e);
        // menus and dialogs this window has open are windows of their own, owned by it (never the app's other main windows)
        var own = new List<IntPtr>();
        EnumWindows(delegate(IntPtr w, IntPtr l) { if (w != h && IsWindowVisible(w) && GetAncestor(w, 3) == h) own.Add(w); return true; }, IntPtr.Zero);
        foreach (IntPtr w in own) {
            try { foreach (AutomationElement e in AutomationElement.FromHandle(w).FindAll(TreeScope.Descendants, cond)) found.Add(e); }
            catch (ElementNotAvailableException) { }
        }
        foreach (IntPtr w in Pages(h)) {
            var t = Stopwatch.StartNew(); int last = -1;
            while (true) {                                      // the page only starts to describe itself when it is first asked: wait until that is complete
                try {
                    var got = AutomationElement.FromHandle(w).FindAll(TreeScope.Descendants, cond);
                    if ((got.Count > 5 && got.Count == last) || t.ElapsedMilliseconds > 2500 || (got.Count > 5 && pagesSeen.Contains(w))) { foreach (AutomationElement e in got) found.Add(e); if (got.Count > 5) pagesSeen.Add(w); break; }
                    last = got.Count;
                } catch (ElementNotAvailableException) { break; }
                Thread.Sleep(120);
            }
        }
        return found;
    }
    static readonly HashSet<IntPtr> pagesSeen = new HashSet<IntPtr>();

    static object Read(IntPtr h) {
        Back(h);                                                // the person may have minimized it in the meantime
        AutomationElement root = AutomationElement.FromHandle(h);
        string title = Title(h);
        List<AutomationElement> found = Found(h); var shape = new HashSet<string>();
        var otherTabs = new List<System.Windows.Rect>();
        if (DocumentTabs.Contains(AppOf(h)))
            foreach (AutomationElement e in found) {
                object s;
                try { if (e.Current.ControlType == ControlType.TabItem && !(Has(e, SelectionItemPattern.Pattern, out s) && ((SelectionItemPattern)s).Current.IsSelected)) otherTabs.Add(e.Current.BoundingRectangle); }
                catch (ElementNotAvailableException) { }
            }
        var seen = new HashSet<string>();
        snap++;
        var old = new List<string>();
        foreach (var kv in refs) if (kv.Value.Hwnd == h) old.Add(kv.Key);
        foreach (string k in old) refs.Remove(k);
        var list = new List<object>(); int n = 0, skipped = 0;
        foreach (AutomationElement e in found) {
            try {
                if (!seen.Add(string.Join(".", Array.ConvertAll(e.GetRuntimeId(), x => x.ToString())))) continue;
                string role = Role(e), name = Cut(e.Current.Name, 160); object o;
                shape.Add(role + "|" + name);                 // everything, also what is left out below: SameShape looks at everything too
                if (otherTabs.Count > 0) {                    // a hidden tab, or anything drawn on it (its label repeats the name)
                    var b = e.Current.BoundingRectangle;
                    if (otherTabs.Exists(t => t.Contains(b) || b == t)) continue;
                }
                if (role == "TitleBar" || (role == "MenuBar" && name == "System Menu Bar") || (role == "MenuItem" && name == "System")) continue;
                bool pw = e.Current.IsPassword; string raw = null, value = null, range = null, state = null, scrolled = null;
                var acts = new List<string>();
                if (pw) value = "(password, hidden)";
                else {
                    raw = Raw(e); value = raw == null ? null : Cut(raw, 400);
                    if (Number(e, out o)) {
                        var v = ((RangeValuePattern)o).Current;
                        range = Num(v.Minimum) + " to " + Num(v.Maximum);
                        if (!v.IsReadOnly && v.Maximum > v.Minimum) acts.Add("set_number");
                    } else if (Has(e, ValuePattern.Pattern, out o) && !((ValuePattern)o).Current.IsReadOnly) acts.Add("set_text");
                }
                if (Has(e, TogglePattern.Pattern, out o) || Has(e, SelectionItemPattern.Pattern, out o) || Has(e, InvokePattern.Pattern, out o)) acts.Add("press");
                if (Has(e, ExpandCollapsePattern.Pattern, out o)) {
                    var x = ((ExpandCollapsePattern)o).Current.ExpandCollapseState;
                    if (x != ExpandCollapseState.LeafNode) { state = x == ExpandCollapseState.Collapsed ? "closed" : "open"; 
                        string t = Role(e);                                  // lists and menus do not stay open: choose does it in one go
                        if (t == "ComboBox" || t == "MenuItem") { acts.Remove("press"); acts.Add("choose"); } else acts.Add(state == "closed" ? "open" : "close"); }
                }
                if (Has(e, ScrollPattern.Pattern, out o)) { scrolled = Scrolled((ScrollPattern)o); if (scrolled.Length > 0) acts.Add("scroll"); else scrolled = null; }
                if (acts.Count == 0 && name.Length == 0 && string.IsNullOrEmpty(value)) continue;      // layout only
                if (n >= MaxControls) { skipped++; continue; }
                string r = "s" + snap + "e" + (++n);
                refs[r] = new Known { El = e, Hwnd = h, Role = role, Name = name, Title = title, Password = pw, Raw = raw };
                list.Add(new { @ref = r, role = role, name = name, value = value, length = raw == null ? 0 : raw.Length, range = range, state = state,
                               scrolled = scrolled, enabled = e.Current.IsEnabled, actions = acts });
            } catch (ElementNotAvailableException) { }
        }
        shapes[h] = shape;
        return new { app = AppOf(h), title = Cut(root.Current.Name, 200), controls = list, more = skipped, page = IsPage(h) };
    }

    static object Shot(IntPtr h, string path) {
        if (IsIconic(h)) throw new Refuse("minimized", "the window is minimized");
        RECT r; GetWindowRect(h, out r); int w = r.R - r.L, t = r.B - r.T;
        if (w <= 0 || t <= 0) throw new Refuse("empty", "the window has no size");
        using (var bmp = new Bitmap(w, t, PixelFormat.Format32bppArgb)) {
            using (var g = Graphics.FromImage(bmp)) {
                IntPtr dc = g.GetHdc(); bool ok;
                try { ok = PrintWindow(h, dc, 2); } finally { g.ReleaseHdc(dc); }
                if (!ok) throw new Refuse("shot", "Windows could not draw that window");
            }
            bmp.Save(path, ImageFormat.Png);
        }
        return new { path = path, width = w, height = t };
    }

    // Windows moves a classic slider without telling the app, which would then look right but act on the old value.
    // This sends the app the same notice the control sends when a person uses it.
    static void Tell(AutomationElement e) {
        IntPtr h = IntPtr.Zero;
        for (int i = 0; i < 4 && e != null && h == IntPtr.Zero; i++, e = TreeWalker.RawViewWalker.GetParent(e)) h = new IntPtr(e.Current.NativeWindowHandle);
        if (h == IntPtr.Zero) return;
        var b = new StringBuilder(256); GetClassName(h, b, 256); string c = b.ToString().ToLowerInvariant(); IntPtr parent = GetParent(h);
        if (parent == IntPtr.Zero) return;
        if (c.Contains("msctls_trackbar32")) {
            uint msg = (GetWindowLong(h, -16) & 2) != 0 ? 0x115u : 0x114u; int pos = SendMessage(h, 0x400, IntPtr.Zero, IntPtr.Zero).ToInt32();   // WM_VSCROLL or WM_HSCROLL
            SendMessage(parent, msg, new IntPtr(((pos & 0xFFFF) << 16) | 4), h); SendMessage(parent, msg, new IntPtr(8), h);    // moved there, let go
        }
    }

    static Uia.CUIAutomation8Class quiet;
    static string ClassOf(IntPtr h) { var b = new StringBuilder(256); GetClassName(h, b, 256); return b.ToString().ToLowerInvariant(); }
    static IntPtr Own(AutomationElement e) { return new IntPtr(e.Current.NativeWindowHandle); }
    // the same element in the interface that leaves the front window alone; null if it cannot be found there
    static Uia.IUIAutomationElement Quiet(AutomationElement e) {
        if (quiet == null) { quiet = new Uia.CUIAutomation8Class(); quiet.AutoSetFocus = 0; }
        IntPtr h = Own(e); if (h != IntPtr.Zero) return quiet.ElementFromHandle(h);
        AutomationElement up = e; for (int i = 0; i < 60 && up != null && h == IntPtr.Zero; i++) { up = TreeWalker.RawViewWalker.GetParent(up); if (up != null) h = Own(up); }
        if (h == IntPtr.Zero) return null;
        var root = quiet.ElementFromHandle(h);
        var hit = root.FindFirst(Uia.TreeScope.TreeScope_Descendants, quiet.CreatePropertyCondition(30000, e.GetRuntimeId()));
        if (hit != null) return hit;
        // classic lists number their items differently in the two interfaces: then by name, if only one has it
        var same = root.FindAll(Uia.TreeScope.TreeScope_Descendants, quiet.CreateAndCondition(quiet.CreatePropertyCondition(30005, e.Current.Name), quiet.CreatePropertyCondition(30003, e.Current.ControlType.Id)));
        return same.Length == 1 ? same.GetElement(0) : null;
    }
    static object Pattern(AutomationElement e, int id) {
        var q = Quiet(e); object p = q == null ? null : q.GetCurrentPattern(id);
        if (p == null) throw new Refuse("unsupported", "that control can only be used by bringing its window to the front, which Alter does not do");
        return p;
    }
    // a classic button, tick box or option button: BM_CLICK presses it without bringing its window forward
    static bool Click(AutomationElement e) {
        IntPtr h = Own(e); if (h == IntPtr.Zero || !ClassOf(h).Contains("button")) return false;
        SendMessage(h, 0xF5, IntPtr.Zero, IntPtr.Zero); return true;
    }
    static void DoInvoke(AutomationElement e) { if (!Click(e)) ((Uia.IUIAutomationInvokePattern)Pattern(e, 10000)).Invoke(); }
    static void DoToggle(AutomationElement e) { if (!Click(e)) ((Uia.IUIAutomationTogglePattern)Pattern(e, 10015)).Toggle(); }
    static void DoText(AutomationElement e, string t) { ((Uia.IUIAutomationValuePattern)Pattern(e, 10002)).SetValue(t); }
    static void DoSelect(AutomationElement e) {
        if (Click(e)) return;
        ((Uia.IUIAutomationSelectionItemPattern)Pattern(e, 10010)).Select();
    }
    static void DoNumber(AutomationElement e, double n) {
        IntPtr h = Own(e);
        if (h != IntPtr.Zero && ClassOf(h).Contains("msctls_trackbar32")) { SendMessage(h, 0x405, new IntPtr(1), new IntPtr((int)Math.Round(n))); Tell(e); return; }   // TBM_SETPOS
        ((Uia.IUIAutomationRangeValuePattern)Pattern(e, 10003)).SetValue(n);
    }
    static void DoFold(AutomationElement e, bool open) {
        var p = (Uia.IUIAutomationExpandCollapsePattern)Pattern(e, 10005); if (open) p.Expand(); else p.Collapse();
    }
    static void DoScroll(AutomationElement e, string dir) {
        var none = Uia.ScrollAmount.ScrollAmount_NoAmount; var by = dir == "down" || dir == "right" ? Uia.ScrollAmount.ScrollAmount_LargeIncrement : Uia.ScrollAmount.ScrollAmount_LargeDecrement;
        bool up = dir == "up" || dir == "down"; ((Uia.IUIAutomationScrollPattern)Pattern(e, 10004)).Scroll(up ? none : by, up ? by : none);
    }
    static Refuse NoItem(string item, List<string> names, int hits) {
        return new Refuse("noitem", (hits == 0 ? "there is no \"" + item + "\" in it" : "there are " + hits + " items called \"" + item + "\"") + "; it has: " + Cut(string.Join("; ", names.ToArray()), 1500));
    }
    // a classic drop-down list does not have to open: -> false if this is not one (or it does not keep its texts)
    static bool ChooseClassic(IntPtr h, string item) {
        if (h == IntPtr.Zero || !ClassOf(h).Contains("combobox")) return false;
        int n = SendMessage(h, 0x146, IntPtr.Zero, IntPtr.Zero).ToInt32(); if (n <= 0 || n > 5000) return false;                    // CB_GETCOUNT
        var names = new List<string>(); int at = -1, hits = 0;
        for (int i = 0; i < n; i++) {
            int len = SendMessage(h, 0x149, new IntPtr(i), IntPtr.Zero).ToInt32(); if (len < 0 || len > 4000) return false;           // CB_GETLBTEXTLEN
            var b = new StringBuilder(len + 2); SendText(h, 0x148, new IntPtr(i), b); string t = b.ToString(); names.Add(t);          // CB_GETLBTEXT
            if (Label(t).Equals(Label(item), StringComparison.OrdinalIgnoreCase)) { hits++; at = i; }
        }
        if (names.TrueForAll(x => x.Length == 0)) return false;
        if (hits != 1) throw NoItem(item, names, hits);
        SendMessage(h, 0x14E, new IntPtr(at), IntPtr.Zero);                                                                          // CB_SETCURSEL, then what the app is told when a person picks
        IntPtr parent = GetParent(h); int id = GetDlgCtrlID(h) & 0xFFFF;
        foreach (int code in new[] { 9, 1 }) SendMessage(parent, 0x111, new IntPtr((code << 16) | id), h);                           // CBN_SELENDOK, CBN_SELCHANGE
        return true;
    }
    static string Label(string s) { return (s ?? "").Split('\t')[0].Trim().TrimEnd('.', '\u2026').Trim(); }
    // opens a list or menu, picks the one item with exactly that label, and closes it again
    static void Choose(IntPtr h, AutomationElement el, ExpandCollapsePattern p, string item) {
        if (ChooseClassic(Own(el), item)) return;
        var before = new HashSet<string>(); Func<AutomationElement, string> id = e => string.Join(".", Array.ConvertAll(e.GetRuntimeId(), x => x.ToString()));
        bool wasOpen = p.Current.ExpandCollapseState != ExpandCollapseState.Collapsed;
        if (!wasOpen) { foreach (AutomationElement e in Found(h)) try { before.Add(id(e)); } catch (ElementNotAvailableException) { } DoFold(el, true); }
        var pick = new OrCondition(new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.ListItem), new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.MenuItem));
        var t = Stopwatch.StartNew(); var names = new List<string>(); AutomationElement hit = null; int hits = 0, last = -1;
        while (t.ElapsedMilliseconds < 2000) {
            var all = new Dictionary<string, AutomationElement>();
            foreach (AutomationElement e in el.FindAll(TreeScope.Descendants, pick)) try { all[id(e)] = e; } catch (ElementNotAvailableException) { }
            foreach (AutomationElement e in Found(h)) try { if (!before.Contains(id(e)) && (e.Current.ControlType == ControlType.ListItem || e.Current.ControlType == ControlType.MenuItem)) all[id(e)] = e; } catch (ElementNotAvailableException) { }
            names.Clear(); hits = 0; hit = null;
            foreach (AutomationElement e in all.Values) try {
                string n = Label(e.Current.Name); if (n.Length == 0) continue; names.Add(n);
                if (n.Equals(Label(item), StringComparison.OrdinalIgnoreCase)) { hits++; hit = e; }
            } catch (ElementNotAvailableException) { }
            if (names.Count > 0 && names.Count == last) break;               // the list has stopped growing
            last = names.Count; Thread.Sleep(40);
        }
        bool off = hit != null && !hit.Current.IsEnabled;
        if (hits != 1 || off) {
            try { DoFold(el, false); } catch (Exception) { }
            if (off) throw new Refuse("disabled", "\"" + item + "\" is greyed out");
            throw NoItem(item, names, hits);
        }
        object o;
        if (Has(hit, SelectionItemPattern.Pattern, out o)) DoSelect(hit);
        else if (Has(hit, InvokePattern.Pattern, out o)) DoInvoke(hit);
        else if (Has(hit, TogglePattern.Pattern, out o)) DoToggle(hit);
        else { try { DoFold(el, false); } catch (Exception) { } throw new Refuse("unsupported", "\"" + item + "\" opens another menu or cannot be chosen"); }
        try { if (p.Current.ExpandCollapseState == ExpandCollapseState.Expanded) DoFold(el, false); } catch (Exception) { }     // gone with the menu, or closed by itself
    }

    // ---- by sight (sight.py): fx, fy are fractions of the window's picture
    static object Look(IntPtr h, Dictionary<string, object> q) {
        Back(h);
        RECT r; GetWindowRect(h, out r); int w = r.R - r.L, t = r.B - r.T; if (w <= 0 || t <= 0) throw new Refuse("empty", "the window has no size");
        using (var bmp = new Bitmap(w, t, PixelFormat.Format32bppArgb)) {
            Draw(h, bmp); bool blank = false;
            if (IsPage(h)) {
                var wait = Stopwatch.StartNew(); bool again = false;
                while ((blank = Blank(bmp)) && wait.ElapsedMilliseconds < 4000) {
                    if (!again && wait.ElapsedMilliseconds > 1500 && GetForegroundWindow() != h) { again = true; bool mine = back.Contains(h); ShowWindow(h, 7); Back(h); if (!mine) back.Remove(h); }       // out and in once: that makes most apps draw
                    Thread.Sleep(60); Draw(h, bmp);
                }
            }
            Bitmap use = bmp;
            if (q.ContainsKey("fx")) {                                        // the surroundings of a point, with it in the middle, twice as large
                use = new Bitmap(520, 320, PixelFormat.Format32bppArgb);
                int x = (int)(F(q, "fx") * w) - 130, y = (int)(F(q, "fy") * t) - 80;
                using (var g = Graphics.FromImage(use)) { g.Clear(Color.Gray); g.DrawImage(bmp, new Rectangle(0, 0, 520, 320), new Rectangle(x, y, 260, 160), GraphicsUnit.Pixel); }
            }
            using (var m = new MemoryStream()) { use.Save(m, ImageFormat.Png); if (use != bmp) use.Dispose(); return new { png = Convert.ToBase64String(m.ToArray()), blank = blank }; }
        }
    }
    static double F(Dictionary<string, object> q, string k) {
        double v = Convert.ToDouble(q[k], CultureInfo.InvariantCulture); if (!(v >= 0 && v <= 1)) throw new Refuse("bad", "outside the window"); return v;
    }
    // what Windows knows about a point of the window: the smallest control there
    static AutomationElement Smallest(IntPtr h, double fx, double fy) {
        RECT r; GetWindowRect(h, out r); var p = new System.Windows.Point(r.L + fx * (r.R - r.L), r.T + fy * (r.B - r.T));
        AutomationElement best = null; double size = double.MaxValue;
        foreach (AutomationElement e in Found(h)) try {
            var b = e.Current.BoundingRectangle; if (!b.Contains(p)) continue;
            double s = b.Width * b.Height; if (s < size) { size = s; best = e; }
        } catch (ElementNotAvailableException) { }
        return best;
    }
    static object Spot(IntPtr h, double fx, double fy) {
        var e = Smallest(h, fx, fy); if (e == null) return new { role = "Picture", name = "", field = false, title = Doc(Title(h)) };
        object o; bool field = e.Current.IsPassword || (Has(e, ValuePattern.Pattern, out o) && !((ValuePattern)o).Current.IsReadOnly) || Role(e) == "Edit";
        return new { role = Role(e), name = Cut(e.Current.Name, 160), field = field, title = Doc(Title(h)) };
    }
    [DllImport("user32.dll")] static extern bool ScreenToClient(IntPtr h, ref POINT p);
    [DllImport("user32.dll")] static extern IntPtr ChildWindowFromPointEx(IntPtr h, POINT p, uint flags);
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h, uint msg, IntPtr w, IntPtr l);
    [StructLayout(LayoutKind.Sequential)] struct POINT { public int X, Y; }
    // a click sent to the part of the window at that point: the person's mouse does not move and the window does not come forward
    static object ClickAt(IntPtr h, Dictionary<string, object> q) {
        double fx = F(q, "fx"), fy = F(q, "fy"); var e = Smallest(h, fx, fy);
        string role = e == null ? "Picture" : Role(e), name = e == null ? "" : Cut(e.Current.Name, 160);
        if (role != (string)q["role"] || name != (string)q["name"] || Doc(Title(h)) != (string)q["title"]) throw new Refuse("changed", "the window is no longer what was approved; look again");
        if (e != null && e.Current.IsPassword) throw new Refuse("password", "password fields are never touched by Alter");
        RECT r; GetWindowRect(h, out r); int sx = r.L + (int)(fx * (r.R - r.L)), sy = r.T + (int)(fy * (r.B - r.T)); IntPtr at = h; POINT p;
        while (true) {
            p.X = sx; p.Y = sy; ScreenToClient(at, ref p); IntPtr c = ChildWindowFromPointEx(at, p, 7); if (c == IntPtr.Zero || c == at) break; at = c;
        }
        IntPtr l = new IntPtr((p.Y << 16) | (p.X & 0xFFFF));
        PostMessage(at, 0x200, IntPtr.Zero, l); PostMessage(at, 0x201, new IntPtr(1), l); PostMessage(at, 0x202, IntPtr.Zero, l);
        return new { done = "clicked" };
    }

    static object Act(Dictionary<string, object> q) {
        Known k; string r = (string)q["ref"], action = (string)q["action"];
        if (!refs.TryGetValue(r, out k)) throw new Refuse("stale", "that control is from an older look at the window; read it again");
        Window(k.Hwnd.ToInt64());
        if (Doc(Title(k.Hwnd)) != Doc(k.Title)) throw new Refuse("changed", "the window now shows something else than when this was approved; read it again");
        string role, name; bool enabled, pw;
        try { role = Role(k.El); name = Cut(k.El.Current.Name, 160); enabled = k.El.Current.IsEnabled; pw = k.El.Current.IsPassword; }
        catch (ElementNotAvailableException) { throw new Refuse("stale", "that control is gone; read the window again"); }
        if (role != (string)q["role"] || name != (string)q["name"])
            throw new Refuse("changed", "the control is no longer what was approved (now " + role + " \"" + name + "\")");
        if (!enabled) throw new Refuse("disabled", "that control is greyed out");
        if (pw || k.Password) throw new Refuse("password", "password fields are never filled in by Alter");
        object o; Action run; string how, want = null; var el = k.El;       // want: what Raw() must say afterwards, when that can be known
        Func<string> now = delegate { return Raw(el); };
        if (action != "scroll" && k.Raw != null && !Same(Raw(el), k.Raw))
            throw new Refuse("changed", "its value has changed since this was approved; read the window again");
        if (action == "set_text") {
            if (!Has(el, ValuePattern.Pattern, out o) || ((ValuePattern)o).Current.IsReadOnly) throw new Refuse("unsupported", "that control does not take text");
            var v = (ValuePattern)o; string text = (string)q["text"]; run = delegate { DoText(el, text); }; how = "text set"; want = text;
        } else if (action == "set_number") {
            if (!Number(el, out o) || ((RangeValuePattern)o).Current.IsReadOnly) throw new Refuse("unsupported", "that control does not take a number");
            var v = (RangeValuePattern)o; double n = Convert.ToDouble(q["number"], CultureInfo.InvariantCulture), lo = v.Current.Minimum, hi = v.Current.Maximum;
            if (!(n >= lo && n <= hi)) throw new Refuse("range", "it only takes " + Num(lo) + " to " + Num(hi));
            run = delegate { DoNumber(el, n); }; how = "number set"; want = Num(n);
        } else if (action == "press") {
            if (Has(el, TogglePattern.Pattern, out o)) {
                run = delegate { DoToggle(el); }; how = "toggled";
                want = k.Raw == "On" ? "Off" : k.Raw == "Off" ? "On" : null;
            }
            else if (Has(el, SelectionItemPattern.Pattern, out o)) { run = delegate { DoSelect(el); }; how = "selected"; want = "selected"; }
            else if (Has(el, InvokePattern.Pattern, out o)) { run = delegate { DoInvoke(el); }; how = "pressed"; now = delegate { return null; }; }
            else throw new Refuse("unsupported", "that control cannot be pressed");
        } else if (action == "choose") {
            if (!Has(el, ExpandCollapsePattern.Pattern, out o)) throw new Refuse("unsupported", "that is not a list or menu");
            var p = (ExpandCollapsePattern)o; string item = (string)q["item"]; bool list = role == "ComboBox";
            run = delegate { Choose(k.Hwnd, el, p, item); }; how = "chosen \"" + item + "\"";
            if (list && k.Raw != null) want = item; else now = delegate { return null; };
        } else if (action == "open" || action == "close") {
            if (!Has(el, ExpandCollapsePattern.Pattern, out o)) throw new Refuse("unsupported", "that control does not open or close");
            var p = (ExpandCollapsePattern)o; bool open = action == "open";
            now = delegate { return p.Current.ExpandCollapseState == ExpandCollapseState.Collapsed ? "closed" : "open"; };
            want = open ? "open" : "closed"; how = open ? "opened" : "closed";
            run = delegate { DoFold(el, open); };
        } else if (action == "scroll") {
            if (!Has(el, ScrollPattern.Pattern, out o)) throw new Refuse("unsupported", "that control does not scroll");
            var p = (ScrollPattern)o; string dir = (string)q["dir"]; bool up = dir == "up" || dir == "down";
            if (!up && dir != "left" && dir != "right") throw new Refuse("bad", "scroll up, down, left or right");
            if (up ? !p.Current.VerticallyScrollable : !p.Current.HorizontallyScrollable) throw new Refuse("unsupported", "it does not scroll that way");
            double at = up ? p.Current.VerticalScrollPercent : p.Current.HorizontalScrollPercent;
            if (dir == "down" || dir == "right" ? at >= 99.99 : at <= 0.01) throw new Refuse("end", "it is already at that end");
            now = delegate { return Scrolled(p); }; how = "scrolled " + dir;
            run = delegate { DoScroll(el, dir); };
        } else throw new Refuse("bad", "unknown action " + action);
        // a button that opens a dialog can keep the call waiting until the dialog closes: do not hang with it
        Exception err = null; bool ran = false; string after = null; int patience = IsPage(k.Hwnd) ? 3000 : 600;
        var th = new Thread(delegate() {
            try { run(); ran = true; } catch (Exception ex) { err = ex; return; }
            try {                                                            // read it back; some apps take a moment to show the change
                var t = Stopwatch.StartNew();
                do { after = now(); if (want == null || Same(after, want)) break; Thread.Sleep(20); } while (t.ElapsedMilliseconds < patience);
            } catch (Exception) { after = null; }                            // the control went away with the action: nothing to read
        });
        th.IsBackground = true; th.SetApartmentState(ApartmentState.MTA); th.Start();
        bool ended = th.Join(patience + 3400);
        if (ended && err is Refuse) throw err;
        if (ended && (err is ElementNotEnabledException || (err is COMException && err.HResult == unchecked((int)0x80040200)))) throw new Refuse("disabled", "that control is greyed out");
        if (ended && err != null) throw new Refuse("unclear", "Windows reported an error, so it may or may not have happened: " + err.Message);
        bool known = ended && want != null && after != null;
        return new { done = how, finished = ran, now = ended && after != null ? Cut(after, 400) : null, as_asked = known ? (object)Same(after, want) : null };
    }

    public static void Loop() {
        try { SetProcessDpiAwarenessContext(new IntPtr(-4)); } catch (EntryPointNotFoundException) { }
        var utf8 = new UTF8Encoding(false);
        var input = new StreamReader(Console.OpenStandardInput(), utf8);
        var output = new StreamWriter(Console.OpenStandardOutput(), utf8); output.AutoFlush = true;
        var js = new JavaScriptSerializer(); js.MaxJsonLength = 16 << 20;
        output.WriteLine("{\"ready\":true}");
        string line;
        while ((line = input.ReadLine()) != null) {
            if (line.Trim().Length == 0) continue;
            object id = null, res;
            try {
                var q = js.Deserialize<Dictionary<string, object>>(line);
                q.TryGetValue("id", out id); string op = (string)q["op"];
                if (op == "windows") res = Windows();
                else if (op == "read") res = Read(Window(q["hwnd"]));
                else if (op == "shot") res = Shot(Window(q["hwnd"]), (string)q["path"]);
                else if (op == "act") res = Act(q);
                else if (op == "look") res = Look(Window(q["hwnd"]), q);
                else if (op == "spot") res = Spot(Window(q["hwnd"]), F(q, "fx"), F(q, "fy"));
                else if (op == "click_at") res = ClickAt(Window(q["hwnd"]), q);
                else if (op == "apps") res = new { apps = Apps().ConvertAll(x => x.Name) };
                else if (op == "launch") res = Launch((string)q["name"]);
                else if (op == "show") { IntPtr h = new IntPtr(Convert.ToInt64(q["hwnd"])); Back(h); res = new { shown = true }; }
                else if (op == "tuck") res = Tuck();
                else if (op == "shape") res = new { same = SameShape(Window(q["hwnd"])) };
                else throw new Refuse("bad", "unknown op " + op);
                output.WriteLine(js.Serialize(new { id = id, ok = true, result = res }));
            } catch (Refuse e) { output.WriteLine(js.Serialize(new { id = id, ok = false, code = e.Code, error = e.Message })); }
            catch (Exception e) { output.WriteLine(js.Serialize(new { id = id, ok = false, code = "error", error = e.GetType().Name + ": " + e.Message })); }
        }
    }
}
'@
[AlterDesk]::Loop()
