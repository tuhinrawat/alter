# reads_only.ps1 - takes a command apart with PowerShell's own parser and says whether it only reads files and works with what it read.
# It comes as base64 (UTF-16) on standard input and is NEVER run here. Output: {"ok": true|false, "why": "...", "paths": [every file or folder it reads]}
# A list of what is allowed, not of what is forbidden: anything unknown is a no.
$ErrorActionPreference = 'Stop'
function No($why) { [Console]::Out.Write((@{ ok = $false; why = $why; paths = @() } | ConvertTo-Json -Compress)); exit 0 }
try { $text = [Text.Encoding]::Unicode.GetString([Convert]::FromBase64String([Console]::In.ReadToEnd().Trim())) } catch { No 'not readable' }
$tokens = $null; $errs = $null
$ast = [Management.Automation.Language.Parser]::ParseInput($text, [ref]$tokens, [ref]$errs)
if ($errs.Count) { No 'it has a syntax error' }
$reads = 'get-content', 'gc', 'cat', 'type', 'import-csv', 'ipcsv', 'get-childitem', 'gci', 'dir', 'ls', 'get-item', 'gi', 'test-path', 'get-filehash'
$works = 'group-object', 'group', 'measure-object', 'measure', 'sort-object', 'sort', 'select-object', 'select', 'format-table', 'ft', 'format-list', 'fl', 'out-string', 'write-output', 'echo', 'write-host', 'convertto-json', 'convertto-csv', 'convertfrom-csv'
$blocks = 'foreach-object', '%', 'foreach', 'where-object', '?', 'where'
$valued = 'filter', 'include', 'exclude', 'totalcount', 'head', 'first', 'tail', 'last', 'encoding', 'delimiter', 'header', 'depth', 'algorithm', 'readcount'
$nodes = 'ScriptBlockAst', 'NamedBlockAst', 'PipelineAst', 'CommandAst', 'CommandExpressionAst', 'CommandParameterAst', 'StringConstantExpressionAst', 'ExpandableStringExpressionAst', 'ConstantExpressionAst', 'VariableExpressionAst',
         'AssignmentStatementAst', 'MemberExpressionAst', 'InvokeMemberExpressionAst', 'HashtableAst', 'ArrayLiteralAst', 'ArrayExpressionAst', 'SubExpressionAst', 'ParenExpressionAst', 'BinaryExpressionAst', 'UnaryExpressionAst',
         'ConvertExpressionAst', 'TypeConstraintAst', 'TypeExpressionAst', 'ScriptBlockExpressionAst', 'StatementBlockAst', 'ForEachStatementAst', 'IfStatementAst', 'IndexExpressionAst'
