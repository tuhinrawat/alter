# Use PolyStrata from Alter Switcher on Windows

Switcher can load Strata on port 8080 or PolyStrata on port 8081. It stops its active model before loading the other engine. Strata is the default, and **Start last Strata model** uses its saved preset.

Click **Open Alter** in Switcher to use the same Chat and Code workspace with either engine. The page uses the Strata UI installed on this PC and the normal Alter add-ons. It stays open at **http://127.0.0.1:8091/alter/** when the model or engine changes. The old **/code** address redirects here.

These steps use the existing checkouts at F:\alter and F:\Strata and the optional PolyStrata install at F:\PolyStrata.

## 1. Update on Windows

Finish active Chat and Code requests before updating. Run both lines from PowerShell. The second line runs the updater from the fetched public Alter repository using Python.

~~~powershell
git -C F:\alter fetch origin main
if ($LASTEXITCODE -eq 0) { git -C F:\alter show FETCH_HEAD:switcher/update_workspace.py | python -I -B - }
~~~

The updater advances both checkouts, reapplies the UI patch, and restarts Switcher and the terminal host. When an installation uses the earlier offline commit, it saves that branch and any local edits to the two readiness patch files before moving to the GitHub release. It opens the verified shared workspace when ready.

If PolyStrata was already running before the update, reload it once through Switcher so it starts with Alter's configured tools. The model weights are reused.

Chats already synced to the PC are available in the shared workspace. Browser-only preferences and local data from port 8080 remain associated with that browser address.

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

1. In Switcher, select **PolyStrata**, choose **Qwen4-35B-A3B UD-IQ4_XS**, and click **Switch**. **Running now** should show **PolyStrata**, **256k**, and **PolyStrata monitor**. If load fails, look at the Switcher log under the buttons or `F:\Strata\switcher\polystrata.log`.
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
3. In Switcher, click **Start last Strata model**. If you originally loaded your model outside Switcher and have no saved preset there, choose **Strata → Qwen4 Compact → 256K → Switch**. **Running now** should show **Strata** and **Strata monitor**. Use the same **Open Alter** page and send a short Chat message. Use **Strata monitor** or **PolyStrata monitor** when you want the engine’s direct UI.

## 4. Verify the same workspace and compare both engines

1. Open **Alter** from Switcher. Confirm the **Chat** and **Code** tabs, the usual composer, and the sidebar tools are present.
2. With Strata loaded, send a Chat prompt, then open Code and ask it to read a file in a test project. Open **Files** and **Terminal** from the sidebar.
3. In Switcher, load PolyStrata. Keep the same Alter tab open, repeat the Chat prompt and Code file read, and confirm requests now appear in **PolyStrata monitor**. The tool list comes from the selected engine's configuration. Features such as image input also depend on the loaded preset.

To compare 256K, run this in one PowerShell window with each engine loaded. Wait until the engine is ready and keep other requests idle.

~~~powershell
Set-Location F:\Strata
$results = Join-Path $env:TEMP ('alter-code-engine-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $results | Out-Null
$flags = @('--experiment','compaction','--context','256k','--variant','optimized',
           '--start','warm','--trace-prompts','--switch-session')

# Load Strata at 256K first, with your saved Auto drafting settings.
python -I -B .\research\benchmark_long_session.py run @flags --expect-engine strata --output "$results\strata.json"

# Load PolyStrata at 256K in Switcher before running these two lines.
python -I -B .\research\benchmark_long_session.py run @flags --expect-engine polystrata --output "$results\polystrata.json"
python -I -B .\research\benchmark_long_session.py compare --compare-engines "$results\strata.json" "$results\polystrata.json"
~~~

Both runs should print **PASS** and **Per-call prompt trace: matched**. Use the same Alter revision for both runs. Different model quantizations make the result a comparison of the two complete setups.

[PolyStrata Qwen4 model documentation](https://github.com/simplexai-labs/PolyStrata/blob/main/docs/models/qwen4.md)
