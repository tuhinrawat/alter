# office_check.ps1 - opens one file Alter has just made in the real Excel or Word, invisibly and in a program of its own, and writes what it
# finds as JSON: for Excel every formula with its result after a full recalculation, for Word the tables and pages. Excel also saves the
# recalculated results, so that previews show numbers. Macros, links and questions are off. Only the program started here is ever ended.
param([Parameter(Mandatory = $true)][string]$Path, [Parameter(Mandatory = $true)][string]$Out, [string]$Pdf = '', [int]$Seconds = 90)
$ErrorActionPreference = 'Stop'
$excel = $Path.EndsWith('.xlsx'); $name = if ($excel) { 'EXCEL' } else { 'WINWORD' }
$before = @(Get-Process $name -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
$started = Get-Date; $app = $null; $found = @{}
# a program that hangs is ended from a second process: only one that is new, has no window and was started for automation
$guard = Start-Process powershell.exe -WindowStyle Hidden -PassThru -ArgumentList '-NoProfile', '-Command', @"
Start-Sleep $Seconds; `$old = @($($before -join ','))
Get-CimInstance Win32_Process -Filter \"Name='$name.EXE'\" | Where-Object { `$old -notcontains `$_.ProcessId -and `$_.CommandLine -match 'mbedding' } | ForEach-Object { Stop-Process -Id `$_.ProcessId -Force }
"@
try {
    if ($excel) {
        $app = New-Object -ComObject Excel.Application
        $app.Visible = $false; $app.DisplayAlerts = $false; $app.AskToUpdateLinks = $false; $app.EnableEvents = $false; $app.AutomationSecurity = 3
        $book = $app.Workbooks.Open($Path, 0, $false)
        $app.CalculateFull()
        $list = New-Object System.Collections.Generic.List[object]
        foreach ($sheet in $book.Worksheets) {
            $area = $null; try { $area = $sheet.UsedRange.SpecialCells(-4123) } catch { }             # cells with a formula; none is an error here
            if ($null -ne $area) {
                foreach ($c in $area.Cells) {
                    $v = $c.Value2; $bad = [bool]$app.WorksheetFunction.IsError($c)
                    $list.Add(@{ sheet = $sheet.Name; row = $c.Row; col = $c.Column; value = $(if ($bad) { $null } else { $v }); error = $bad; text = [string]$c.Text })
                }
            }
        }
        $found.formulas = $list; $found.sheets = $book.Worksheets.Count
        $found.charts = [int](($book.Worksheets | ForEach-Object { $_.ChartObjects().Count }) | Measure-Object -Sum).Sum
        if ($Pdf) { $book.ExportAsFixedFormat(0, $Pdf) }
        $book.Save(); $book.Close($false)
    } else {
        $app = New-Object -ComObject Word.Application
        $app.Visible = $false; $app.DisplayAlerts = 0; $app.AutomationSecurity = 3
        $doc = $app.Documents.Open($Path, $false, $true, $false)
        $found.tables = $doc.Tables.Count; $found.paragraphs = $doc.Paragraphs.Count; $found.pages = $doc.ComputeStatistics(2)
        if ($Pdf) { $doc.ExportAsFixedFormat($Pdf, 17) }
        $doc.Close(0)
    }
} catch {
    if ($null -eq $app) { $found = @{ away = "$(if ($excel) { 'Excel' } else { 'Word' }) is not installed or could not be started" } }
    else { $found.error = "it could not open or check the file: $($_.Exception.Message)" }
} finally {
    if ($null -ne $app) { try { $app.Quit() } catch { }; [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($app) }
    [GC]::Collect(); [GC]::WaitForPendingFinalizers()
    if (-not $guard.HasExited) { Stop-Process -Id $guard.Id -Force -ErrorAction SilentlyContinue }
}
[IO.File]::WriteAllText($Out, (ConvertTo-Json -InputObject $found -Depth 5 -Compress), (New-Object Text.UTF8Encoding $false))
