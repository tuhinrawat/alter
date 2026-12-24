// richtext-charts.js - charts and stat cards in Strata chat answers (local add-on, <Alter>\ui-patch).
//   ```chart  {"type": "line|area|bar|hbar|pie|donut|scatter|candlestick", "title", "x": [...], "series": [{"name","data"}], ...}
//   ```echarts  a raw ECharts option (JSON only)
//   ```stats  [{"label", "value", "change", "sub"}] - stat cards, gains green ▲, losses red ▼
// JSON is parsed, never run. Strings that could load something (http:, data:, image://, url(...)) are dropped, so a chart
// draws only what is in the block. Colours: the validated categorical palette, stepped separately for light and dark.
"use strict";
(function (W) {
  const PAL = {
    light: ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"],
    dark: ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"],
  };
  const UPDOWN = {light: {up: "#008a17", down: "#d63a3b"}, dark: {up: "#0aac23", down: "#eb6263"}};
  function theme(print = false) {
    const dark = !print && document.documentElement.dataset.theme === "dark", mode = dark ? "dark" : "light";
    const fontFamily = getComputedStyle(document.documentElement).getPropertyValue("--rt-sans").trim()
      || '"Inter", system-ui, sans-serif';
    return {dark, fontFamily, pal: PAL[mode], up: UPDOWN[mode].up, down: UPDOWN[mode].down,
            ink: dark ? "#efefef" : "#191919", muted: dark ? "#9c9c9c" : "#666666",
            grid: dark ? "rgba(255,255,255,.08)" : "rgba(0,0,0,.08)", axis: dark ? "rgba(255,255,255,.25)" : "rgba(0,0,0,.25)",
            tip: dark ? "#232323" : "#ffffff", surface: dark ? "#191919" : "#ffffff"};
  }
  const E = (s) => String(s).replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));

  // ------------------------------------------------------------------ JSON in, safe data out
  function parse(code) {
    const s = String(code).trim();
    if (s.length > 300000) throw new Error("the chart data is too large");
    try { return JSON.parse(s); } catch (e) {
      // models often leave a trailing comma or a // comment
      const t = s.replace(/\/\/[^\n"]*$/gm, "").replace(/,\s*([}\]])/g, "$1");
      return JSON.parse(t);
    }
  }
  const UNSAFE = /^\s*(https?:|data:|image:|javascript:|blob:|file:|url\s*\(|\/\/)/i;
  function clean(v, depth = 0) {
    if (depth > 24) return undefined;
    if (v === null || typeof v === "number" || typeof v === "boolean") return v;
    if (typeof v === "string") return UNSAFE.test(v) || /url\s*\(/i.test(v) ? undefined : v.slice(0, 2000);
    if (Array.isArray(v)) return v.slice(0, 20000).map((x) => clean(x, depth + 1));
    if (typeof v === "object") {
      const o = {};
      for (const [k, x] of Object.entries(v)) {
        if (/^(__proto__|constructor|prototype)$/.test(k)) continue;
        if (/^(image|backgroundImage|graphic|toolbox|link|sublink|target|sublinkTarget|triggerEvent)$/i.test(k)) continue;
        const c = clean(x, depth + 1);
        if (c !== undefined) o[k] = c;
      }
      return o;
    }
    return undefined;
  }
  const num = (v) => {
    if (typeof v === "number") return v;
    if (typeof v !== "string") return null;
    const t = v.replace(/[,\s$€£₹¥%]/g, "").replace(/^−/, "-");
    return t !== "" && isFinite(+t) ? +t : null;
  };

  // ------------------------------------------------------------------ the simple spec -> one shape
  function normalize(spec) {
    if (Array.isArray(spec)) spec = {data: spec};
    const kind = String(spec.type || spec.kind || "line").toLowerCase().replace(/[\s_]/g, "-");
    const out = {kind, title: spec.title || "", subtitle: spec.subtitle || spec.subtext || "",
                 prefix: spec.prefix || (spec.unit && /^[$€£₹¥]$/.test(spec.unit) ? spec.unit : ""),
                 suffix: spec.suffix || (spec.unit && !/^[$€£₹¥]$/.test(spec.unit) ? spec.unit : ""),
                 yLabel: spec.yLabel || spec.y_label || spec.yAxis || "", xLabel: spec.xLabel || spec.x_label || "",
                 stacked: !!spec.stacked || /stack/.test(kind), height: spec.height, ma: Array.isArray(spec.ma) ? spec.ma : [],
                 x: [], series: [], volume: null};
    let x = spec.x || spec.labels || spec.categories || spec.dates;
    let series = spec.series;
    const rows = Array.isArray(spec.data) ? spec.data : null;
    if (/pie|donut|doughnut/.test(kind)) {
      let items = [];
      if (rows && rows.length && typeof rows[0] === "object" && !Array.isArray(rows[0]))
        items = rows.map((r) => ({name: String(r.name ?? r.label ?? r.x ?? ""), value: num(r.value ?? r.y ?? r.amount)}));
      else if (spec.data && typeof spec.data === "object" && !rows) items = Object.entries(spec.data).map(([n, v]) => ({name: n, value: num(v)}));
      else if (Array.isArray(x)) {
        const d = (Array.isArray(series) && series[0] && series[0].data) || rows || [];
        items = x.map((n, i) => ({name: String(n), value: num(d[i])}));
      }
      out.items = items.filter((i) => i.value != null);
      return out;
    }
    if (!series && rows && rows.length && typeof rows[0] === "object" && !Array.isArray(rows[0])) {
      // [{date, open, high, low, close, volume}] or [{month, sales, cost}]
      const keys = Object.keys(rows[0]);
      const xKey = spec.xKey || keys.find((k) => /^(date|time|day|month|year|period|label|name|x|category)$/i.test(k)) ||
                   keys.find((k) => num(rows[0][k]) == null) || keys[0];
      x = rows.map((r) => String(r[xKey]));
      const lower = Object.fromEntries(keys.map((k) => [k.toLowerCase(), k]));
      if (/candle|ohlc|stock/.test(kind) || (lower.open && lower.close && lower.high && lower.low)) {
        series = [{name: spec.name || spec.symbol || "Price",
                   data: rows.map((r) => [r[lower.open], r[lower.high], r[lower.low], r[lower.close]])}];
        if (lower.volume) out.volume = rows.map((r) => num(r[lower.volume]));
        out.kind = "candlestick";
      } else {
        const yKeys = spec.yKeys || keys.filter((k) => k !== xKey && rows.some((r) => num(r[k]) != null));
        series = yKeys.map((k) => ({name: k, data: rows.map((r) => r[k])}));
      }
    }
    if (!series && rows) series = [{name: spec.name || "", data: rows}];
    if (series && !Array.isArray(series) && typeof series === "object")
      series = Object.entries(series).map(([n, d]) => ({name: n, data: d}));
    out.x = Array.isArray(x) ? x.map(String) : [];
    out.series = (series || []).slice(0, 8).map((s, i) => ({
      name: String(s.name ?? s.label ?? `Series ${i + 1}`), kind: s.type ? String(s.type).toLowerCase() : null,
      data: (s.data || s.values || []).map((v) => (Array.isArray(v) ? v.map(num) : v && typeof v === "object" ? num(v.value ?? v.y) : num(v))),
    }));
    if (spec.volume && Array.isArray(spec.volume)) out.volume = spec.volume.map(num);
    if (out.kind === "candlestick" || /candle|ohlc/.test(out.kind)) out.kind = "candlestick";
    if (!out.x.length && out.series[0]) out.x = out.series[0].data.map((_, i) => String(i + 1));
    return out;
  }

  // ------------------------------------------------------------------ spec -> ECharts option
  function compact(v, n) {
    const a = Math.abs(v);
    const s = a >= 1e12 ? (v / 1e12).toFixed(1) + "T" : a >= 1e9 ? (v / 1e9).toFixed(1) + "B" : a >= 1e6 ? (v / 1e6).toFixed(1) + "M"
            : a >= 1e4 ? (v / 1e3).toFixed(1) + "K" : (Math.round(v * 100) / 100).toLocaleString(undefined, {maximumFractionDigits: n ?? 2});
    return s.replace(/\.0([TBMK])$/, "$1");
  }
  function sma(closes, n) {
    return closes.map((_, i) => {
      if (i < n - 1) return null;
      let s = 0;
      for (let j = i - n + 1; j <= i; j++) s += closes[j];
      return Math.round((s / n) * 100) / 100;
    });
  }
  function build(c, t) {
    const fmt = (v) => (v == null || isNaN(v) ? "–" : `${c.prefix}${compact(+v)}${c.suffix}`);
    const base = {
      backgroundColor: "transparent", color: t.pal, animationDuration: 400,
      textStyle: {fontFamily: t.fontFamily, color: t.ink},
      title: c.title ? {text: c.title, subtext: c.subtitle, left: 0, top: 0, textStyle: {color: t.ink, fontSize: 15, fontWeight: 600},
                        subtextStyle: {color: t.muted, fontSize: 12}} : undefined,
      tooltip: {trigger: "axis", backgroundColor: t.tip, borderColor: t.axis, textStyle: {color: t.ink, fontSize: 12},
                axisPointer: {type: c.kind === "candlestick" ? "cross" : "line", lineStyle: {color: t.axis},
                              crossStyle: {color: t.axis}, label: {backgroundColor: t.muted}},
                valueFormatter: fmt},
    };
    const top = c.title ? (c.subtitle ? 64 : 44) : 16;
    const many = c.x.length > 60;
    const axisCommon = {axisLine: {lineStyle: {color: t.axis}}, axisTick: {show: false}, axisLabel: {color: t.muted, fontSize: 11},
                        splitLine: {lineStyle: {color: t.grid}}, nameTextStyle: {color: t.muted, fontSize: 11}};
    const zoom = many ? [{type: "inside", xAxisIndex: c.volume ? [0, 1] : [0]},
                         {type: "slider", xAxisIndex: c.volume ? [0, 1] : [0], height: 18, bottom: 6, borderColor: t.grid,
                          textStyle: {color: t.muted}, fillerColor: t.dark ? "rgba(255,255,255,.08)" : "rgba(0,0,0,.06)"}] : undefined;
    const legend = c.series.length + c.ma.length >= 1 ? {top: 0, right: 0, textStyle: {color: t.ink, fontSize: 12},
                                                         icon: "roundRect", itemWidth: 12, itemHeight: 4} : undefined;

    if (/pie|donut|doughnut/.test(c.kind)) {
      return {...base, tooltip: {...base.tooltip, trigger: "item", valueFormatter: fmt},
        legend: {type: "scroll", orient: "vertical", right: 0, top: "middle", textStyle: {color: t.ink, fontSize: 12}},
        series: [{type: "pie", radius: /donut|doughnut/.test(c.kind) ? ["45%", "70%"] : [0, "70%"], center: ["38%", "55%"],
                  data: c.items.slice(0, 8), itemStyle: {borderColor: t.surface, borderWidth: 2, borderRadius: 4},
                  label: {color: t.ink, formatter: "{d}%"}, labelLine: {lineStyle: {color: t.axis}}}]};
    }

    if (c.kind === "candlestick") {
      const s = c.series[0] || {name: "Price", data: []};
      const ohlc = s.data.map((d) => (Array.isArray(d) ? d : [null, null, null, null]));
      const candles = ohlc.map(([o, h, l, cl]) => [o, cl, l, h]);           // ECharts wants open, close, low, high
      const closes = ohlc.map((d) => d[3]);
      const grids = c.volume ? [{left: 8, right: 16, top, height: "58%", containLabel: true},
                                {left: 8, right: 16, top: "78%", bottom: many ? 34 : 8, containLabel: true}]
                             : [{left: 8, right: 16, top, bottom: many ? 34 : 8, containLabel: true}];
      const xAxis = [{type: "category", data: c.x, boundaryGap: true, ...axisCommon, splitLine: {show: false}, gridIndex: 0,
                      axisLabel: {...axisCommon.axisLabel, show: !c.volume}}];
      const yAxis = [{scale: true, ...axisCommon, gridIndex: 0, axisLabel: {...axisCommon.axisLabel, formatter: fmt}}];
      const series = [{type: "candlestick", name: s.name, data: candles,
                       itemStyle: {color: t.up, color0: t.down, borderColor: t.up, borderColor0: t.down}}];
      c.ma.slice(0, 3).forEach((n, i) => series.push({type: "line", name: `MA ${n}`, data: sma(closes, +n), showSymbol: false,
                                                      lineStyle: {width: 1.5, color: t.pal[[1, 6, 3][i]]}, itemStyle: {color: t.pal[[1, 6, 3][i]]}}));
      if (c.volume) {
        xAxis.push({type: "category", data: c.x, gridIndex: 1, ...axisCommon, splitLine: {show: false}});
        yAxis.push({gridIndex: 1, ...axisCommon, splitNumber: 2, axisLabel: {...axisCommon.axisLabel, formatter: (v) => compact(v)}});
        series.push({type: "bar", name: "Volume", xAxisIndex: 1, yAxisIndex: 1, barMaxWidth: 12,
                     data: c.volume.map((v, i) => ({value: v, itemStyle: {color: (ohlc[i][3] >= ohlc[i][0] ? t.up : t.down), opacity: 0.55}})),
                     tooltip: {valueFormatter: (v) => compact(v)}});
      }
      const names = series.filter((x) => x.name !== "Volume").map((x) => x.name);    // volume is coloured up/down, not by a legend swatch
      return {...base, legend: names.length >= 2 ? {...legend, data: names} : undefined, grid: grids, xAxis, yAxis, series, dataZoom: zoom,
              axisPointer: c.volume ? {link: [{xAxisIndex: "all"}]} : undefined};
    }

    const horizontal = /hbar|horizontal/.test(c.kind);
    const isBar = /bar|column|waterfall/.test(c.kind), isArea = /area/.test(c.kind), isScatter = /scatter|dot/.test(c.kind);
    const signed = isBar && c.series.length === 1 && c.series[0].data.some((v) => v < 0);
    const series = c.series.map((s) => {
      const k = s.kind || (isBar ? "bar" : isScatter ? "scatter" : "line");
      const o = {name: s.name, type: k === "area" ? "line" : k, data: s.data};
      if (o.type === "line") Object.assign(o, {showSymbol: c.x.length <= 30, symbolSize: 7, lineStyle: {width: 2},
                                              areaStyle: isArea || k === "area" ? {opacity: c.stacked ? 0.55 : 0.15} : undefined});
      if (o.type === "bar") Object.assign(o, {barMaxWidth: 28, barGap: "8%",
                                             itemStyle: {borderRadius: horizontal ? [0, 4, 4, 0] : [4, 4, 0, 0], borderColor: t.surface, borderWidth: c.series.length > 1 ? 1 : 0}});
      if (o.type === "scatter") o.symbolSize = 9;
      if (c.stacked) o.stack = "all";
      if (signed && o.type === "bar")                                                // gains green, losses red
        o.data = s.data.map((v) => ({value: v, itemStyle: {color: v < 0 ? t.down : t.up, borderRadius: v < 0 ? [0, 0, 4, 4] : [4, 4, 0, 0]}}));
      return o;
    });
    const cat = {type: "category", data: c.x, ...axisCommon, splitLine: {show: false}, name: horizontal ? c.yLabel : c.xLabel,
                 boundaryGap: isBar};
    const val = {type: "value", ...axisCommon, scale: !isBar, name: horizontal ? c.xLabel : c.yLabel,
                 axisLabel: {...axisCommon.axisLabel, formatter: fmt}};
    const lg = c.series.length >= 2 ? legend : undefined;                          // no legend for a single series
    return {...base, legend: lg, series, dataZoom: zoom,
            grid: {left: 8, right: 16, top: lg && !c.title ? 32 : top, bottom: many ? 34 : 8, containLabel: true},
            xAxis: horizontal ? val : cat, yAxis: horizontal ? cat : val};
  }

  // ------------------------------------------------------------------ stat cards
  function changeHtml(ch) {
    if (ch == null || ch === "") return "";
    const s = String(ch).trim(), n = num(s.replace(/[()▲▼↑↓]/g, ""));
    const down = /^[-−▼↓]/.test(s) || /[▼↓]/.test(s) || (n != null && n < 0);
    const up = !down && (/^[+▲↑]/.test(s) || (n != null && n > 0));
    const cls = up ? "rt-up" : down ? "rt-down" : "rt-flat";
    const arrow = up ? "▲ " : down ? "▼ " : "";
    return `<span class="rt-stat__change ${cls}">${arrow}${E(s.replace(/^[▲▼↑↓]\s*/, ""))}</span>`;
  }
  function statsHtml(code) {
    let d;
    try { d = parse(code); } catch (e) {
      d = String(code).split("\n").map((l) => l.trim()).filter(Boolean).map((l) => {
        const m = l.match(/^([^:|]+)[:|]\s*([^|(]+?)\s*(?:[|(]\s*([^)|]+)\)?)?\s*$/);
        return m ? {label: m[1].trim(), value: m[2].trim(), change: m[3] && m[3].trim()} : null;
      }).filter(Boolean);
    }
    d = clean(d);
    const title = d && !Array.isArray(d) ? d.title : "";
    const items = (Array.isArray(d) ? d : (d && (d.items || d.stats || d.cards)) || []).slice(0, 12);
    if (!items.length) throw new Error("no cards in the block");
    return (title ? `<div class="rt-stats__title">${E(title)}</div>` : "") + `<div class="rt-stats">${items.map((i) =>
      `<div class="rt-stat"><div class="rt-stat__label">${E(i.label ?? i.name ?? "")}</div>` +
      `<div class="rt-stat__value${/^\s*[+]\s?[$€£₹¥]?\d/.test(i.value ?? "") ? " rt-up" : /^\s*[-−]\s?[$€£₹¥]?\d/.test(i.value ?? "") ? " rt-down" : ""}">${E(i.value ?? "")}</div>${changeHtml(i.change ?? i.delta)}` +
      `${i.sub || i.note ? `<div class="rt-stat__sub">${E(i.sub || i.note)}</div>` : ""}</div>`).join("")}</div>`;
  }

  // ------------------------------------------------------------------ table view of a chart's data
  function tableHtml(c) {
    let head, rows;
    if (c.items) { head = ["", "Value"]; rows = c.items.map((i) => [i.name, i.value]); }
    else if (c.kind === "candlestick") {
      head = ["", "Open", "High", "Low", "Close", ...(c.volume ? ["Volume"] : [])];
      rows = c.x.map((x, i) => [x, ...((c.series[0] && c.series[0].data[i]) || []), ...(c.volume ? [c.volume[i]] : [])]);
    } else { head = ["", ...c.series.map((s) => s.name)]; rows = c.x.map((x, i) => [x, ...c.series.map((s) => s.data[i])]); }
    const cell = (v, j) => (j === 0 ? E(v) : v == null ? "–" : E(`${c.prefix}${(+v).toLocaleString()}${c.suffix}`));
    return `<div class="rt-table"><div class="rt-table__scroll"><table><thead><tr>${head.map((h, j) => `<th${j ? ' class="rt-right rt-num"' : ""}>${E(h)}</th>`).join("")}</tr></thead>` +
      `<tbody>${rows.map((r) => `<tr>${r.map((v, j) => `<td${j ? ' class="rt-right rt-num"' : ""}>${cell(v, j)}</td>`).join("")}</tr>`).join("")}</tbody></table></div></div>`;
  }

  // ------------------------------------------------------------------ drawing
  let echartsP = null;
  const loadECharts = () => W.echarts ? Promise.resolve() : echartsP || (echartsP = new Promise((res, rej) => {
    const s = document.createElement("script"); s.src = "web/rt-echarts.min.js";
    s.onload = res; s.onerror = () => { echartsP = null; s.remove(); rej(new Error("the chart library could not load")); };
    document.head.append(s);
  }));
  const live = new Set();                  // drawn charts: {el, chart, conf, raw}
  function sweep() { for (const x of live) if (!x.el.isConnected) { try { x.chart.dispose(); } catch (e) {} live.delete(x); } }
  function addButtons(box, withTable) {
    const btns = box.querySelector(".st-code__btns");
    if (!btns || btns.querySelector("[data-rt-view]")) return;
    const v = document.createElement("button");
    v.type = "button"; v.className = "st-btn rt-viewbtn"; v.dataset.rtView = ""; v.textContent = "Code";
    btns.prepend(v);
    if (withTable) {
      const t = document.createElement("button");
      t.type = "button"; t.className = "st-btn rt-viewbtn"; t.dataset.rtChartTable = ""; t.textContent = "Table";
      btns.prepend(t);
    }
  }
  function fail(box, view, msg) {
    delete box.dataset.rtView;
    view.className = "rt-viz rt-diagram--error";
    view.textContent = "This chart could not be drawn, so its data is shown: " + msg;
  }
  function render(box) {
    if (box.dataset.rtChart) return;
    box.dataset.rtChart = "pending";
    const lang = box.dataset.rtLang, code = box.querySelector(":scope > pre").textContent;
    const view = document.createElement("div");
    view.className = "rt-viz";
    box.querySelector(".st-code__head").after(view);
    box.dataset.rtView = "diagram";
    if (lang === "stats" || lang === "kpi") {
      try { view.innerHTML = statsHtml(code); box.dataset.rtChart = "1"; addButtons(box, false); }
      catch (e) { fail(box, view, e.message); }
      return;
    }
    let conf, raw = null;
    try {
      const spec = clean(parse(code));
      if (lang === "echarts") raw = spec; else conf = normalize(spec);
    } catch (e) { fail(box, view, e.message); return; }
    view.innerHTML = `<div class="rt-chart" role="img" aria-label="${E((conf && conf.title) || "Chart")}"></div><div class="rt-chart__table" hidden></div>`;
    const el = view.querySelector(".rt-chart");
    const h = Math.min(640, Math.max(220, +(conf && conf.height) || (conf && conf.kind === "candlestick" ? 420 : /pie|donut/.test((conf && conf.kind) || "") ? 300 : 340)));
    el.style.height = h + "px";
    if (conf) view.querySelector(".rt-chart__table").innerHTML = tableHtml(conf);
    loadECharts().then(() => {
      if (!box.isConnected) return;
      const t = theme();
      const chart = W.echarts.init(el, t.dark ? "dark" : null, {renderer: "svg"});
      const opt = raw ? {backgroundColor: "transparent", color: t.pal, ...raw, textStyle: {fontFamily: t.fontFamily, ...raw.textStyle}} : build(conf, t);
      chart.setOption(opt, true);
      const x = {el, chart, conf, raw};
      live.add(x);
      new ResizeObserver(() => chart.resize()).observe(el);
      box.dataset.rtChart = "1";
      addButtons(box, !!conf);
      sweep();
    }).catch((e) => fail(box, view, e.message));
  }
  // a theme switch draws every chart again in the other mode's colours
  new MutationObserver(() => {
    sweep();
    for (const x of live) {
      const t = theme();
      try {
        x.chart.dispose();
        x.chart = W.echarts.init(x.el, t.dark ? "dark" : null, {renderer: "svg"});
        x.chart.setOption(x.raw ? {backgroundColor: "transparent", color: t.pal, ...x.raw, textStyle: {fontFamily: t.fontFamily, ...x.raw.textStyle}} : build(x.conf, t), true);
        new ResizeObserver(() => x.chart.resize()).observe(x.el);
      } catch (e) { console.warn("richtext charts:", e); }
    }
  }).observe(document.documentElement, {attributes: true, attributeFilter: ["data-theme"]});

  const chat = document.getElementById("chat");
  if (chat) chat.parentElement.addEventListener("click", (e) => {
    const b = e.target.closest("[data-rt-chart-table]");
    if (!b) return;
    const box = b.closest(".st-code"), tb = box.querySelector(".rt-chart__table"), ch = box.querySelector(".rt-chart");
    const show = tb.hidden;
    tb.hidden = !show; ch.hidden = show;
    b.textContent = show ? "Chart" : "Table";
    if (!show) { for (const x of live) if (x.el === ch) x.chart.resize(); }
  });

  async function chapterFigure(kind, source) {
    const spec = clean(parse(source));
    const t = theme(true), config = kind === "chart" ? normalize(spec) : null;
    const option = config ? build(config, t) : {color: t.pal, ...spec, textStyle: {fontFamily: t.fontFamily, ...spec.textStyle}};
    const echarts = await loadECharts().then(() => W.echarts);
    const surface = document.createElement("canvas");
    const chart = echarts.init(surface, null, {renderer: "canvas", width: 880, height: 380, devicePixelRatio: 1});
    try {
      chart.setOption({...option, backgroundColor: "#ffffff", animation: false});
      const png = chart.getDataURL({type: "png", pixelRatio: 1.5, backgroundColor: "#ffffff"}).split(",")[1];
      if (!png || png.length > 1200000) throw new Error("The chart is too large.");
      const title = config?.title || (Array.isArray(spec.title) ? spec.title[0]?.text : spec.title?.text);
      return {png, caption: typeof title === "string" ? title : "Chart"};
    } finally {
      chart.dispose();
    }
  }

  const LANGS = new Set(["chart", "echarts", "stats", "kpi"]);
  W.StrataRichCharts = {handles: (l) => LANGS.has(l), render, normalize, build, statsHtml, theme, clean, chapterFigure};
})(window);
