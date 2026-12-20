# build_testapp.ps1 - compiles AlterDesktopTest.exe, a harmless dummy window for testing Alter's desktop helper.
#   AlterDesktopTest.exe <state.json>     prints "ready <hwnd>"; Save writes what the form holds to state.json
param([Parameter(Mandatory = $true)][string]$Out)
$ErrorActionPreference = 'Stop'
if (Test-Path $Out) { Remove-Item -LiteralPath $Out -Confirm:$false }
Add-Type -OutputAssembly $Out -OutputType WindowsApplication -ReferencedAssemblies 'System.Windows.Forms', 'System.Drawing', 'System.Web.Extensions' -TypeDefinition @'
using System;
using System.Drawing;
using System.IO;
using System.Text;
using System.Web.Script.Serialization;
using System.Windows.Forms;

public class TestForm : Form {
    readonly TextBox name = new TextBox(), notes = new TextBox(), secret = new TextBox();
    readonly CheckBox urgent = new CheckBox(); readonly RadioButton low = new RadioButton(), high = new RadioButton();
    readonly Button save = new Button(), rename = new Button(), dialog = new Button(), off = new Button(), other = new Button(); readonly Label status = new Label();
    readonly string path; int saves = 0;
    void Put(Control c, string text, string acc, int y, int w) { c.Text = text; c.AccessibleName = acc; c.SetBounds(20, y, w, 26); Controls.Add(c); }
    public TestForm(string p) {
        path = p; Text = "Alter desktop test"; ClientSize = new Size(420, 420); StartPosition = FormStartPosition.Manual; Location = new Point(60, 60);
        Put(name, "", "Customer name", 20, 360); Put(notes, "", "Notes", 56, 360); Put(secret, "hunter2", "Password", 92, 360); secret.UseSystemPasswordChar = true;
        Put(urgent, "Urgent", "Urgent", 128, 160); Put(low, "Low priority", "Low priority", 160, 160); Put(high, "High priority", "High priority", 190, 160); low.Checked = true;
        Put(save, "Save", "Save", 226, 160); Put(rename, "Swap me", "Swap me", 262, 160); Put(dialog, "Open dialog", "Open dialog", 298, 160); Put(off, "Disabled", "Disabled", 334, 160); off.Enabled = false;
        Put(other, "Other document", "Other document", 226, 160); other.Left = 200;
        Put(status, "Not saved", "Not saved", 370, 360);
        save.Click += delegate {
            saves++;
            string j = new JavaScriptSerializer().Serialize(new { name = name.Text, notes = notes.Text, secret = secret.Text, urgent = urgent.Checked, high = high.Checked, saves = saves });
            File.WriteAllText(path + ".tmp", j, new UTF8Encoding(false)); if (File.Exists(path)) File.Delete(path); File.Move(path + ".tmp", path);
            status.Text = status.AccessibleName = "Saved " + saves;
        };
        rename.Click += delegate { save.Text = save.AccessibleName = "Delete everything"; };     // a control that changes after approval
        dialog.Click += delegate { MessageBox.Show(this, "A modal dialog", "Alter test dialog"); };
        other.Click += delegate { Text = "Alter desktop test - other document"; };
        Shown += delegate { Console.Out.WriteLine("ready " + Handle.ToInt64()); Console.Out.Flush(); };
    }
    protected override bool ShowWithoutActivation { get { return true; } }                        // do not steal the person's focus
    [STAThread] public static void Main(string[] a) { Application.EnableVisualStyles(); Application.Run(new TestForm(a[0])); }
}
'@
Write-Output "built $Out"
