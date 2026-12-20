# build_testapp.ps1 - compiles AlterDesktopTest.exe, a harmless dummy window for testing Alter's desktop helper.
#   AlterDesktopTest.exe <state.json> [window title]     prints "ready <hwnd>"; Save writes what the form holds to state.json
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

public class Board : Control {                                              // draws its buttons itself: Windows sees one nameless area
    public string Picked = ""; readonly string[] names = { "Red", "Green", "Blue" };
    public Board() { DoubleBuffered = true; }
    protected override void OnPaint(PaintEventArgs e) {
        e.Graphics.Clear(Color.White); var c = new[] { Color.Firebrick, Color.SeaGreen, Color.RoyalBlue };
        for (int i = 0; i < 3; i++) { var r = new Rectangle(10, 10 + i * 50, 180, 40); using (var b = new SolidBrush(c[i])) e.Graphics.FillRectangle(b, r);
            TextRenderer.DrawText(e.Graphics, names[i] + (Picked == names[i] ? " (picked)" : ""), new Font("Segoe UI", 12), r, Color.White); }
    }
    protected override void OnMouseDown(MouseEventArgs e) { int i = (e.Y - 10) / 50; if (e.Y >= 10 && i < 3 && (e.Y - 10) % 50 < 40 && e.X >= 10 && e.X < 190) { Picked = names[i]; Invalidate(); } }
}
public class TestForm : Form {
    readonly TextBox name = new TextBox(), notes = new TextBox(), secret = new TextBox();
    readonly CheckBox urgent = new CheckBox(); readonly RadioButton low = new RadioButton(), high = new RadioButton();
    readonly Button save = new Button(), rename = new Button(), dialog = new Button(), off = new Button(), other = new Button(); readonly Label status = new Label();
    readonly TrackBar volume = new TrackBar(); readonly ComboBox size = new ComboBox(); readonly ListBox items = new ListBox();
    readonly Board board = new Board(); readonly TextBox code = new TextBox(); readonly Button ping = new Button();
    readonly string path; int saves = 0, pings = 0; string told = "";        // told: the controls whose change the app was told about, in order
    void Put(Control c, string text, string acc, int y, int w) { c.Text = text; c.AccessibleName = acc; c.SetBounds(20, y, w, 26); Controls.Add(c); }
    public TestForm(string p, string title) {
        path = p; Text = title; ClientSize = new Size(850, 420); StartPosition = FormStartPosition.Manual; Location = new Point(60, 60);
        Put(name, "", "Customer name", 20, 360); Put(notes, "", "Notes", 56, 360); Put(secret, "hunter2", "Password", 92, 360); secret.UseSystemPasswordChar = true;
        Put(urgent, "Urgent", "Urgent", 128, 160); Put(low, "Low priority", "Low priority", 160, 160); Put(high, "High priority", "High priority", 190, 160); low.Checked = true;
        Put(save, "Save", "Save", 226, 160); Put(rename, "Swap me", "Swap me", 262, 160); Put(dialog, "Open dialog", "Open dialog", 298, 160); Put(off, "Disabled", "Disabled", 334, 160); off.Enabled = false;
        Put(other, "Other document", "Other document", 226, 160); other.Left = 200;
        Put(status, "Not saved", "Not saved", 370, 360);
        Put(volume, "", "Volume", 20, 200); volume.Left = 410; volume.Maximum = 100; volume.TickFrequency = 10; volume.Value = 30;
        Put(size, "", "Size", 76, 200); size.Left = 410; size.DropDownStyle = ComboBoxStyle.DropDownList; size.Items.AddRange(new object[] { "Small", "Medium", "Large" }); size.SelectedIndex = 0;
        Put(code, "", "Code", 112, 200); code.Left = 410; code.TextChanged += delegate { if (code.Text != code.Text.ToUpper()) code.Text = code.Text.ToUpper(); };   // changes what is typed
        Put(ping, "Ping", "Ping", 148, 200); ping.Left = 410; ping.Click += delegate { pings++; };          // works, but shows nothing
        Put(items, "", "Items", 184, 200); items.Left = 410; items.Height = 200; for (int i = 1; i <= 60; i++) items.Items.Add("Item " + i);
        volume.ValueChanged += delegate { told += "volume "; }; size.SelectedIndexChanged += delegate { told += "size "; };
        items.SelectedIndexChanged += delegate { told += "items "; }; urgent.CheckedChanged += delegate { told += "urgent "; };
        high.CheckedChanged += delegate { told += "high "; }; name.TextChanged += delegate { told += "name "; };
        board.SetBounds(630, 20, 200, 160); Controls.Add(board);
        save.Click += delegate {
            saves++;
            string j = new JavaScriptSerializer().Serialize(new { name = name.Text, notes = notes.Text, secret = secret.Text, urgent = urgent.Checked, high = high.Checked, volume = volume.Value, size = size.Text, code = code.Text, item = items.SelectedIndex < 0 ? "" : (string)items.Items[items.SelectedIndex], told = told.Trim(), drawn = board.Picked, pings = pings, saves = saves });
            File.WriteAllText(path + ".tmp", j, new UTF8Encoding(false)); if (File.Exists(path)) File.Delete(path); File.Move(path + ".tmp", path);
            status.Text = status.AccessibleName = "Saved " + saves;
        };
        rename.Click += delegate { save.Text = save.AccessibleName = "Delete everything"; };     // a control that changes after approval
        dialog.Click += delegate { MessageBox.Show(this, "A modal dialog", "Alter test dialog"); };
        other.Click += delegate { Text = "Alter desktop test - other document"; };
        Shown += delegate { Console.Out.WriteLine("ready " + Handle.ToInt64()); Console.Out.Flush(); };
    }
    protected override bool ShowWithoutActivation { get { return true; } }                        // do not steal the person's focus
    [STAThread] public static void Main(string[] a) { Application.EnableVisualStyles(); Application.Run(new TestForm(a[0], a.Length > 1 ? a[1] : "Alter desktop test")); }
}
'@
Write-Output "built $Out"
