"use strict";
(function (W) {
  const KINDS = new Set(["mermaid", "chart", "echarts"]);
  const MAX_FIGURES = 12;
  const MAX_PNG_TEXT = 1200000;
  const dialog = document.createElement("dialog");
  dialog.className = "rt-chapter";
  dialog.setAttribute("aria-labelledby", "rt-chapter-title");
  dialog.innerHTML = `
    <header class="rt-chapter__bar">
      <h2 id="rt-chapter-title">PDF preview</h2>
      <button type="button" class="st-btn" data-close aria-label="Close chapter preview">Close</button>
    </header>
    <div class="rt-chapter__status" role="status"></div>
    <div class="rt-chapter__pages" aria-label="PDF pages" tabindex="0" hidden></div>
    <footer class="rt-chapter__bar rt-chapter__actions">
      <button type="button" class="st-btn" data-retry hidden>Retry preview</button>
      <button type="button" class="st-btn" data-format="docx" disabled>Download Word</button>
      <button type="button" class="st-btn st-btn--primary" data-format="pdf" disabled>Download PDF</button>
    </footer>`;
  document.body.append(dialog);
  const status = dialog.querySelector("[role=status]");
  const pages = dialog.querySelector(".rt-chapter__pages");
  const retry = dialog.querySelector("[data-retry]");
  const downloads = [...dialog.querySelectorAll("[data-format]")];
  let active;

  function buttonState(job, busy) {
    for (const button of downloads) button.disabled = busy || !job.ready;
    retry.hidden = busy || job.ready;
    dialog.setAttribute("aria-busy", String(busy));
  }

  function png(src) {
    const img = new Image();
    img.src = src;
    return img.decode().then(() => {
      if (!img.naturalWidth || !img.naturalHeight) throw new Error("The figure is empty.");
      const scale = Math.min(2, 1800 / Math.max(img.naturalWidth, img.naturalHeight));
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
      canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
      const context = canvas.getContext("2d");
      context.fillStyle = "#fff";
      context.fillRect(0, 0, canvas.width, canvas.height);
      context.drawImage(img, 0, 0, canvas.width, canvas.height);
      const encoded = canvas.toDataURL("image/png").split(",")[1];
      if (!encoded || encoded.length > MAX_PNG_TEXT) throw new Error("The figure is too large.");
      return encoded;
    });
  }

  async function figures(blocks) {
    const images = new Map();
    for (const {kind, source} of blocks) {
      const key = kind + "\n" + source;
      if (images.has(key)) continue;
      images.set(key, (async () => {
        if (kind === "mermaid") {
          const rendered = await W.StrataRichLive.mermaidSvg(source, true);
          if (!rendered.ok) throw new Error(rendered.error);
          return {kind, source, caption: "Flow diagram", png: await png(rendered.src)};
        }
        const rendered = await W.StrataRichCharts.chapterFigure(kind, source);
        return {kind, source, caption: rendered.caption, png: rendered.png};
      })());
      if (images.size >= MAX_FIGURES) break;
    }
    const settled = await Promise.allSettled(images.values());
    return settled.filter((v) => v.status === "fulfilled").map((v) => v.value);
  }

  function showPages(result) {
    pages.replaceChildren(...result.pages.map((data, i) => {
      const page = document.createElement("img");
      page.src = "data:image/png;base64," + data;
      page.alt = "Page " + (i + 1);
      page.loading = i === 0 ? "eager" : "lazy";
      return page;
    }));
    pages.hidden = false;
    pages.scrollTop = 0;
  }

  const formatLabel = (format) => format === "pdf" ? "PDF" : "Word document";

  function snapshot(bubble, markdown) {
    const heading = bubble.querySelector(":scope > h1, :scope > p:first-child > strong:first-child, :scope > h2");
    const title = heading?.textContent.trim().replace(/\.$/, "") || "Alter chapter";
    return {title, markdown, bubble};
  }

  function createJob({title, markdown, bubble}) {
    const blocks = [...bubble.querySelectorAll(".st-code[data-rt-done='1']")]
      .filter((box) => KINDS.has(box.dataset.rtLang))
      .map((box) => ({kind: box.dataset.rtLang, source: box.querySelector(":scope > pre")?.textContent || ""}));
    return {title, markdown, blocks};
  }

  async function request(job, format, signal) {
    job.figures ??= await figures(job.blocks);
    signal?.throwIfAborted();
    const response = await fetch(W.StrataHostBase + "/chapters/export", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({format, title: job.title, markdown: job.markdown, figures: job.figures}),
      signal, cache: "no-store",
    });
    if (!response.ok) {
      const failure = await response.json().catch(() => ({}));
      throw new Error(failure.error || "The chapter exporter did not respond. Check that the Alter host is updated.");
    }
    return response;
  }

  function figureWarning(job) {
    const rendered = new Set(job.figures.map(({kind, source}) => kind + "\n" + source));
    return job.blocks.some(({kind, source}) => !rendered.has(kind + "\n" + source))
      ? "Some figures appear as source text." : "";
  }

  async function download(job, format, signal) {
    const response = await request(job, format, signal);
    const blob = await response.blob();
    signal?.throwIfAborted();
    const name = /filename="([a-z0-9.-]+)"/i.exec(response.headers.get("Content-Disposition") || "")?.[1];
    const link = document.createElement("a"), url = URL.createObjectURL(blob);
    link.href = url;
    link.download = name || `alter-chapter.${format}`;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
    return [`${formatLabel(format)} download started.`, figureWarning(job)].filter(Boolean).join(" ");
  }

  async function render(job, format) {
    buttonState(job, true);
    const preview = format === "preview";
    status.textContent = preview ? "Preparing the chapter preview…" : `Creating the ${formatLabel(format)}…`;
    try {
      if (preview) {
        const response = await request(job, format, job.abort.signal);
        const result = await response.json();
        if (active !== job) return;
        if (!Array.isArray(result.pages) || !result.pages.length) throw new Error("No preview pages were returned.");
        showPages(result);
        job.ready = true;
        status.textContent = [
          result.limited ? "The preview shows the first pages. The PDF contains the full chapter." : "",
          figureWarning(job)
        ].filter(Boolean).join(" ");
      } else {
        const message = await download(job, format, job.abort.signal);
        if (active === job) status.textContent = message;
      }
    } catch (error) {
      if (active === job) status.textContent = error?.message || "Chapter export failed.";
    } finally {
      if (active === job) buttonState(job, false);
    }
  }

  function open(button, chapter) {
    if (active || dialog.open) return;
    const job = {...createJob(chapter), button, abort: new AbortController(), ready: false};
    active = job;
    dialog.showModal();
    render(job, "preview");
  }
  dialog.querySelector("[data-close]").addEventListener("click", () => dialog.close());
  retry.addEventListener("click", () => { if (active) render(active, "preview"); });
  for (const button of downloads) button.addEventListener("click", () => {
    if (active?.ready && !button.disabled) render(active, button.dataset.format);
  });
  dialog.addEventListener("close", () => {
    const job = active;
    active = undefined;
    job?.abort.abort();
    pages.replaceChildren();
    pages.hidden = true;
    status.textContent = "";
    if (job?.button.isConnected) job.button.focus();
  });

  const chapters = new WeakMap();

  function attach(row, bubble, markdown) {
    let controls = chapters.get(row);
    if (!controls) {
      row.innerHTML = `
        <span class="rt-created__name"></span>
        <div class="rt-created__actions" role="group" aria-label="Chapter actions">
          <button type="button" class="rt-created__action" data-chapter="preview" aria-haspopup="dialog" aria-label="Preview chapter">Preview</button>
          <button type="button" class="rt-created__action" data-chapter="pdf" aria-label="Download chapter as PDF">PDF</button>
          <button type="button" class="rt-created__action" data-chapter="docx" aria-label="Download chapter as Word">Word</button>
        </div>
        <div class="rt-created__status" role="status"></div>`;
      const name = row.querySelector(".rt-created__name");
      const notice = row.querySelector(".rt-created__status");
      const actions = row.querySelector(".rt-created__actions");
      const buttons = [...actions.querySelectorAll("button")];
      controls = {name};
      chapters.set(row, controls);
      actions.addEventListener("click", async (event) => {
        const button = event.target.closest("[data-chapter]");
        if (!button || actions.getAttribute("aria-busy") === "true") return;
        const format = button.dataset.chapter;
        if (format === "preview") return open(button, controls.chapter);
        actions.setAttribute("aria-busy", "true");
        for (const action of buttons) action.setAttribute("aria-disabled", "true");
        notice.textContent = `Creating the ${formatLabel(format)}…`;
        try {
          const job = createJob(controls.chapter);
          const message = await download(job, format);
          if (typeof toast === "function" && !figureWarning(job)) {
            notice.textContent = "";
            toast("ok", message);
          } else notice.textContent = message;
        } catch (error) {
          notice.textContent = error?.message || "Chapter export failed.";
        } finally {
          actions.removeAttribute("aria-busy");
          for (const action of buttons) action.removeAttribute("aria-disabled");
        }
      });
    }
    controls.chapter = snapshot(bubble, markdown);
    if (controls.name.textContent !== controls.chapter.title) {
      controls.name.textContent = controls.chapter.title;
      controls.name.title = controls.chapter.title;
    }
  }

  W.AlterChapters = {attach};
})(window);
