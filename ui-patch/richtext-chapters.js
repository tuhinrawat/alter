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

  async function render(job, format) {
    buttonState(job, true);
    const preview = format === "preview";
    status.textContent = preview ? "Preparing the chapter preview…" : `Creating the ${format === "pdf" ? "PDF" : "Word document"}…`;
    try {
      if (!job.figures) job.figures = await figures(job.blocks);
      if (active !== job) return;
      const payload = {format, title: job.title, markdown: job.markdown, figures: job.figures};
      const response = await fetch(W.StrataHostBase + "/chapters/export", {
        method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload),
        signal: job.abort.signal, cache: "no-store",
      });
      if (!response.ok) {
        const failure = await response.json().catch(() => ({}));
        throw new Error(failure.error || "The chapter exporter did not respond. Check that the Alter host is updated.");
      }
      if (preview) {
        const result = await response.json();
        if (active !== job) return;
        if (!Array.isArray(result.pages) || !result.pages.length) throw new Error("No preview pages were returned.");
        showPages(result);
        job.limited = result.limited;
        job.ready = true;
      } else {
        const blob = await response.blob();
        if (active !== job) return;
        const name = /filename="([a-z0-9.-]+)"/i.exec(response.headers.get("Content-Disposition") || "")?.[1];
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = name || `alter-chapter.${format}`;
        document.body.append(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 30000);
      }
      if (active === job) {
        const saved = preview ? "" : "Download started. ";
        const included = new Set(job.figures.map((figure) => figure.kind + "\n" + figure.source));
        const hasSource = job.blocks.some(({kind, source}) => !included.has(kind + "\n" + source));
        status.textContent = saved + (job.limited ? "The preview shows the first pages. The PDF contains the full chapter. " : "") +
          (hasSource ? "Some figures could not be rendered and appear as source text." : "");
      }
    } catch (error) {
      if (active === job) status.textContent = error?.message || "Chapter export failed.";
    } finally {
      if (active === job) buttonState(job, false);
    }
  }

  function open(button, bubble, markdown) {
    if (active || dialog.open) return;
    const heading = bubble.querySelector(":scope > h1, :scope > p:first-child > strong:first-child, :scope > h2");
    const title = heading?.textContent.trim().replace(/\.$/, "") || "Alter chapter";
    const blocks = [...bubble.querySelectorAll(".st-code[data-rt-done='1']")]
      .filter((box) => KINDS.has(box.dataset.rtLang))
      .map((box) => ({kind: box.dataset.rtLang, source: box.querySelector(":scope > pre")?.textContent || ""}));
    const job = {button, title, markdown, blocks, abort: new AbortController(), ready: false};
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

  function attach(el, bubble, message, streaming) {
    const meta = el.querySelector(".st-msg__meta, .rt-response__actions");
    if (!meta) return;
    let button = meta.querySelector("[data-rt-chapter]");
    if (streaming || !message.text?.trim()) {
      if (button) button.hidden = true;
      return;
    }
    if (!button) {
      button = document.createElement("button");
      button.type = "button";
      button.className = "st-btn rt-chapter__open";
      button.dataset.rtChapter = "";
      button.setAttribute("aria-haspopup", "dialog");
      button.textContent = "Export chapter";
      meta.append(button);
    }
    button.hidden = false;
    button.onclick = () => open(button, bubble, message.text);
  }

  W.AlterChapters = {attach};
})(window);
