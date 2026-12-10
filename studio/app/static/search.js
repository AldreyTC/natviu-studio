/* Natviu Studio · species search. The same rule as the Explore search of Natviu's Auvis app
 * (searchUtils.ts): no accents, no case, hyphens are spaces; exact name first, then names that start
 * with what was typed, then names that contain it; with several words, each word must start a word of
 * the name, the scientific name or the English name, in any order ("rolinha p" finds
 * "Rolinha-do-planalto"). Shared by the computer (app.js) and the tablet (review.js). */

const spFold = (s) => String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "")
  .replace(/[-'’_]/g, " ").replace(/\s+/g, " ").trim();

function spPrepare(list) {
  for (const n of list) {
    n._n = spFold(n.name); n._s = String(n.sci || "").toLowerCase(); n._sf = spFold(n.sci); n._e = spFold(n.en);
    n._w = [n._n, n._sf, n._e].join(" ").split(" ").filter(Boolean);
  }
  return list;
}

function spRank(n, q) {
  if (!q) return 0;
  if (n._n === q || n._s === q || n._sf === q) return 3;
  if (n._n.startsWith(q) || n._sf.startsWith(q)) return 2;
  if (n._n.includes(q) || n._sf.includes(q) || n._e.includes(q)) return 1;
  const terms = q.split(" ");
  if (terms.length > 1 && terms.every((t) => n._w.some((w) => w.startsWith(t)))) return 1;
  return 0;
}

/** The best matches: [{item, rank}], by rank, then groups before species, then name. */
function spFind(list, typed, max = 8) {
  const q = spFold(typed);
  if (!q) return [];
  const out = [];
  for (const n of list) {
    const r = spRank(n, q);
    if (r) out.push({ item: n, rank: r });
  }
  out.sort((a, b) => b.rank - a.rank || (b.item.isGroup ? 1 : 0) - (a.item.isGroup ? 1 : 0)
    || a.item.name.localeCompare(b.item.name, undefined, { sensitivity: "base" }));
  return out.slice(0, max);
}

/** A menu of matches under an input. onPick(name, group) runs when one is chosen (click, or Enter on
 * the highlighted one). Enter with nothing highlighted is left to the page (free text). Call it BEFORE
 * the page sets its own keydown handler on the input. labelOf(groupId) names a group in the menu. */
function spAttach(input, getList, onPick, labelOf) {
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  input.removeAttribute("list");
  input.setAttribute("autocomplete", "off");
  const box = input.parentElement;
  box.classList.add("spwrap");
  const menu = document.createElement("div");
  menu.className = "spmenu";
  menu.hidden = true;
  menu.setAttribute("role", "listbox");
  box.appendChild(menu);
  let found = [], active = -1;
  const draw = () => {
    found = spFind(getList() || [], input.value);
    active = found.length && found[0].rank === 3 ? 0 : -1;     // an exact name is taken by Enter
    paint();
  };
  const paint = () => {
    menu.hidden = !found.length;
    menu.innerHTML = found.map((f, i) => `<button type="button" role="option" class="spopt${i === active ? " on" : ""}" data-i="${i}">
      <b>${esc(f.item.name)}</b> <span class="muted">${esc(f.item.isGroup ? "" : f.item.sci)}</span>
      ${f.item.group && !f.item.isGroup && labelOf ? `<span class="tag">${esc(labelOf(f.item.group))}</span>` : ""}</button>`).join("");
    menu.querySelectorAll("[data-i]").forEach((b) => {
      b.onmousedown = (e) => e.preventDefault();                 // keep the focus in the input
      b.onclick = () => pick(found[+b.dataset.i].item);
    });
  };
  const pick = (n) => {
    input.value = n.name;
    found = []; paint();
    onPick(n.name, n.group || "bird");
  };
  input.addEventListener("input", draw);
  input.addEventListener("blur", () => setTimeout(() => { found = []; paint(); }, 150));
  input.addEventListener("keydown", (e) => {
    if (menu.hidden) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      active = (active + (e.key === "ArrowDown" ? 1 : -1) + found.length) % found.length;
      paint(); e.preventDefault(); e.stopImmediatePropagation();
    } else if (e.key === "Escape") {
      found = []; paint(); e.preventDefault(); e.stopImmediatePropagation();
    } else if (e.key === "Enter" && active >= 0) {
      e.preventDefault(); e.stopImmediatePropagation();
      pick(found[active].item);
    }
  });
}

/** The list for the search: species from /api/species plus the groups as names ("Réptil"). */
function spSearchList(names, groups) {
  return spPrepare([...(groups || []).map((g) => ({ name: g.label, sci: "", en: g.id, group: g.id, isGroup: true })), ...(names || [])]);
}

/** "Model: X 90% · On your checklist: Y", with the doubt when there is one. h() and t() are the page's. */
function bothSides(sc) {
  const s = sc.sides;
  if (!s) return "";
  const on = !s.list ? t("On your checklist: nothing similar")
    : s.also.length ? t("On your checklist: {name} (or {others})", { name: s.list, others: s.also.join(", ") })
      : t("On your checklist: {name}", { name: s.list });
  const why = s.doubt ? t("In doubt: more than one similar bird on your checklist.") : "";
  const day = s.list && !s.at_time ? t("No checklist at the time of the photo: the day's checklists were used.") : "";
  return `<div class="small sides">${h(t("Model: {name} {p}", { name: s.model, p: `${Math.round(s.model_p * 100)}%` }))} · <b>${h(on)}</b></div>`
    + (why || day ? `<div class="muted small">${h([why, day].filter(Boolean).join(" "))}</div>` : "");
}
