# helper.ps1 - Alter's native Windows "hands and eyes" (no install, no admin): one JSON request per line on stdin, one JSON
# answer per line on stdout. Started and supervised by desktop.py; it never decides anything and never asks for approval.
#   {"id":1,"op":"windows"}                                   open windows: hwnd, app, title, blocked
#   {"id":2,"op":"read","hwnd":123}                           the window's controls: ref, role, name, value, enabled, actions
#   {"id":3,"op":"shot","hwnd":123,"path":"C:\\x.png"}        a picture of that window only (not what covers it)
#   {"id":4,"op":"act","ref":"s2e7","action":"press|set_text|set_number|open|close|scroll","text":"...","number":5,"dir":"down",
#    "role":"Button","name":"Save"}                           -> done, finished, now (the value read back), as_asked (true, false, or null: nothing to read)
# Controls are used through UI Automation patterns, so the mouse and keyboard are not touched. role and name are what the
# person approved: if the control is no longer that, its value has changed since, or the window has moved to another document,
# nothing happens. An action is never repeated here: when it is not known whether it happened, the answer says so ("unclear").
# Refused here whatever the caller says: the apps in Blocked (they could get around Alter's approvals) and password fields.
$ErrorActionPreference = 'Stop'
$refs = 'UIAutomationClient', 'UIAutomationTypes', 'WindowsBase', 'System.Drawing', 'System.Web.Extensions'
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
        "1Password", "Bitwarden", "KeePass", "KeePassXC", "LastPass", "Dashlane", "keepersecurity", "NordPass", "ProtonPass"
    };

    // apps that keep several documents in tabs: only the one in front exists for Alter, the others are not even listed
    static readonly HashSet<string> DocumentTabs = new HashSet<string>(StringComparer.OrdinalIgnoreCase) { "Notepad", "notepad++", "Acrobat", "AcroRd32", "Obsidian", "Typora" };

    class Known { public AutomationElement El; public IntPtr Hwnd; public string Role, Name, Title, Raw; public bool Password; }
    static readonly Dictionary<string, Known> refs = new Dictionary<string, Known>();
    static int snap = 0;

    class Refuse : Exception { public string Code; public Refuse(string code, string msg) : base(msg) { Code = code; } }

    static string AppOf(IntPtr h) {
        uint pid; GetWindowThreadProcessId(h, out pid);
        if (pid == 0) throw new Refuse("gone", "that window is closed");
        try { using (var p = Process.GetProcessById((int)pid)) return p.ProcessName; }
        catch (ArgumentException) { throw new Refuse("gone", "that window is closed"); }
    }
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

    static object Read(IntPtr h) {
        AutomationElement root = AutomationElement.FromHandle(h);
        var cond = new AndCondition(new PropertyCondition(AutomationElement.IsControlElementProperty, true),
                                    new PropertyCondition(AutomationElement.IsOffscreenProperty, false));
        string title = Title(h);
        var found = new List<AutomationElement>();
        foreach (AutomationElement e in root.FindAll(TreeScope.Descendants, cond)) found.Add(e);
        // menus and dialogs this window has open are windows of their own, owned by it (never the app's other main windows)
        var own = new List<IntPtr>();
        EnumWindows(delegate(IntPtr w, IntPtr l) { if (w != h && IsWindowVisible(w) && GetAncestor(w, 3) == h) own.Add(w); return true; }, IntPtr.Zero);
        foreach (IntPtr w in own) {
            try { foreach (AutomationElement e in AutomationElement.FromHandle(w).FindAll(TreeScope.Descendants, cond)) found.Add(e); }
            catch (ElementNotAvailableException) { }
        }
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
                if (otherTabs.Count > 0) {                    // a hidden tab, or anything drawn on it (its label repeats the name)
                    var b = e.Current.BoundingRectangle;
                    if (otherTabs.Exists(t => t.Contains(b) || b == t)) continue;
                }
                string role = Role(e), name = Cut(e.Current.Name, 160); object o;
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
                    if (x != ExpandCollapseState.LeafNode) { state = x == ExpandCollapseState.Collapsed ? "closed" : "open"; acts.Add(state == "closed" ? "open" : "close"); }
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
        return new { app = AppOf(h), title = Cut(root.Current.Name, 200), controls = list, more = skipped };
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

    // Windows changes a classic list box or slider without telling the app, which would then look right but act on the old value.
    // This sends the app the same notice the control sends when a person uses it.
    static void Tell(AutomationElement e) {
        IntPtr h = IntPtr.Zero;
        for (int i = 0; i < 4 && e != null && h == IntPtr.Zero; i++, e = TreeWalker.RawViewWalker.GetParent(e)) h = new IntPtr(e.Current.NativeWindowHandle);
        if (h == IntPtr.Zero) return;
        var b = new StringBuilder(256); GetClassName(h, b, 256); string c = b.ToString().ToLowerInvariant(); IntPtr parent = GetParent(h);
        if (parent == IntPtr.Zero) return;
        if (c.Contains("listbox")) SendMessage(parent, 0x111, new IntPtr((1 << 16) | (GetDlgCtrlID(h) & 0xFFFF)), h);           // WM_COMMAND, LBN_SELCHANGE
        else if (c.Contains("msctls_trackbar32")) {
            uint msg = (GetWindowLong(h, -16) & 2) != 0 ? 0x115u : 0x114u; int pos = SendMessage(h, 0x400, IntPtr.Zero, IntPtr.Zero).ToInt32();   // WM_VSCROLL or WM_HSCROLL
            SendMessage(parent, msg, new IntPtr(((pos & 0xFFFF) << 16) | 4), h); SendMessage(parent, msg, new IntPtr(8), h);    // moved there, let go
        }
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
            var v = (ValuePattern)o; string text = (string)q["text"]; run = delegate { v.SetValue(text); }; how = "text set"; want = text;
        } else if (action == "set_number") {
            if (!Number(el, out o) || ((RangeValuePattern)o).Current.IsReadOnly) throw new Refuse("unsupported", "that control does not take a number");
            var v = (RangeValuePattern)o; double n = Convert.ToDouble(q["number"], CultureInfo.InvariantCulture), lo = v.Current.Minimum, hi = v.Current.Maximum;
            if (!(n >= lo && n <= hi)) throw new Refuse("range", "it only takes " + Num(lo) + " to " + Num(hi));
            run = delegate { v.SetValue(n); Tell(el); }; how = "number set"; want = Num(n);
        } else if (action == "press") {
            if (Has(el, TogglePattern.Pattern, out o)) {
                var p = (TogglePattern)o; run = delegate { p.Toggle(); }; how = "toggled";
                want = k.Raw == "On" ? "Off" : k.Raw == "Off" ? "On" : null;
            }
            else if (Has(el, SelectionItemPattern.Pattern, out o)) { var p = (SelectionItemPattern)o; run = delegate { p.Select(); Tell(el); }; how = "selected"; want = "selected"; }
            else if (Has(el, InvokePattern.Pattern, out o)) { var p = (InvokePattern)o; run = delegate { p.Invoke(); }; how = "pressed"; now = delegate { return null; }; }
            else throw new Refuse("unsupported", "that control cannot be pressed");
        } else if (action == "open" || action == "close") {
            if (!Has(el, ExpandCollapsePattern.Pattern, out o)) throw new Refuse("unsupported", "that control does not open or close");
            var p = (ExpandCollapsePattern)o; bool open = action == "open";
            now = delegate { return p.Current.ExpandCollapseState == ExpandCollapseState.Collapsed ? "closed" : "open"; };
            want = open ? "open" : "closed"; how = open ? "opened" : "closed";
            run = delegate { if (open) p.Expand(); else p.Collapse(); };
        } else if (action == "scroll") {
            if (!Has(el, ScrollPattern.Pattern, out o)) throw new Refuse("unsupported", "that control does not scroll");
            var p = (ScrollPattern)o; string dir = (string)q["dir"]; bool up = dir == "up" || dir == "down";
            if (!up && dir != "left" && dir != "right") throw new Refuse("bad", "scroll up, down, left or right");
            if (up ? !p.Current.VerticallyScrollable : !p.Current.HorizontallyScrollable) throw new Refuse("unsupported", "it does not scroll that way");
            double at = up ? p.Current.VerticalScrollPercent : p.Current.HorizontalScrollPercent;
            if (dir == "down" || dir == "right" ? at >= 99.99 : at <= 0.01) throw new Refuse("end", "it is already at that end");
            var amount = dir == "down" || dir == "right" ? ScrollAmount.LargeIncrement : ScrollAmount.LargeDecrement;
            now = delegate { return Scrolled(p); }; how = "scrolled " + dir;
            run = delegate { if (up) p.ScrollVertical(amount); else p.ScrollHorizontal(amount); };
        } else throw new Refuse("bad", "unknown action " + action);
        // a button that opens a dialog can keep the call waiting until the dialog closes: do not hang with it
        Exception err = null; bool ran = false; string after = null;
        var th = new Thread(delegate() {
            try { run(); ran = true; } catch (Exception ex) { err = ex; return; }
            try {                                                            // read it back; some apps take a moment to show the change
                var t = Stopwatch.StartNew();
                do { after = now(); if (want == null || Same(after, want)) break; Thread.Sleep(20); } while (t.ElapsedMilliseconds < 600);
            } catch (Exception) { after = null; }                            // the control went away with the action: nothing to read
        });
        th.IsBackground = true; th.SetApartmentState(ApartmentState.MTA); th.Start();
        bool ended = th.Join(4000);
        if (ended && err is ElementNotEnabledException) throw new Refuse("disabled", "that control is greyed out");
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
                else throw new Refuse("bad", "unknown op " + op);
                output.WriteLine(js.Serialize(new { id = id, ok = true, result = res }));
            } catch (Refuse e) { output.WriteLine(js.Serialize(new { id = id, ok = false, code = e.Code, error = e.Message })); }
            catch (Exception e) { output.WriteLine(js.Serialize(new { id = id, ok = false, code = "error", error = e.GetType().Name + ": " + e.Message })); }
        }
    }
}
'@
[AlterDesk]::Loop()
