// Natviu Studio extension · eBird checklist pages. On the checklist's media page it attaches the photos
// the user approved in Studio, each to its species, one at a time, after the user clicks "Attach".
// It only uses what is on the page; it never changes species, counts or anything else of the checklist.
"use strict";
(async () => {
  const m = location.pathname.match(/^\/checklist\/(S\d+)(\/media)?/);
  if (!m) return;
  const sub = m[1], media = Boolean(m[2]);
  let items;
  try { items = (await NS.queue("ebird")).filter((i) => i.target === sub); } catch (e) { return; }   // Studio is not open
  if (!items.length) return;

  if (!media) {
    const b = NS.box(sub);
    b.innerHTML = `<div>${NS.tr(`${items.length} photos approved in Studio for this checklist.`, `${items.length} fotos aprovadas no Estúdio para esta lista.`)}</div>
      <a href="/checklist/${sub}/media">${NS.tr("Open the media page to attach them", "Abrir a página de mídia para anexar")}</a>`;
    return;
  }

  /** {input, heading} of each species on the media page, in page order. */
  const fields = () => {
    const out = [];
    let heading = "";
    document.querySelectorAll("h1, h2, h3, h4, input[type=file]").forEach((el) => {
      if (el.tagName === "INPUT") out.push({ input: el, heading });
      else heading = el.textContent || "";
    });
    return out;
  };
  const fieldFor = (item) => {
    const all = fields();
    const sci = NS.fold(item.sci), name = NS.fold(item.species);
    return (all.find((f) => sci && NS.fold(f.heading).includes(sci))
         || all.find((f) => name && NS.fold(f.heading).includes(name)) || {}).input;
  };
  /** The photo shows on eBird's page (its file name has the photo number). Our own box does not count. */
  const onPage = (item) => {
    const box = document.getElementById("natviu-studio-box");
    const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let n = walk.nextNode(); n; n = walk.nextNode()) {
      if (box && box.contains(n)) continue;
      if (n.nodeValue.includes(item.key)) return true;
    }
    return [...document.querySelectorAll("img[alt], [title]")].some((el) => !(box && box.contains(el))
      && ((el.getAttribute("alt") || "") + (el.getAttribute("title") || "")).includes(item.key));
  };

  const draw = (state) => {
    const b = NS.box(sub);
    b.innerHTML = items.map((i) => `<div class="ns-row"><span>${NS.esc(i.species)} <span class="ns-muted">${NS.esc(i.key)}</span></span>
        <span class="${state[i.id] === "ok" ? "ns-ok" : state[i.id] ? "ns-bad" : "ns-muted"}">${NS.esc({
          ok: NS.tr("attached", "anexada"), wait: NS.tr("sending…", "enviando…"), nofield: NS.tr("species not on the page", "espécie não está na página"),
          late: NS.tr("not seen yet: check the page", "ainda não apareceu: confira a página"), err: NS.tr("error", "erro"),
        }[state[i.id]] || "")}</span></div>`).join("")
      + `<div class="ns-muted">${NS.tr("Each photo goes to its species. eBird saves by itself.", "Cada foto vai para a sua espécie. O eBird salva sozinho.")}</div>
         <button type="button" class="ns-b" ${Object.keys(state).length ? "disabled" : ""}>${NS.tr(`Attach ${items.length} photos`, `Anexar ${items.length} fotos`)}</button>`;
    const go = b.querySelector("button.ns-b");
    if (go) go.onclick = () => attach(state);
  };

  async function attach(state) {
    for (const item of items) {
      if (onPage(item)) { await NS.done(item, sub); state[item.id] = "ok"; draw(state); continue; }   // already there
      const input = fieldFor(item);
      if (!input) { state[item.id] = "nofield"; draw(state); continue; }
      state[item.id] = "wait"; draw(state);
      try {
        NS.setFiles(input, [await NS.file(item)]);
        let seen = false;
        for (let s = 0; s < 90 && !seen; s++) { await NS.sleep(1000); seen = onPage(item); }
        if (seen) { await NS.done(item, sub); state[item.id] = "ok"; } else state[item.id] = "late";
      } catch (e) {
        state[item.id] = "err";
      }
      draw(state);
      await NS.sleep(2000);    // one at a time, gently
    }
  }

  for (let s = 0; s < 20 && !fields().length; s++) await NS.sleep(500);   // the page builds its fields after loading
  draw({});
})();
