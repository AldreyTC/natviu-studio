// Natviu Studio · review from a tablet or phone. Plain JavaScript, no build step.
// Only the review: stars, reject, species of the scenes, approve the day. Texts as in app.js: English inside t().
"use strict";

const R = { lang: "en", strings: {}, days: [], day: null, mode: "species", filter: "check", min: 0,
            view: null, photos: [], byKey: {}, names: false, viewer: null };

function t(msg, values) {
  let s = R.strings[msg] || msg;
  if (values) s = s.replace(/\{(\w+)\}/g, (m, k) => (k in values ? values[k] : m));
  return s;
}
const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const $ = (sel) => document.querySelector(sel);
const pretty = (name) => String(name || "").replace(/-/g, " ");
const starText = (n) => (n ? "★".repeat(n) : "");
const fmtDay = (iso) => (iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}` : "");
const thumb = (key, big) => `/api/thumb/${R.day}/${encodeURIComponent(key)}${big ? "?size=l" : ""}`;

class LoginNeeded extends Error {}

async function api(path, body) {
  const opt = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json", "X-Studio": "1" }, body: JSON.stringify(body),
  };
  const r = await fetch(path, opt);
  const data = await r.json().catch(() => ({}));
  if (r.status === 401) { showLogin(); throw new LoginNeeded(); }
  if (!r.ok) throw new Error(data.detail || data.error || r.statusText);
  return data;
}

let toastTimer;
function toast(msg, err) {
  const el = $("#toast");
  el.textContent = msg;
  el.className = "show" + (err ? " err" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (el.className = ""), err ? 7000 : 3000);
}
const fail = (e) => { if (!(e instanceof LoginNeeded)) toast(e.message || String(e), true); };

// ---------- entry with the code shown on the computer ----------

function showLogin(msg) {
  $("#head").innerHTML = "";
  $("#viewer").hidden = true;
  $("#screen").innerHTML = `<form class="login card" id="login">
    <h1>${h(t("Review from the tablet"))}</h1>
    <p class="lead">${h(t("Type the code shown on the computer screen, in Studio."))}</p>
    <input class="i code" id="code" inputmode="numeric" autocomplete="one-time-code" maxlength="6" pattern="[0-9]*"
      aria-label="${h(t("Code"))}" placeholder="000000">
    <button class="b p" type="submit">${h(t("Enter"))}</button>
    ${msg ? `<div class="warn">${h(msg)}</div>` : ""}
  </form>`;
  $("#code").focus();
  $("#login").onsubmit = (e) => { e.preventDefault(); login($("#code").value); };
}

async function login(code) {
  try {
    await api("/api/login", { code: String(code).trim() });
    await loadDays();
  } catch (e) {
    if (!(e instanceof LoginNeeded)) showLogin(e.message);
  }
}

// ---------- days and the two modes ----------

async function loadDays() {
  const r = await api("/api/days");
  R.days = r.days;
  if (!R.days.length) {
    $("#screen").innerHTML = `<div class="empty">${h(t("The expedition folder has no day folders yet."))}</div>`;
    return;
  }
  if (!R.day || !R.days.some((d) => d.day === R.day)) {
    const next = R.days.find((d) => d.identified && !d.approved.at) || R.days.find((d) => d.identified) || R.days[0];
    R.day = next.day;
  }
  await loadDay();
}

async function loadDay() {
  $("#screen").innerHTML = `<div class="empty">${h(t("Loading…"))}</div>`;
  try {
    const [v, p] = await Promise.all([api(`/api/scenes/${R.day}`), api(`/api/day/${R.day}`)]);
    R.view = v;
    R.photos = p.photos;
    R.byKey = Object.fromEntries(R.photos.map((x) => [x.key, x]));
  } catch (e) { fail(e); return; }
  draw();
  if (!R.names) loadNames();
}

async function loadNames() {
  try {
    const r = await api("/api/species");
    $("#spnames").innerHTML = r.names.map((n) => `<option value="${h(n.name)}">${h(n.sci)}</option>`).join("");
    R.names = r.names;
    R.spl = null;
  } catch (e) { /* the field still accepts typed names */ }
}

function head() {
  const opt = (d) => `<option value="${d.day}" ${d.day === R.day ? "selected" : ""}>${h(fmtDay(d.day))} · ${h(pretty(d.place || d.folders[0]))}${d.approved.at ? " ✓" : ""}</option>`;
  $("#head").innerHTML = `<select class="i" id="day" aria-label="${h(t("Expedition days"))}">${R.days.map(opt).join("")}</select>
    <div class="modes" role="tablist">
      <button type="button" role="tab" data-mode="species" aria-selected="${R.mode === "species"}" class="b small${R.mode === "species" ? " p" : ""}">${h(t("Species"))}</button>
      <button type="button" role="tab" data-mode="stars" aria-selected="${R.mode === "stars"}" class="b small${R.mode === "stars" ? " p" : ""}">${h(t("Stars"))}</button>
    </div>`;
  $("#day").onchange = (e) => { R.day = e.target.value; loadDay(); };
  document.querySelectorAll("[data-mode]").forEach((el) => (el.onclick = () => { R.mode = el.dataset.mode; draw(); window.scrollTo(0, 0); }));
}

function draw() {
  document.documentElement.lang = R.lang === "pt" ? "pt-BR" : "en";
  head();
  if (R.mode === "stars") drawStars(); else drawSpecies();
}

// ---------- Species: one card per scene ----------

const STATUS = () => ({ confirmed: t("Species confirmed"), suggested: t("Species suggested"), pending: t("Species pending"), no_bird: t("No bird found"), discarded: t("Discarded") });
const pct = (p) => `${Math.round(p * 100)}%`;
const groupTag = (sc) => sc.group && !sc.group_suggested ? ` <span class="tag">${h(sc.group_label)}</span>` : "";

/** The group of a typed name: a name of a group list wins; a bird name is a bird; else the hint. */
function groupOf(name, hint) {
  const f = spFold(name);
  const n = (Array.isArray(R.names) ? R.names : []).find((x) => spFold(x.name) === f || spFold(x.sci) === f);
  if (n) return n.group || "bird";
  return hint || "";
}
function spAll() {
  const groups = (R.view && R.view.groups) || [];
  if (!R.spl || R.splGroups !== groups.length) { R.spl = spSearchList(Array.isArray(R.names) ? R.names : [], groups); R.splGroups = groups.length; }
  return R.spl;
}
const groupLabel = (id) => (((R.view && R.view.groups) || []).find((g) => g.id === id) || {}).label || id;
const groupSelect = (sc) => ((R.view && R.view.groups) || []).length ? `<select class="i grp" data-grp="${h(sc.scene)}" aria-label="${h(t("Not a bird? Choose the group"))}">
    <option value="">${h(t("Not a bird?"))}</option>${R.view.groups.map((g) => `<option value="${h(g.id)}">${h(g.label)}</option>`).join("")}</select>` : "";
/** One tap per group, for a scene where the detector found no bird (an iguana, a landscape…). */
const groupChips = (sc) => ((R.view && R.view.groups) || []).map((g) => `<button class="b small${sc.group === g.id && !sc.group_suggested ? " p" : ""}" type="button" data-pick="" data-group="${h(g.id)}" data-scene="${h(sc.scene)}">${h(g.label)}</button>`).join("");
const hintOf = (sc) => (sc.group_suggested || (sc.status === "confirmed" && sc.group) ? sc.group : "");

function sceneCard(sc) {
  const top = sc.top[0];
  const others = sc.top.slice(sc.status === "confirmed" ? 0 : 1, 5).filter((o) => o.name !== sc.current && (o.p >= 0.01 || o.on_list || (sc.sides && o.name === sc.sides.model)))
    .slice(0, 3).map((o) => `<button class="b small" type="button" data-pick="${h(o.name)}" data-scene="${h(sc.scene)}">${h(o.name)} · ${pct(o.p)}</button>`).join("");
  const name = sc.current || (top ? top.name : "");
  return `<div class="card scene st-${sc.status}">
    <button class="cover" type="button" data-scene-open="${h(sc.scene)}" aria-label="${h(t("See the photos of the scene"))}">
      <img loading="lazy" src="${thumb(sc.best)}" alt="">
      <span class="count">${sc.keys.length > 1 ? h(t("{n} photos", { n: sc.keys.length })) : ""}</span>
      <span class="stars">${starText(sc.stars[sc.best])}</span>
    </button>
    <div class="l1"><span class="small">${h(sc.time.slice(0, 5))} · ${h(pretty(sc.place))}</span><span class="tag st">${h(STATUS()[sc.status])}</span>${groupTag(sc)}</div>
    ${sc.group_suggested ? `
      <div class="sugg"><span class="spname">${h(t("Looks like: {group}", { group: sc.group_label.toLowerCase() }))}</span> <span class="muted small">${pct(sc.group_p)}</span></div>
      <div class="btns">${(sc.group_top || []).slice(0, 3).map((o) => `<button class="b small" type="button" data-pick="${h(o.name)}" data-group="${h(sc.group)}" data-scene="${h(sc.scene)}">${h(o.name)} · ${pct(o.p)}</button>`).join("")}
        <button class="b small" type="button" data-pick="" data-group="${h(sc.group)}" data-scene="${h(sc.scene)}">${h(t("Just “{group}”", { group: sc.group_label }))}</button></div>
      <div class="muted small">${h(t("Not a bird: it stays out of eBird. Choose the name or type it."))}</div>`
    : sc.birds.length ? `
      <div class="sugg"><span class="spname">${h(name || t("Species pending"))}</span>
        ${top && sc.status !== "confirmed" && !sc.sides ? `<span class="muted small">${pct(top.p)}${top.on_list ? " · " + h(t("on your checklist")) : ""}</span>` : ""}</div>
      ${bothSides(sc)}
      ${others ? `<div class="btns">${others}</div>` : ""}
      <div class="seg">
        <input class="i" data-type="${h(sc.scene)}" placeholder="${h(t("Type another species"))}" aria-label="${h(t("Species"))}">
        ${sc.status !== "confirmed" && name ? `<button class="b p" type="button" data-pick="${h(name)}" data-scene="${h(sc.scene)}">${h(t("Confirm"))}</button>` : ""}
        ${sc.status === "confirmed" ? `<button class="b small" type="button" data-pick="" data-scene="${h(sc.scene)}">${h(t("Undo confirmation"))}</button>` : ""}
      </div>`
    : `${sc.confirmed ? `<div class="sugg"><span class="spname">${h(sc.confirmed)}</span></div>` : ""}
      <div class="muted small">${h(t("The detector found no bird here. Stars: 1 if alone, 2 in a burst."))}</div>
      <div class="small">${h(t("Not a bird? Choose the group (it stays out of eBird):"))}</div>
      <div class="btns">${groupChips(sc)}</div>
      <div class="seg"><input class="i" data-type="${h(sc.scene)}" placeholder="${h(t("A bird after all? Type the species"))}" aria-label="${h(t("Name"))}">
        ${sc.status === "confirmed" ? `<button class="b small" type="button" data-pick="" data-scene="${h(sc.scene)}">${h(t("Undo confirmation"))}</button>` : ""}</div>`}
    ${sc.group_suggested || !sc.birds.length ? "" : `<div class="seg">${groupSelect(sc)}</div>`}
  </div>`;
}

function drawSpecies() {
  const v = R.view;
  if (!v.ran) {
    $("#screen").innerHTML = `<div class="empty">${h(t("This day has not been identified yet. Identify it on the computer, in Identify."))}</div>`;
    return;
  }
  const c = v.counts || {};
  const toCheck = (c.suggested || 0) + (c.pending || 0);
  if (R.filter === "no_bird" && !c.no_bird) R.filter = "check";
  const shown = v.scenes.filter((s) => R.filter === "all" || (R.filter === "no_bird" ? s.status === "no_bird" || (s.status === "confirmed" && !s.birds.length) : s.status === "suggested" || s.status === "pending"));
  const ap = v.approved || {};
  $("#screen").innerHTML = `
    <div class="filters">
      <button class="b small${R.filter === "check" ? " p" : ""}" type="button" data-filter="check">${h(t("To check"))} (${toCheck})</button>
      ${c.no_bird ? `<button class="b small${R.filter === "no_bird" ? " p" : ""}" type="button" data-filter="no_bird">${h(t("No bird"))} (${c.no_bird})</button>` : ""}
      <button class="b small${R.filter === "all" ? " p" : ""}" type="button" data-filter="all">${h(t("All"))} (${v.scenes.length})</button>
    </div>
    ${R.filter === "check" && c.no_bird ? `<div class="muted small">${h(t("Scenes with no bird found: {n}. An iguana or a landscape the detector missed is under “No bird”.", { n: c.no_bird }))}</div>` : ""}
    <div class="scenes">${shown.map(sceneCard).join("") || `<div class="empty">${h(R.filter === "check" ? t("Nothing left to check on this day.") : t("No scene here."))}</div>`}</div>
    <div class="approve">
      <div class="small">${ap.at ? h(t("Day approved at {time}.", { time: ap.at.slice(11, 16) })) + " " : ""}${h(t("Suggested: {a}. Pending: {b}. Confirmed: {c}.", { a: c.suggested || 0, b: c.pending || 0, c: c.confirmed || 0 }))}</div>
      <button class="b p" type="button" id="approve">${h(ap.at ? t("Approve again") : t("Approve the day"))}</button>
    </div>`;
  document.querySelectorAll("[data-filter]").forEach((el) => (el.onclick = () => { R.filter = el.dataset.filter; drawSpecies(); }));
  document.querySelectorAll("[data-pick]").forEach((el) => (el.onclick = () => confirmScene(el.dataset.scene, el.dataset.pick, el.dataset.group)));
  document.querySelectorAll("[data-type]").forEach((el) => {
    spAttach(el, spAll, (name, group) => confirmScene(el.dataset.type, name, group), groupLabel);
    el.addEventListener("keydown", (e) => {
      const v = el.value.trim(), sc = R.view.scenes.find((s) => s.scene === el.dataset.type);
      if (e.key === "Enter" && v) { e.preventDefault(); confirmScene(el.dataset.type, v, groupOf(v, sc ? hintOf(sc) : "")); }
    });
  });
  document.querySelectorAll("[data-grp]").forEach((el) => (el.onchange = () => { if (el.value) confirmScene(el.dataset.grp, "", el.value); }));
  document.querySelectorAll("[data-scene-open]").forEach((el) => (el.onclick = () => {
    const sc = v.scenes.find((s) => s.scene === el.dataset.sceneOpen);
    openViewer(sc.keys.filter((k) => R.byKey[k]), Math.max(0, sc.keys.indexOf(sc.best)));
  }));
  $("#approve").onclick = approveDay;
}

async function confirmScene(scene, species, group) {
  try {
    await api(`/api/confirm/${R.day}`, group ? { scene, species, group } : { scene, species });
    R.view = await api(`/api/scenes/${R.day}`);
    drawSpecies();
    const label = species || ((R.view.groups || []).find((g) => g.id === group) || {}).label;
    toast(label ? t("Saved: {name}", { name: label }) : t("Confirmation undone"));
  } catch (e) { fail(e); }
}

async function approveDay() {
  const c = R.view.counts || {};
  if (!confirm(t("Approve this day? The {n} suggested species are accepted. Pending ones stay pending.", { n: c.suggested || 0 }))) return;
  try {
    const r = await api(`/api/approve/${R.day}`, {});
    toast(t("Day approved. The computer sees it now."));
    const d = R.days.find((x) => x.day === R.day);
    if (d) d.approved = r.approved;
    await loadDay();
  } catch (e) { fail(e); }
}

// ---------- Stars: every photo of the day ----------

function starsShown() {
  return R.photos.filter((p) => (R.min === -1 ? p.develop : R.min === 0 || (p.stars || 0) >= R.min));
}

// The "develop" mark: a small badge on the thumbnail and a toggle in the large view.
const devBadge = (p) => (p.develop ? `<span class="devmark" title="${h(t("Marked to develop"))}">✓</span>` : "")
  + (p.record ? `<span class="recmark" title="${h(t("Only record of the scene"))}">${h(t("Only record"))}</span>` : "");

function drawStars() {
  const ps = starsShown();
  const chip = (n, label) => `<button class="b small${R.min === n ? " p" : ""}" type="button" data-min="${n}">${label}</button>`;
  $("#screen").innerHTML = `
    <div class="filters">${chip(0, h(t("All")))}${chip(3, "3★+")}${chip(4, "4★+")}${chip(5, "5★")}${chip(-1, "✓ " + h(t("To develop")))}
      <span class="small">${h(t("{n} shown", { n: ps.length }))}</span></div>
    <div class="tgrid">${ps.map((p) => `<button class="th${p.rejected ? " rej" : ""}" type="button" data-key="${h(p.key)}" aria-label="${h(p.name)}">
        <img loading="lazy" src="${thumb(p.key)}" alt="">
        <span class="l1"><span class="stars">${starText(p.stars)}</span>${devBadge(p)}<span class="small">${h(p.time.slice(0, 5))}</span></span>
        <span class="sp${p.species ? "" : " pend"}">${h(p.species || (p.suggested ? t("{name}?", { name: p.suggested }) : t("Species pending")))}</span>
      </button>`).join("") || `<div class="empty">${h(t("No photo matches the filters."))}</div>`}</div>`;
  document.querySelectorAll("[data-min]").forEach((el) => (el.onclick = () => { R.min = +el.dataset.min; drawStars(); }));
  const keys = ps.map((p) => p.key);
  document.querySelectorAll(".tgrid [data-key]").forEach((el) => (el.onclick = () => openViewer(keys, keys.indexOf(el.dataset.key))));
}

// ---------- full-screen photo: swipe, stars, reject ----------

function openViewer(keys, i) {
  if (!keys.length) return;
  R.viewer = { keys, i };
  R.only = false;
  $("#viewer").hidden = false;
  document.body.classList.add("noscroll");
  drawViewer();
}

function closeViewer() {
  R.viewer = null;
  $("#viewer").hidden = true;
  document.body.classList.remove("noscroll");
  draw();
}

function drawViewer() {
  const V = R.viewer;
  const p = R.byKey[V.keys[V.i]];
  $("#viewer").innerHTML = `
    <div class="vtop">
      <button class="b small" type="button" id="vclose">${h(t("Close"))}</button>
      <span class="small">${V.i + 1} / ${V.keys.length} · ${h(p.time.slice(0, 5))} · ${h(p.name)}</span>
      ${p.rejected ? `<span class="tag rejtag">${h(t("Rejected"))}</span>` : ""}
      ${p.record ? `<span class="tag">${h(t("Only record"))}</span>` : ""}
    </div>
    <div class="vpic" id="vpic"><img src="${thumb(p.key, true)}" alt="${h(p.species || p.name)}"></div>
    <div class="vbar">
      ${speciesBlock(p)}
      <div class="starbtns big" role="group" aria-label="${h(t("Stars"))}">
        ${[1, 2, 3, 4, 5].map((n) => `<button type="button" data-set="${n}" class="${(p.stars || 0) >= n ? "on" : ""}" aria-label="${h(t("{n} stars", { n }))}">★</button>`).join("")}
      </div>
      <div class="btns">
        <button class="b" type="button" id="vprev" ${V.i ? "" : "disabled"} aria-label="${h(t("Previous photo"))}">‹</button>
        <button class="b${p.rejected ? " p" : ""}" type="button" id="vrej">${h(p.rejected ? t("Keep") : t("Reject"))}</button>
        <button class="b${p.develop ? " p" : ""}" type="button" id="vdev" aria-pressed="${p.develop}" ${p.rejected ? "disabled" : ""}>${h(p.develop ? "✓ " + t("Develop") : t("Develop"))}</button>
        <button class="b" type="button" id="vnext" ${V.i < V.keys.length - 1 ? "" : "disabled"} aria-label="${h(t("Next photo"))}">›</button>
      </div>
      <div class="small">${h(p.origin === "you" ? t("Your rating") : p.origin === "automatic" ? t("Automatic rating") : p.origin === "xmp" ? t("Rating from the .xmp") : t("Not rated"))}
        · ${h(p.develop_yours ? (p.develop ? t("you marked it to develop") : t("you left it out of Develop")) : (p.develop ? t("goes to Develop (automatic)") : t("not for Develop (automatic)")))}</div>
    </div>`;
  $("#vclose").onclick = closeViewer;
  $("#vprev").onclick = () => step(-1);
  $("#vnext").onclick = () => step(1);
  $("#vrej").onclick = () => setMark(p, { rejected: !p.rejected });
  $("#vdev").onclick = () => setMark(p, { develop: !p.develop });
  document.querySelectorAll("#viewer [data-set]").forEach((el) => (el.onclick = () => setMark(p, { stars: +el.dataset.set === p.stars ? null : +el.dataset.set })));
  bindSpecies(p);
  const pic = $("#vpic");
  let x0 = null;
  pic.ontouchstart = (e) => { x0 = e.touches.length === 1 ? e.touches[0].clientX : null; };
  pic.ontouchend = (e) => {
    if (x0 === null) return;
    const dx = e.changedTouches[0].clientX - x0;
    if (Math.abs(dx) > 50) step(dx < 0 ? 1 : -1);
    x0 = null;
  };
  const next = V.keys[V.i + 1];
  if (next) new Image().src = thumb(next, true);   // ready before the swipe
}

// The species of the photo's scene, in the large view: all the options and a field to type another.
function sceneOf(key) {
  return R.view && R.view.scenes ? R.view.scenes.find((s) => s.keys.includes(key)) : null;
}

function speciesBlock(p) {
  const sc = sceneOf(p.key);
  const name = p.species || (sc && sc.current) || "";
  if (!sc) {
    return `<div class="sp${name ? "" : " pend"}">${h(name || t("Species pending"))}</div>`;
  }
  const opts = sc.top.filter((o) => o.name !== sc.confirmed)
    .map((o) => `<button class="b small" type="button" data-vpick="${h(o.name)}" data-group="bird">${h(o.name)} · ${pct(o.p)}${o.on_list ? " ●" : ""}</button>`).join("");
  const gopts = (sc.group_top || []).filter((o) => o.name !== sc.confirmed)
    .map((o) => `<button class="b small" type="button" data-vpick="${h(o.name)}" data-group="${h(sc.ai_group)}">${h(o.name)} · ${pct(o.p)}</button>`).join("");
  const chips = (R.view.groups || []).map((g) => `<button class="b small${sc.group === g.id && !sc.group_suggested ? " p" : ""}" type="button" data-vpick="" data-group="${h(g.id)}">${h(g.label)}</button>`).join("");
  const own = sc.names[p.key] || "";
  const split = new Set(Object.values(sc.names)).size > 1;
  const shown = sc.confirmed || (sc.current ? t("{name}?", { name: sc.current })
    : sc.group_suggested ? t("Looks like: {group}", { group: sc.group_label.toLowerCase() }) + ` (${pct(sc.group_p)})` : t("Species pending"));
  return `<div class="vsp">
      <div><span class="sp${sc.status === "confirmed" ? "" : " pend"}">${h(shown)}</span>
        <span class="tag st">${h(STATUS()[sc.status])}</span>${groupTag(sc)}</div>
      ${sc.group ? "" : bothSides(sc)}
      ${split ? `<div class="small">${h(t("This photo: {name}", { name: own || t("Species pending") }))}</div>` : ""}
      ${gopts ? `<div class="btns">${gopts}</div>` : ""}
      ${opts && !sc.group ? `<div class="btns">${opts}</div>` : ""}
      <div class="seg">
        <input class="i" id="vtype" placeholder="${h(t("Type the right name"))}" aria-label="${h(t("Name"))}">
        <button class="b p" type="button" id="vok">${h(t("Save"))}</button>
        ${sc.status === "confirmed" ? `<button class="b small" type="button" data-vpick="" data-group="">${h(t("Undo confirmation"))}</button>` : ""}
      </div>
      <div class="small">${h(t("Not a bird? Choose the group (it stays out of eBird):"))}</div>
      <div class="btns">${chips}</div>
      ${sc.keys.length > 1 ? `<div class="btns"><span class="small">${h(t("Applies to:"))}</span>
        <button class="b small${R.only ? "" : " p"}" type="button" data-only="0">${h(t("the {n} photos of the scene", { n: sc.keys.length }))}</button>
        <button class="b small${R.only ? " p" : ""}" type="button" data-only="1">${h(t("only this photo"))}</button></div>`
      : `<div class="small">${h(t("Applies to this photo."))}</div>`}
      <div class="small">● = ${h(t("on your checklist"))}</div>
    </div>`;
}

function bindSpecies(p) {
  const sc = sceneOf(p.key);
  if (!sc) return;
  const save = async (name, group) => {
    try {
      const body = { scene: sc.scene, species: name };
      if (group) body.group = group;
      if (R.only && sc.keys.length > 1) body.keys = [p.key];
      await api(`/api/confirm/${R.day}`, body);
      const [v, ph] = await Promise.all([api(`/api/scenes/${R.day}`), api(`/api/day/${R.day}`)]);
      R.view = v;
      R.photos = ph.photos;
      R.byKey = Object.fromEntries(R.photos.map((x) => [x.key, x]));
      const label = name || ((R.view.groups || []).find((g) => g.id === group) || {}).label;
      toast(label ? t("Saved: {name}", { name: label }) : t("Confirmation undone"));
      drawViewer();
    } catch (e) { fail(e); }
  };
  document.querySelectorAll("#viewer [data-vpick]").forEach((el) => (el.onclick = () => save(el.dataset.vpick, el.dataset.group)));
  document.querySelectorAll("#viewer [data-only]").forEach((el) => (el.onclick = () => { R.only = el.dataset.only === "1"; drawViewer(); }));
  if ($("#vtype")) spAttach($("#vtype"), spAll, (name, group) => save(name, group), groupLabel);
  const ok = $("#vok");
  if (ok) ok.onclick = () => { const v = $("#vtype").value.trim(); if (v) save(v, groupOf(v, hintOf(sc))); };
  const ty = $("#vtype");
  if (ty) ty.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); ok.click(); } };
}

function step(d) {
  const V = R.viewer;
  const i = V.i + d;
  if (i < 0 || i >= V.keys.length) return;
  V.i = i;
  drawViewer();
}

async function setMark(p, change) {
  try {
    const r = await api(`/api/mark/${R.day}/${encodeURIComponent(p.key)}`, change);
    if (r && "develop" in r) { p.develop = r.develop; p.develop_yours = r.develop_yours; p.record = r.record; }
    if ("stars" in change) { p.stars = change.stars; p.origin = change.stars === null ? "" : "you"; }
    if ("rejected" in change) p.rejected = change.rejected;
    if (R.view && R.view.scenes) R.view.scenes.forEach((s) => { if (p.key in s.stars) s.stars[p.key] = p.stars; });
    drawViewer();
  } catch (e) { fail(e); }
}

document.addEventListener("keydown", (e) => {
  if (!R.viewer || e.target.closest("input, select")) return;
  const p = R.byKey[R.viewer.keys[R.viewer.i]];
  if (e.key === "ArrowRight") step(1);
  else if (e.key === "ArrowLeft") step(-1);
  else if (e.key === "Escape") closeViewer();
  else if (/^[0-5]$/.test(e.key)) setMark(p, { stars: +e.key || null });
  else if (e.key.toLowerCase() === "d") setMark(p, { develop: !p.develop });
});

// Back on the tab after a while: the computer may have changed something.
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && R.day && !R.viewer) loadDay();
});

function themeButton() {
  const light = window.studioTheme.get() === "light";
  $("#theme").textContent = light ? t("Dark mode") : t("Light mode");
  $("#theme").setAttribute("aria-pressed", String(light));
}
$("#theme").onclick = () => { window.studioTheme.toggle(); themeButton(); };

// ---------- start ----------

(async () => {
  try {
    const r = await api("/api/hello");
    R.lang = r.language; R.strings = r.strings || {};
  } catch (e) { /* English */ }
  $("#brand-word").textContent = t("Studio");
  themeButton();
  const m = location.hash.match(/c=(\d{6})/);
  if (m) {
    history.replaceState(null, "", location.pathname);   // the code does not stay in the address
    await login(m[1]);
    return;
  }
  try { await loadDays(); } catch (e) { fail(e); }
})();