$types = 'int', 'long', 'double', 'decimal', 'string', 'bool', 'pscustomobject', 'ordered', 'datetime', 'math'
$paths = New-Object Collections.Generic.List[string]
$set = @{}                                                           # variables that hold one fixed text in this very command
$all = @($ast.FindAll({ $true }, $true))
foreach ($n in $all) {
    $kind = $n.GetType().Name
    if ($nodes -notcontains $kind) { No "it uses $kind" }
    if ($n -is [Management.Automation.Language.AssignmentStatementAst]) {
        $v = $n.Left; if ($v -is [Management.Automation.Language.ConvertExpressionAst]) { $v = $v.Child }
        $cell = $v -is [Management.Automation.Language.IndexExpressionAst]; if ($cell) { $v = $v.Target }        # $t['x'] = ...: a place in a table of its own
        if ($v -isnot [Management.Automation.Language.VariableExpressionAst]) { No 'it changes something other than a variable' }
        $name = $v.VariablePath.UserPath.ToLower()
        if ($name -like 'ps*' -or $name -like '*preference' -or $name -in 'ofs', 'args', 'input', 'error', 'home', 'pwd', 'profile') { No 'it changes a setting of PowerShell' }
        if ($cell) { $set[$name] = $null; continue }
        $e = $n.Right; if ($e -is [Management.Automation.Language.CommandExpressionAst]) { $e = $e.Expression }
        if ($set.ContainsKey($name) -or "$($n.Operator)" -ne 'Equals') { $set[$name] = $null }           # given twice: no longer one fixed text
        elseif ($e -is [Management.Automation.Language.StringConstantExpressionAst]) { $set[$name] = $e.Value }
        else { $set[$name] = $null }
    }
    if ($n -is [Management.Automation.Language.ForEachStatementAst]) { $set[$n.Variable.VariablePath.UserPath.ToLower()] = $null }
    if ($n -is [Management.Automation.Language.VariableExpressionAst]) {
        if (-not $n.VariablePath.IsUnqualified -or $n.Splatted) { No "it uses $($n.Extent.Text)" }
    }
    if ($n -is [Management.Automation.Language.UnaryExpressionAst] -and "$($n.TokenKind)" -match 'PlusPlus|MinusMinus' -and $n.Child -isnot [Management.Automation.Language.VariableExpressionAst]) { No 'it changes a property' }
    if ($n -is [Management.Automation.Language.TypeConstraintAst] -or $n -is [Management.Automation.Language.TypeExpressionAst]) {
        if ($types -notcontains $n.TypeName.FullName.ToLower()) { No "it uses the type $($n.TypeName.FullName)" }
    }
    if ($n -is [Management.Automation.Language.InvokeMemberExpressionAst]) {
        $m = if ($n.Member -is [Management.Automation.Language.StringConstantExpressionAst]) { $n.Member.Value.ToLower() } else { '' }
        $math = $n.Static -and $n.Expression -is [Management.Automation.Language.TypeExpressionAst] -and $n.Expression.TypeName.FullName -eq 'math' -and $m -in 'round', 'floor', 'ceiling', 'abs', 'max', 'min'
        if (-not $math -and ($n.Static -or $m -notin 'tostring', 'trim', 'tolower', 'toupper', 'split', 'startswith', 'endswith', 'contains', 'padleft', 'padright', 'substring')) { No "it calls $m" }
    } elseif ($n -is [Management.Automation.Language.MemberExpressionAst] -and ($n.Static -or $n.Member -isnot [Management.Automation.Language.StringConstantExpressionAst])) { No 'it uses a member that is worked out' }
}
foreach ($c in $all | Where-Object { $_ -is [Management.Automation.Language.CommandAst] }) {
    if ("$($c.InvocationOperator)" -ne 'Unknown') { No 'it runs something by a name that is worked out' }
    if ($c.Redirections.Count) { No 'it writes to a file' }
    $name = $c.GetCommandName(); if (-not $name) { No 'it runs something by a name that is worked out' }
    $name = $name.ToLower(); $rest = @($c.CommandElements | Select-Object -Skip 1)
    if ($blocks -contains $name) {
        foreach ($e in $rest) { if ($e -isnot [Management.Automation.Language.ScriptBlockExpressionAst] -and -not ($e -is [Management.Automation.Language.CommandParameterAst] -and -not $e.Argument -and $e.ParameterName -in 'process', 'begin', 'end', 'filterscript')) { No "$name is used without a script block" } }
        continue
    }
    if ($works -contains $name) { continue }
    if ($reads -notcontains $name) { No "it runs $name" }
    $skip = $false; $had = 0
    foreach ($e in $rest) {
        if ($e -is [Management.Automation.Language.CommandParameterAst]) {
            $p = $e.ParameterName.ToLower(); $skip = $valued -contains $p
            if ($p -in 'wait', 'credential', 'stream') { No "$name -$p" }
            if ($e.Argument) { if (-not $skip -and $p -notin 'recurse', 'file', 'directory', 'raw', 'force') { No "$name -${p}:" }; $skip = $false }
            continue
        }
        if ($skip) { $skip = $false; continue }
        $items = if ($e -is [Management.Automation.Language.ArrayLiteralAst]) { $e.Elements } else { , $e }
        foreach ($i in $items) {
            $v = if ($i -is [Management.Automation.Language.StringConstantExpressionAst]) { $i.Value } elseif ($i -is [Management.Automation.Language.VariableExpressionAst]) { $set[$i.VariablePath.UserPath.ToLower()] } else { $null }
            if (-not $v) { No "$name reads a place that is worked out" }
            $paths.Add($v); $had++
        }
    }
    if (-not $had) {                                                 # what it reads must come from a listing of an allowed folder
        $pipe = $c.Parent; $first = if ($pipe -is [Management.Automation.Language.PipelineAst]) { $pipe.PipelineElements[0] } else { $null }
        if (-not $first -or $first -eq $c -or $first -isnot [Management.Automation.Language.CommandAst] -or "$($first.GetCommandName())".ToLower() -notin 'get-childitem', 'gci', 'dir', 'ls', 'get-item', 'gi') { No "$name does not say what it reads" }
        foreach ($x in $pipe.PipelineElements) { if ($x -eq $c) { break }; if ($x -is [Management.Automation.Language.CommandAst] -and "$($x.GetCommandName())".ToLower() -notin 'get-childitem', 'gci', 'dir', 'ls', 'get-item', 'gi', 'sort-object', 'sort', 'where-object', '?', 'where') { No "$name reads a place that is worked out" } }
    }
}
[Console]::Out.Write((@{ ok = $true; why = ''; paths = @($paths) } | ConvertTo-Json -Compress))
