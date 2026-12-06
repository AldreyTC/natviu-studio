// Natviu Studio extension · shared by the eBird and WikiAves pages: the box, messages to Studio, files.
"use strict";
const NS = {
  pt: (navigator.language || "").toLowerCase().startsWith("pt"),
  tr(en, pt) { return NS.pt ? pt : en; },
  fold: (s) => String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[-'’_]/g, " ").replace(/\s+/g, " ").trim(),
  esc: (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])),
  ask(msg) {
    return new Promise((ok, bad) => chrome.runtime.sendMessage(msg, (r) => {
      if (chrome.runtime.lastError) return bad(new Error(chrome.runtime.lastError.message));
      if (!r || !r.ok) return bad(new Error((r && r.error) || "Studio"));
      ok(r);
    }));
  },
  async queue(site) { return (await NS.ask({ type: "queue", site })).data.items; },
  async file(item) {
    const r = await NS.ask({ type: "file", id: item.id });
    const bin = atob(r.data), bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return new File([bytes], r.name, { type: "image/jpeg" });
  },
  done(item, target) { return NS.ask({ type: "done", id: item.id, target }); },
  /** Puts files in a file field as if the user had chosen them, and tells the page. */
  setFiles(input, files) {
    const dt = new DataTransfer();
    files.forEach((f) => dt.items.add(f));
    input.files = dt.files;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(new Event("change", { bubbles: true }));
  },
  sleep: (ms) => new Promise((ok) => setTimeout(ok, ms)),
  box(title) {
    let el = document.getElementById("natviu-studio-box");
    if (!el) {
      el = document.createElement("div");
      el.id = "natviu-studio-box";
      el.setAttribute("role", "region");
      el.setAttribute("aria-label", "Natviu Studio");
      document.body.appendChild(el);
    }
    el.innerHTML = `<div class="ns-head"><b>Natviu Studio</b> · ${NS.esc(title)}<button type="button" class="ns-x" aria-label="${NS.tr("Close", "Fechar")}">×</button></div><div class="ns-body"></div>`;
    el.querySelector(".ns-x").onclick = () => el.remove();
    return el.querySelector(".ns-body");
  },
};
