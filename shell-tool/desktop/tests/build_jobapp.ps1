# build_jobapp.ps1 - compiles AlterJobApp.exe, a small made-up app for eval_job.py: a window with labelled fields.
#   AlterJobApp.exe <state.json> <title> <x> <label=value> ...        a label that starts with * can be filled in; Save writes all fields to state.json
param([Parameter(Mandatory = $true)][string]$Out)
$ErrorActionPreference = 'Stop'
Add-Type -OutputAssembly $Out -OutputType WindowsApplication -ReferencedAssemblies 'System.Windows.Forms', 'System.Drawing', 'System.Web.Extensions' -TypeDefinition @'
using System; using System.Collections.Generic; using System.Drawing; using System.IO; using System.Text; using System.Web.Script.Serialization; using System.Windows.Forms;
public class JobApp : Form {
    readonly Dictionary<string, TextBox> boxes = new Dictionary<string, TextBox>();
    protected override bool ShowWithoutActivation { get { return true; } }                    // never takes the keyboard
    protected override CreateParams CreateParams { get { var c = base.CreateParams; c.ExStyle |= 0x08000000; return c; } }
    public JobApp(string path, string title, int x, string[] fields) {
        Text = title; StartPosition = FormStartPosition.Manual; Location = new Point(x, 90); ClientSize = new Size(430, 70 + fields.Length * 40);
        int y = 14; bool form = false;
        foreach (string f in fields) {
            int i = f.IndexOf('='); string label = f.Substring(0, i), value = f.Substring(i + 1); bool open = label.StartsWith("*"); label = label.TrimStart('*'); form |= open;
            Controls.Add(new Label { Text = label, Left = 14, Top = y + 4, Width = 170 });
            var t = new TextBox { Text = value, ReadOnly = !open, AccessibleName = label, Left = 190, Top = y, Width = 220 }; Controls.Add(t); boxes[label] = t; y += 40;
        }
        if (!form) return;
        var state = new Label { Text = "Not saved", AccessibleName = "Not saved", Left = 190, Top = y + 4, Width = 200 }; Controls.Add(state);
        var save = new Button { Text = "Save", AccessibleName = "Save", Left = 14, Top = y, Width = 120 }; Controls.Add(save);
        save.Click += delegate { var d = new Dictionary<string, string>(); foreach (var b in boxes) d[b.Key] = b.Value.Text; File.WriteAllText(path, new JavaScriptSerializer().Serialize(d), new UTF8Encoding(false)); state.Text = state.AccessibleName = "Saved"; };
    }
    [STAThread] public static void Main(string[] a) {
        Application.EnableVisualStyles(); var f = new string[a.Length - 3]; Array.Copy(a, 3, f, 0, f.Length); var w = new JobApp(a[0], a[1], int.Parse(a[2]), f);
        w.Shown += delegate { Console.Out.WriteLine("ready " + w.Handle.ToInt64()); Console.Out.Flush(); }; Application.Run(w);
    }
}
'@
