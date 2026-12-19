Strata chat formatting patch (local add-on, not part of Strata)

richtext.js        Markdown formatter for answers: heading levels, nested/numbered/task lists, aligned tables with
                   copy buttons, strikethrough, highlight, bare links, quotes, callouts, footnotes
richtext-live.js   page side: system note about formatting, smooth streaming, code colours, line numbers, wrap and
                   fold, Mermaid diagrams, "Copy formatted", footnote jumps, contents list for long answers
richtext-charts.js ```chart / ```echarts blocks drawn with ECharts (line, area, bar, pie, donut, scatter, candlestick
                   with volume and moving averages), ```stats cards, a Table view per chart; JSON only, remote links dropped
richtext.css       styles (follows Strata's light and dark themes; Windows symbol/math font fallbacks)
vendor/            highlight.js 11.13.0, Mermaid 13.0.0 and ECharts 6.1.0 from npm, sha512 checked (licenses/ has their licences)
apply_ui_patch.py  copies all of it into every Strata control version under %LOCALAPPDATA%\Strata\components\control

  python -I <Alter>\ui-patch\apply_ui_patch.py           apply (run again after every `strata update`)
  python -I <Alter>\ui-patch\apply_ui_patch.py --undo    restore Strata's own page
  python -I <Alter>\ui-patch\apply_ui_patch.py --status

No restart needed: refresh the chat page.
System note off: in the page's browser console run  localStorage.setItem("strata.richtext.formatHint", "false")

Right sidebar (M1): richtext-sidebar.js. Icon strip at the right edge; one panel at a time; drag the left edge to resize;
remembers the open panel per mode (Chat / Code). Panels: Tasks (sessions with what they are doing, helpers, background jobs,
GPU state and queue), Terminal (the persistent terminal, docked), Changes (Code mode's Git panel), Plan (mode, task list,
files changed), System (GPU memory, RAM, temperature, GPU load, context). Other scripts add panels with
StrataSidebar.register({id, icon, title, mount, show}). Approvals stay above the message box.
