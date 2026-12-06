// Natviu Studio extension · WikiAves. Its terms forbid bots and mass operations, so here the extension
// only fills in: the files on the upload page, the species on the edit page. The user ticks the terms
// and clicks every button that sends or saves.
"use strict";
(async () => {
  let items;
  try { items = await NS.queue("wikiaves"); } catch (e) { return; }      // Studio is not open
  const PER_UPLOAD = 13;

  if (location.pathname.startsWith("/registro_enviarmidia.php")) {
    if (!items.length) return;
    const batch = items.slice(0, PER_UPLOAD);
    const b = NS.box(NS.tr("WikiAves upload", "Envio ao WikiAves"));
    b.innerHTML = batch.map((i) => `<div class="ns-row"><span>${NS.esc(i.species)}</span><span class="ns-muted">${NS.esc(i.key)} · ${NS.esc(i.day)}</span></div>`).join("")
      + `<div class="ns-muted">${NS.tr(`${batch.length} of ${items.length} approved photos.`, `${batch.length} de ${items.length} fotos aprovadas.`)}</div>
         <button type="button" class="ns-b" id="ns-fill">${NS.tr("Put the files in", "Pôr os arquivos")}</button>
         <div id="ns-next"></div>`;
    b.querySelector("#ns-fill").onclick = async (ev) => {
      ev.target.disabled = true;
      const input = document.querySelector("input[type=file]");
      if (!input) { b.querySelector("#ns-next").textContent = NS.tr("No file field on this page.", "Não há campo de arquivo nesta página."); return; }
      const files = [];
      for (const i of batch) files.push(await NS.file(i));
      NS.setFiles(input, input.multiple ? files : files.slice(0, 1));
      const n = input.multiple ? batch.length : 1;
      chrome.storage.local.set({ wa_last: batch.slice(0, n) });
      b.querySelector("#ns-next").innerHTML = `<div>${NS.tr("Now tick the terms and click “Enviar Arquivos” yourself.", "Agora marque os termos e clique em “Enviar Arquivos” você mesmo.")}</div>
        <button type="button" class="ns-b" id="ns-sent">${NS.tr("I clicked Enviar: mark as sent", "Cliquei em Enviar: marcar como enviadas")}</button>`;
      b.querySelector("#ns-sent").onclick = async (e2) => {
        e2.target.disabled = true;
        for (const i of batch.slice(0, n)) await NS.done(i, "");
        e2.target.textContent = NS.tr("Marked. Next: name the species of each photo.", "Marcadas. Agora: a espécie de cada foto.");
      };
    };
    return;
  }

  if (location.pathname.startsWith("/editarmidia.php")) {
    const last = (await chrome.storage.local.get("wa_last")).wa_last || [];
    const field = document.querySelector("#especie");
    if (!last.length || !field) return;
    const b = NS.box(NS.tr("Species", "Espécie"));
    b.innerHTML = `<div class="ns-muted">${NS.tr("Which photo is this? Compare with the image on the page; the order can change.", "Qual foto é esta? Compare com a imagem da página; a ordem pode mudar.")}</div>`
      + last.map((i, n) => `<div class="ns-row"><span>${NS.esc(i.species)} <span class="ns-muted">${NS.esc(i.key)}</span></span>
          <button type="button" class="ns-b" data-n="${n}">${NS.tr("Fill in", "Preencher")}</button></div>`).join("")
      + `<div class="ns-muted">${NS.tr("Then pick the name in WikiAves' list and save it yourself.", "Depois escolha o nome na lista do WikiAves e salve você mesmo.")}</div>`;
    b.querySelectorAll("[data-n]").forEach((el) => (el.onclick = () => {
      field.focus();
      field.value = last[+el.dataset.n].species;
      field.dispatchEvent(new Event("input", { bubbles: true }));
      field.dispatchEvent(new KeyboardEvent("keyup", { bubbles: true }));
    }));
  }
})();
