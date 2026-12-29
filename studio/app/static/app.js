// Natviu Studio · browser interface. Plain JavaScript, no build step.
// Texts are written in English inside t(); the Portuguese comes from studio/locales/pt.json.
"use strict";

const S = {
  lang: "en", strings: {}, sheet: null, expeditions: [], form: null, plan: null, logs: [],
  job: null, lib: { days: [], day: null, photos: [], sel: 0, place: "", sort: "time",
                    stars: { 5: true, 4: true, 3: true, 2: true, 1: true, 0: true, none: true },
                    pending: false, rejected: false, todev: false, info: {}, want: "" },
  idf: { day: null, view: null, filter: "check", names: null },
  dev: { day: null, view: null, sel: 0, min: 5, before: false, pv: null, busy: 0, clip: null,
         targets: { wikiaves: true, ebird: true, custom: false }, side: 2048, quality: 90 },
  tab: { on: false, changes: null, open: false, info: null },
  chk: { day: null, view: null, pick: {}, built: null },
  pub: { day: null, view: null, pick: { ebird: {}, wikiaves: {} }, inat: null, ipick: {} },
  book: { view: null, per_page: 2, cover: "", order: "day", text: "", size: "a4" },
  posts: { view: null, cur: null, slide: 0, layer: -1, picking: null, picked: [], stamp: 0, cloud: null, camp: "" },
  fold: { path: null, view: null, sel: -1, info: {}, subject: "birds", country: "", animals: "birds" },
  org: { pane: "plan", source: "" },
  inf: { path: "", view: null, pick: {}, places: null, q: "" },
};

// ---------- helpers ----------

function t(msg, values) {
  let s = S.strings[msg] || msg;
  if (values) s = s.replace(/\{(\w+)\}/g, (m, k) => (k in values ? values[k] : m));
  return s;
}
const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const $ = (sel) => document.querySelector(sel);

async function api(path, body) {
  const opt = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json", "X-Studio": "1" }, body: JSON.stringify(body),
  };
  const r = await fetch(path, opt);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || data.error || r.statusText);
  return data;
}

let toastTimer;
function toast(msg, err) {
  const el = $("#toast");
  el.textContent = msg;
  el.className = "show" + (err ? " err" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (el.className = ""), err ? 7000 : 3500);
}
const fail = (e) => toast(e.message || String(e), true);

function fmtDay(iso, long) {
  if (!iso) return "";
  const [y, m, d] = iso.split("-");
  if (!long) return `${d}/${m}`;
  const months = S.lang === "pt"
    ? ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
    : ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  return S.lang === "pt" ? `${months[+m - 1]} de ${y}` : `${months[+m - 1]} ${y}`;
}
const pretty = (name) => String(name || "").replace(/-/g, " ");
function cleanName(s) {
  return String(s || "").normalize("NFKD").replace(/[̀-ͯ]/g, "").trim()
    .replace(/[^A-Za-z0-9._-]+/g, "-").replace(/^-+|-+$/g, "");
}
function daysBetween(a, b) {
  const out = [];
  if (!a || !b || b < a) return out;
  for (let d = new Date(a + "T12:00:00"); d <= new Date(b + "T12:00:00"); d.setDate(d.getDate() + 1)) {
    out.push(d.toISOString().slice(0, 10));
    if (out.length > 120) break;
  }
  return out;
}

// ---------- frame: tabs, language, progress ----------

const TABS = [
  ["folders", "Folders"], ["organize", "Organise"], ["library", "Library"], ["identify", "Identify"], ["develop", "Develop"],
  ["checklists", "eBird checklists"], ["publish", "Publish"], ["book", "Book"], ["posts", "Posts"], ["ai", "Use with AI"], ["about", "About"],
];
const READY = new Set(TABS.map(([id]) => id));
const screen = () => (location.hash.slice(1) || (S.sheet ? "library" : "folders"));
// What the photos of the open work are of. Species, eBird and WikiAves only make sense for nature.
const SUBJECTS = () => ({ birds: t("Birds and nature"), travel: t("Travel"), event: t("Event or wedding") });
const subject = () => (S.sheet && S.sheet.subject) || "birds";
const isEvent = () => S.form && S.form.subject === "event";
const BIRD_ONLY = new Set(["identify", "checklists", "publish", "book"]);
const shownTabs = () => TABS.filter(([id]) => !(S.sheet && ((subject() !== "birds" && BIRD_ONLY.has(id)) )));
// A screen that needs a work, when none is open or it has no photo yet.
const noWork = () => `<div class="main"><div class="empty">${h(t("No folder is open yet."))} <a href="#folders">${h(t("Choose a folder with photos."))}</a></div></div>`;
const noPhotos = () => `<div class="main"><div class="empty">${h(t("This work has no photos yet."))} <a href="#folders">${h(t("Choose a folder with photos."))}</a> · <a href="#organize">${h(t("Organise the photos"))}</a></div></div>`;
// A day in the lists: the day and its place; in a folder opened as it is, the full date and how many photos.
function dayName(d) {
  if (d.undated) return `${t("No date")} · ${t("{n} photos", { n: d.photos })}`;
  if (S.lib.loose) return `${d.day.slice(8, 10)}/${d.day.slice(5, 7)}/${d.day.slice(0, 4)} · ${t("{n} photos", { n: d.photos })}`;
  return `${fmtDay(d.day)} · ${pretty(d.place || d.folders[0])}`;
}
const dayCrumb = (d) => (S.lib.loose ? dayName(d) : d.folders.join(" · "));
const daysTitle = () => (S.lib.loose ? t("Days of the photos") : t("Expedition days"));

function frame() {
  document.documentElement.lang = S.lang === "pt" ? "pt-BR" : "en";
  $("#brand-word").textContent = t("Studio");
  $("#tabs").setAttribute("aria-label", t("Steps"));
  $("#tabs").innerHTML = shownTabs().map(([id, label]) => READY.has(id)
    ? `<a class="t${screen() === id ? " on" : ""}" href="#${id}">${h(t(label))}</a>`
    : `<span class="t off" title="${h(t("Coming in a later phase"))}">${h(t(label))}</span>`).join("");
  const s = S.sheet;
  $("#trip").textContent = !s ? t("No folder open") : (s.layout === "folder" || !s.country || !s.state)
    ? (s.title || s.expedition) : `${s.country} · ${s.state} · ${fmtDay(String(s.start), true)}`;
  $("#lang").textContent = S.lang === "pt" ? "English" : "Português";
  $("#tablet").textContent = S.tab.on ? t("Tablet: on") : t("Tablet");
  $("#tablet").classList.toggle("p", S.tab.on);
  $("#lang").setAttribute("lang", S.lang === "pt" ? "en" : "pt");
  themeButton();
  const fb = $("#feedback");
  fb.textContent = t("Feedback");
  fb.title = t("Send feedback by e-mail to contato@natviu.org");
  fb.href = "mailto:contato@natviu.org?subject=" + encodeURIComponent(t("Natviu Studio: feedback"));
}

function themeButton() {
  const light = window.studioTheme.get() === "light";
  $("#theme").textContent = light ? t("Dark mode") : t("Light mode");
  $("#theme").setAttribute("aria-pressed", String(light));
}
$("#theme").onclick = () => { window.studioTheme.toggle(); themeButton(); };

$("#lang").onclick = async () => {
  try {
    apply(await api("/api/language", { language: S.lang === "pt" ? "en" : "pt" }));
    render();
  } catch (e) { fail(e); }
};

function apply(st) {
  S.lang = st.language; S.strings = st.strings || {}; S.sheet = st.sheet;
  S.expeditions = st.expeditions.filter((n) => !(st.loose || []).includes(n));   // Organise lists only what it built
  S.job = st.job;
}

let polling = false;
async function watchJob(after) {
  if (polling) return;
  polling = true;
  const el = $("#busy");
  const names = { simulate: t("Reading the files and building the plan…"), run: t("Moving the files…"), undo: t("Putting the files back…"),
                  xmp: t("Writing the .xmp files…"), export: t("Developing and exporting the JPEGs…"),
                  book: t("Making the book…"), inaturalist: t("Sending to iNaturalist…"),
                  scan: t("Reading the dates of the photos…") };
  const stages = { birds: t("Finding the birds…"), photos: t("Measuring the photos…"), species: t("Suggesting the species…"), stars: t("Giving the stars…") };
  try {
    for (;;) {
      const j = await api("/api/job");
      S.job = j;
      if (!j.running) break;
      el.hidden = false;
      const pct = j.total ? Math.round((100 * j.done) / j.total) : 0;
      el.innerHTML = `<span>${h(j.kind === "identify" ? (stages[j.stage] || (subject() === "birds" ? stages.birds : stages.photos)) : (names[j.kind] || ""))}${j.note ? ` · ${h(t("day {n}", { n: j.note }))}` : ""}</span><span class="bar"><i style="width:${pct}%"></i></span><span>${j.total ? `${j.done} / ${j.total}` : ""}</span>`;
      await new Promise((r) => setTimeout(r, 500));
    }
  } finally {
    el.hidden = true;
    polling = false;
  }
  if (S.job.error) toast(t("Something went wrong: {error}", { error: S.job.error }), true);
  else if (after) await after(S.job.result);
}

// ---------- Folders: look around the computer and open any folder as a work (the server side is /api/browse) ----------

const FOLDER_ICON = `<svg viewBox="0 0 48 40" aria-hidden="true"><path d="M2 7a4 4 0 0 1 4-4h11l5 6h20a4 4 0 0 1 4 4v20a4 4 0 0 1-4 4H6a4 4 0 0 1-4-4z"/></svg>`;
const thumbUrl = (path, size) => `/api/browse/thumb?path=${encodeURIComponent(path)}${size ? "&size=" + size : ""}`;
const joinPath = (dir, name) => dir + (/[\\/]$/.test(dir) ? "" : (dir.includes("\\") && !dir.includes("/") ? "\\" : "/")) + name;

async function renderFolders() {
  await openFolder(S.fold.path === null ? undefined : S.fold.path);
}

async function openFolder(path) {
  const F = S.fold;
  const get = (p) => api("/api/browse?path=" + encodeURIComponent(p));
  try {
    let v = await get(path === undefined ? "" : path);
    if (path === undefined && v.last) {
      try { v = await get(v.last); } catch (e) { /* the last folder is gone (a disk not plugged in): start at the computer */ }
    }
    F.view = v; F.path = v.path; F.sel = -1;
    if (v.work && v.work.subject) F.subject = v.work.subject;
    F.animals = (v.work && v.work.animals) || "birds";
    if (v.work && v.work.country) F.country = v.work.country;
  } catch (e) {
    fail(e);
    if (!F.view) { try { F.view = await get(""); F.path = ""; } catch (e2) { return; } }
  }
  if (screen() === "folders") drawFolders();
}

function folderActions(v) {
  const F = S.fold, w = v.work;
  if (!w || !w.usable) return "";
  const n = v.photos.length + v.folders.reduce((a, x) => a + x.photos, 0);
  const birds = F.subject === "birds", organised = w.layout === "expedition";
  const what = organised
    ? (w.day ? t("Day {day} of the organised expedition {name}.", { day: fmtDay(w.day), name: w.name }) : t("Organised expedition {name}.", { name: w.name }))
    : (w.saved ? t("Folder already open in Studio: {name}.", { name: w.name }) : t("{n} photos here and in its subfolders.", { n }));
  const act = (id, title, text, needs) => `<button class="act" type="button" data-act="${id}">
      <b>${h(title)}</b><span>${h(text)}</span><span class="needs">${h(needs)}</span></button>`;
  return `<section class="card actions">
    <div class="acthead">
      <div><div class="r">${h(t("This folder"))}</div><h2>${h(t("What do you want to do with these photos?"))}</h2>
        <div class="muted" style="font-size:15px">${h(what)}</div></div>
      <div class="actwho">
        <label class="f">${h(t("The photos are of"))}<select class="i" id="f-subject">
          ${Object.entries(SUBJECTS()).map(([k, label]) => `<option value="${k}" ${F.subject === k ? "selected" : ""}>${h(label)}</option>`).join("")}</select></label>
        ${birds ? `<label class="f">${h(t("Animals in the photos"))}<select class="i" id="f-animals" aria-describedby="f-animals-hint">
          <option value="birds" ${F.animals !== "any" ? "selected" : ""}>${h(t("Birds"))}</option>
          <option value="any" ${F.animals === "any" ? "selected" : ""}>${h(t("Birds and mammals"))}</option></select></label>` : ""}
        ${birds ? `<label class="f">${h(t("Country of the photos"))}<input class="i" id="f-country" value="${h(F.country)}" placeholder="${h(organised ? t("from the folder name") : t("e.g. Brasil"))}"></label>` : ""}
      </div>
    </div>
    ${birds && F.animals === "any" ? `<div class="muted" style="font-size:15px" id="f-animals-hint">${h(t("The stars will measure the main animal of each photo, bird or mammal. The detector does not find reptiles, amphibians, butterflies or monkeys: give those their stars by hand."))}</div>` : ""}
    <div class="acts">
      ${!organised ? (F.subject === "event" ? act("organize", t("Organise"), t("Folders by day and by part of the event (ceremony, party…), with names. You see the plan first; nothing moves before your OK."), t("Optional. Asks for the name of the event and its days."))
                    : act("organize", t("Organise"), t("Day folders by place, with names. You see the plan first; nothing moves before your OK."), t("Optional. Asks for the trip and the itinerary."))) : ""}
      ${act("library", t("See and choose"), t("Large view, filters, stars and rejects by hand, from the keyboard."), t("Needs nothing before."))}
      ${birds ? act("stars", t("Give stars"), t("Automatic stars from the sharpness, the pose and the size of the bird. You fix the exceptions."), t("Finds the bird in each photo first, by itself."))
              : act("stars", t("Give stars"), t("Automatic stars from 1 to 4: sharp faces and eyes (or the scene, with no people), open eyes, the light, the best of each burst. You give the 5 stars."), t("Needs nothing before. The first time it downloads the models (about 50 MB; needs the internet once)."))}
      ${birds ? act("identify", t("Identify species"), t("Suggests the species of each scene. You confirm."), t("Finds the birds and gives the stars on the way. Needs the country.")) : ""}
      ${act("develop", t("Develop"), t("Light, colour and crop, then JPEGs for the web or for print."), t("Needs RAW files; JPEG-only photos cannot be developed yet. Stars only help to choose. Click a photo first to open it directly."))}
      ${act("posts", t("Make a post"), t("For Instagram and Facebook: one image or a carousel in the right size, with your texts on top and the caption. You post it yourself, or schedule it."), t("Needs nothing before. Click a JPEG, PNG or video first to start the post with it."))}
      ${birds && v.photos.some((x) => /\.jpe?g$/i.test(x.name)) ? act("inat", t("Publish this folder"), t("Photos already chosen and edited, sent to iNaturalist, eBird or WikiAves: one observation per animal, with the date and the place read from each file."), t("Needs nothing before: no stars and no Develop. Only the JPEGs of this folder. eBird and WikiAves ask for the species.")) : ""}
    </div>
    <div class="small">${h(birds ? t("Opening a folder moves and renames nothing. Studio only keeps its notes (stars, species, settings) in a _studio folder inside {folder}.", { folder: w.name })
                                  : t("Opening a folder moves and renames nothing. Studio only keeps its notes (stars, settings) in a _studio folder inside {folder}.", { folder: w.name }))}</div>
  </section>`;
}

function drawFolders() {
  const F = S.fold, v = F.view;
  if (!v) return;
  const go = (path, label, on, extra) => `<button class="dayitem${on ? " on" : ""}" type="button" data-go="${h(path)}" ${extra || ""}>${h(label)}</button>`;
  const side = `<div class="list"><div class="r">${h(t("Where to look"))}</div>
      ${go("", t("Computer"), v.path === "")}
      ${v.places.map((p) => go(p.path, p.name, v.path === p.path)).join("")}
    </div>
    <div class="list"><div class="r">${h(t("Your works"))}</div>
      ${v.works.map((w) => go(w.path, w.title + (w.there ? "" : ` · ${t("not found")}`), v.work && v.work.saved === w.name, `title="${h(w.path)}"${w.there ? "" : " disabled"}`)).join("")
        || `<div class="muted" style="font-size:15px">${h(t("None yet. Open a folder to start."))}</div>`}
    </div>`;
  const tile = (x) => `<button class="tile" type="button" data-go="${h(x.path)}" title="${h(x.path)}" aria-label="${h(x.name)}">${FOLDER_ICON}
      <span class="tn">${h(x.name)}</span><span class="small">${x.photos ? h(t("{n} photos", { n: x.photos })) : "&nbsp;"}</span></button>`;
  let main;
  if (v.path === "") {
    main = `<div><div class="r">${h(t("Computer"))}</div><h2>${h(t("Where are your photos?"))}</h2>
        <p class="lead">${h(t("Go to the folder with the photos, as in Finder or File Explorer. Then choose what to do with them. Organising is optional."))}</p></div>
      <div class="tiles">${v.places.map(tile).join("")}</div>`;
  } else {
    main = folderActions(v)
      + (v.folders.length ? `<div class="tiles">${v.folders.map(tile).join("")}</div>` : "")
      + (v.photos.length ? `<div class="grid fgrid" id="fgrid" aria-label="${h(t("Photos"))}">${v.photos.map((p, i) => `<button class="th${i === F.sel ? " on" : ""}${p.rejected ? " rej" : ""}" type="button" data-fi="${i}" aria-label="${h(p.name)}">
          <img loading="lazy" src="${thumbUrl(joinPath(v.path, p.name))}" alt="">
          <span class="l1"><span class="stars">${starText(p.stars)}</span></span><span class="small">${h(p.name)}</span></button>`).join("")}</div>` : "")
      + (!v.folders.length && !v.photos.length ? `<div class="empty">${h(t("No photo and no folder here."))}</div>` : "")
      + (v.videos ? `<div class="muted" style="font-size:15px">${h(t("Videos here, not shown: {n}.", { n: v.videos }))}</div>` : "");
  }
  $("#screen").innerHTML = `<div class="bar2">
      <div class="crumb crumbs"><button class="cr" type="button" data-go="">${h(t("Computer"))}</button>${(v.crumbs || []).map((c) => ` › <button class="cr" type="button" data-go="${h(c.path)}">${h(c.name)}</button>`).join("")}</div>
      <button class="b small" type="button" id="f-pick">${h(t("Choose a folder…"))}</button>
    </div>
    <div class="layout"><aside class="lib-side fold-side">${side}</aside><main class="main" id="fmain">${main}</main>${v.photos.length ? `<aside class="view" id="fview"></aside>` : ""}</div>`;
  $("#foot").innerHTML = `<span>${h(v.path ? t("{f} folders · {p} photos", { f: v.folders.length, p: v.photos.length }) : "")}</span><span>${h(t("Looking at a folder changes nothing in it. Photos stay on your computer."))}</span>`;
  document.querySelectorAll("[data-go]").forEach((el) => (el.onclick = () => openFolder(el.dataset.go)));
  document.querySelectorAll("[data-fi]").forEach((el) => (el.onclick = () => {
    folderSelect(+el.dataset.fi);
    const big = $("#fview");            // in a narrow window the large view sits below the grid: bring it on screen
    if (big && big.getBoundingClientRect().top > innerHeight - 120) big.scrollIntoView({ block: "start", behavior: "smooth" });
  }));
  document.querySelectorAll("[data-act]").forEach((el) => (el.onclick = () => folderAction(el.dataset.act)));
  $("#f-pick").onclick = async () => {
    try { const r = await api("/api/pick", { kind: "folder" }); if (r.path) openFolder(r.path); } catch (e) { fail(e); }
  };
  if ($("#f-animals")) $("#f-animals").onchange = (e) => { F.animals = e.target.value; drawFolders(); if ($("#f-animals")) $("#f-animals").focus(); };
  if ($("#f-subject")) $("#f-subject").onchange = (e) => { F.subject = e.target.value; drawFolders(); if ($("#f-subject")) $("#f-subject").focus(); };
  if ($("#f-country")) $("#f-country").onchange = (e) => { F.country = e.target.value.trim(); };
  drawFolderView();
}

function folderSelect(i) {
  const F = S.fold, n = F.view.photos.length;
  if (!n) return;
  F.sel = Math.min(Math.max(i, 0), n - 1);
  document.querySelectorAll("#fgrid .th").forEach((el) => el.classList.toggle("on", +el.dataset.fi === F.sel));
  const el = document.querySelector(`#fgrid [data-fi="${F.sel}"]`);
  if (el) el.scrollIntoView({ block: "nearest" });
  drawFolderView();
}

function drawFolderView() {
  const F = S.fold, v = F.view, el = $("#fview");
  if (!el) return;
  const p = v.photos[F.sel];
  if (!p) { el.innerHTML = `<div class="meta"><div class="muted" style="font-size:15px">${h(t("Click a photo to see it larger. The arrow keys go to the next one."))}</div></div>`; return; }
  const path = joinPath(v.path, p.name);
  el.innerHTML = `<div class="pic"><img src="${thumbUrl(path, "l")}" alt="${h(p.name)}"></div>
    <div class="meta">
      ${p.stars ? `<div class="stars" style="font-size:22px">${starText(p.stars)}</div><div class="small">${h(t("Rating from the .xmp"))}</div>` : ""}
      <div class="r" style="margin-top:8px">${h(t("Metadata"))}</div>
      <div class="row"><span class="muted">${h(t("Original"))}</span><span>${h(p.name)}</span></div>
      <div id="fexif"></div>
    </div>`;
  folderInfo(path);
}

async function folderInfo(path) {
  const F = S.fold;
  if (!F.info[path]) {
    try { F.info[path] = await api("/api/browse/info?path=" + encodeURIComponent(path)); } catch (e) { return; }
  }
  const x = F.info[path], el = $("#fexif"), p = F.view.photos[F.sel];
  if (!el || !p || joinPath(F.view.path, p.name) !== path) return;
  const cam = [x.model, x.fnumber && `f/${x.fnumber}`, x.exposure && `${x.exposure} s`, x.iso && `ISO ${x.iso}`, x.focal && `${x.focal} mm`].filter(Boolean).join(" · ");
  const when = x.datetime ? `${x.datetime.slice(8, 10)}/${x.datetime.slice(5, 7)}/${x.datetime.slice(0, 4)} · ${x.datetime.slice(11, 19)}` : "—";
  el.innerHTML = `<div class="row"><span class="muted">${h(t("Date and time"))}</span><span>${h(when)}</span></div>`
    + (cam ? `<div class="row"><span class="muted">${h(t("Camera"))}</span><span>${h(cam)}</span></div>` : "")
    + (x.lens ? `<div class="row"><span class="muted">${h(t("Lens"))}</span><span>${h(x.lens)}</span></div>` : "")
    + `<div class="row"><span class="muted">.xmp</span><span>${h(x.xmp === "user" ? t("yours (never changed)") : x.xmp === "studio" ? t("written by Studio") : t("none"))}</span></div>`
    + `<div class="row"><span class="muted">${h(t("File"))}</span><span class="small">${h(x.path)} · ${x.size_mb} MB</span></div>`;
}

// Opens the folder as a work and goes to the step asked. What the step needs first runs by itself.
async function folderAction(id) {
  const F = S.fold, v = F.view, w = v.work;
  if (id === "inat") {                  // no work is opened: the folder is only read
    S.inf = { path: v.path, view: null, pick: {}, site: "inat", places: null, q: "" };
    location.hash = "#inat";
    return;
  }
  if (id === "organize") {
    S.form = formFromSheet(null);
    S.form.photos = [v.path];
    S.form.subject = F.subject;
    if (F.country) S.form.country = F.country;
    S.org = { pane: "plan", source: "" }; S.plan = null;
    location.hash = "#organize";
    return;
  }
  if (id === "identify" && !F.country && !w.country && w.layout !== "expedition") {
    toast(t("Say in which country the photos were taken: the species list depends on it."), true);
    if ($("#f-country")) $("#f-country").focus();
    return;
  }
  let r;
  try {
    r = await api("/api/work/open", { path: v.path, subject: F.subject, country: F.country });
    apply(r);
    if (subject() !== F.subject) apply(await api("/api/work/update", { subject: F.subject }));
    if (F.subject === "birds" && ((S.sheet.animals || "birds") !== F.animals)) apply(await api("/api/work/update", { animals: F.animals }));
    if (F.subject === "birds" && F.country && F.country !== (S.sheet.country || "")) {
      try { apply(await api("/api/work/update", { country: F.country })); } catch (e) { fail(e); }
    }
    S.form = null; S.plan = null; S.idf.view = null; S.dev.view = null; S.org = { pane: "plan", source: "" };
    S.lib.day = S.idf.day = S.dev.day = r.day || null;
    const chosen = id === "develop" && v.photos[F.sel];        // a photo was selected: Develop opens on it
    if (chosen) {
      const info = F.info[joinPath(v.path, chosen.name)];
      S.dev.want = chosen.name.replace(/\.[^.]+$/, "");
      S.dev.min = 0;                                           // every photo of the day, so that it is listed
      if (!r.day && info && info.datetime) S.dev.day = info.datetime.slice(0, 10);
    }
    frame();
    if (r.scanning) { await watchJob(); apply(await api("/api/state")); frame(); }   // the dates of the work are known now
  } catch (e) { return fail(e); }
  if (id === "posts") {                 // a ready image or video was selected: the post starts with it
    const f = v.photos[F.sel];
    if (f && /\.(jpe?g|png|webp|mp4|mov)$/i.test(f.name)) {
      try {
        const made = await api("/api/posts/files", { files: [joinPath(v.path, f.name)] });
        Object.assign(S.posts, { cur: made.id, slide: 0, layer: -1, picking: null, view: null });
      } catch (e) { fail(e); }
    }
  }
  if (id !== "stars" && id !== "identify") { location.hash = "#" + id; return; }
  const species = id === "identify";
  location.hash = species ? "#identify" : "#library";
  const msg = subject() !== "birds" ? starsQuestion(r.day) : r.day
    ? (species ? t("Find the birds, suggest the species and give stars to the photos of {day}? Nothing is moved or renamed.", { day: fmtDay(r.day) })
               : t("Find the birds and give stars to the photos of {day}? Nothing is moved or renamed.", { day: fmtDay(r.day) }))
    : (species ? t("Find the birds, suggest the species and give stars to every photo of this work? With many photos it takes a while. Nothing is moved or renamed.")
               : t("Find the birds and give stars to every photo of this work? With many photos it takes a while. Nothing is moved or renamed."));
  if (confirm(msg)) runSteps(r.day ? [r.day] : "all", species);
}

// What is asked before the stars of a work that is not of birds (a day, or the whole work).
const starsQuestion = (day) => day
  ? t("Give stars to the photos of {day}? Nothing is moved or renamed.", { day: fmtDay(day) })
  : t("Give stars to every photo of this work? With many photos it takes a while. Nothing is moved or renamed.");

// Stars, with or without the species, for some days or all of them (one task in the background).
async function runSteps(days, species) {
  try {
    await api("/api/steps", { days, species });
    await watchJob(async (r) => {
      toast(species ? t("Species suggested and stars given. Days: {n}.", { n: r.days }) : t("Stars given. Days: {n}.", { n: r.days }));
      S.idf.view = null;
      await render();
    });
  } catch (e) { fail(e); }
}

// The country of the photos, when the work does not say it: the species list depends on it.
const needsCountry = () => S.sheet && subject() === "birds" && !S.sheet.country && !S.sheet.country_code;
const countryCard = () => `<div class="card"><div class="r">${h(t("Country of the photos"))}</div>
    <div class="muted" style="font-size:15px">${h(t("Say in which country the photos were taken: the species list depends on it."))}</div>
    <input class="i" id="w-country" placeholder="${h(t("e.g. Brasil"))}" aria-label="${h(t("Country of the photos"))}">
    <div class="btns"><button class="b p" type="button" id="w-country-save">${h(t("Save"))}</button></div></div>`;
function bindCountry() {
  const b = $("#w-country-save");
  if (b) b.onclick = async () => {
    try { apply(await api("/api/work/update", { country: $("#w-country").value })); render(); } catch (e) { fail(e); }
  };
}

document.addEventListener("keydown", (e) => {
  if (screen() !== "folders" || !S.fold.view || !S.fold.view.photos.length) return;
  if (e.target.closest("input, select, textarea") || e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.key === "ArrowRight" || e.key === "ArrowDown") { folderSelect(S.fold.sel + 1); e.preventDefault(); }
  else if (e.key === "ArrowLeft" || e.key === "ArrowUp") { folderSelect(S.fold.sel - 1); e.preventDefault(); }
});

// ---------- Organize ----------

function formFromSheet(s) {
  const blank = { name: "", subject: "birds", country: S.lang === "pt" ? "Brasil" : "", state: "", state_code: "", start: "", end: "", parent: "",
                  photos: [""], ebird_csv: "", ebird_region: "", clock_offset_seconds: 0, itinerary: [] };
  if (!s) return blank;
  if (s.layout === "folder") {          // a folder opened as it is: organising it starts a new expedition from its photos
    const f = { ...blank, subject: s.subject === "travel" || s.subject === "event" ? s.subject : "birds", country: s.subject === "event" ? "" : (s.country || blank.country),
                start: String(s.start || ""), end: String(s.end || ""), photos: [String(s.destination)] };
    f.itinerary = daysBetween(f.start, f.end).map((d) => ({ date: d, folder: "", segments: [{ from: "00:00", place: "", hotspot: "" }] }));
    return f;
  }
  const dest = String(s.destination || "");
  return {
    name: s.expedition, subject: s.subject === "travel" || s.subject === "event" ? s.subject : "birds",
    country: s.country, state: s.state, state_code: s.state_code || "", start: String(s.start), end: String(s.end),
    parent: dest.slice(0, Math.max(dest.lastIndexOf("/"), dest.lastIndexOf("\\"))),
    photos: (s.sources && s.sources.photos && s.sources.photos.length) ? [...s.sources.photos] : [""],
    ebird_csv: s.ebird_csv || "", ebird_region: s.ebird_region || "", clock_offset_seconds: s.clock_offset_seconds || 0,
    itinerary: (s.itinerary || []).map((d) => ({
      date: String(d.date), folder: d.folder || "",
      segments: (d.segments || []).map((g) => ({ from: String(g.from || "00:00").padStart(5, "0"), place: pretty(g.place), hotspot: g.hotspot || "" })),
    })),
  };
}

function syncDays() {
  // One itinerary line per day between the dates; keeps what was already typed.
  const f = S.form;
  const have = Object.fromEntries(f.itinerary.map((d) => [d.date, d]));
  f.itinerary = daysBetween(f.start, f.end).map((d) => have[d] || { date: d, folder: "", segments: [{ from: "00:00", place: "", hotspot: "" }] });
}

function expeditionName() {
  const f = S.form;
  return f.country && f.state && f.start ? `${cleanName(f.country)}_${cleanName(f.state)}_${f.start.slice(0, 7)}` : "";
}

function namesCard() {
  const f = S.form;
  const d = f.itinerary.find((x) => x.segments.some((g) => g.place)) || null;
  const none = isEvent() ? t("Event") : t("Place");
  const place = d ? cleanName(d.folder || d.segments.find((g) => g.place).place) : none;
  const seg = d ? cleanName(d.segments.find((g) => g.place).place) : none;
  const day = d ? d.date : "AAAA-MM-DD";
  const ddmmyy = d ? day.slice(8, 10) + day.slice(5, 7) + day.slice(2, 4) : "ddmmyy";
  const st = cleanName(f.state) || (isEvent() ? t("Name") : t("State"));
  const sp = f.subject === "birds" ? `${t("Species")}_` : "";
  return `<div class="card names">
    <div class="r">${h(t("How the names come out"))}</div>
    <div class="row"><span class="muted">${h(isEvent() ? t("Folder of the event") : t("Expedition"))}</span><span>${h(expeditionName() || "—")}</span></div>
    <div class="row"><span class="muted">${h(t("Day folder"))}</span><span>${h(`${st}_${place}_${day}`)}</span></div>
    <div class="row"><span class="muted">${h(t("Edited photo"))}</span><span>${h(`${sp}${seg}_DSC01234_${ddmmyy}.jpg`)}</span></div>
    <div class="row" style="border:0"><span class="muted">${h(t("Original RAW"))}</span><span>${h(t("DSC01234.ARW (unchanged)"))}</span></div>
  </div>`;
}

const fileName = (p) => String(p || "").split(/[\\/]/).pop();
const daysWithPlace = () => S.form.itinerary.filter((d) => d.segments.some((g) => g.place.trim())).length;

const itineraryCount = () => t(isEvent() ? "Days with named parts: {n} of {total}." : "Days with a place: {n} of {total}.", { n: daysWithPlace(), total: S.form.itinerary.length });

function itineraryStatus() {
  const f = S.form, total = f.itinerary.length, n = daysWithPlace();
  if (!total) return t("Fill in the first and last day of the trip (step 1) to start.");
  if (isEvent()) return n ? t("Days with named parts: {n} of {total}.", { n, total }) : t("No part named: one folder per day.");
  if (!n) return t("No day has a place yet.");
  return t("Days with a place: {n} of {total}.", { n, total })
    + (S.org.source === "ebird" && f.ebird_csv ? " " + t("From eBird: {file}.", { file: fileName(f.ebird_csv) }) : "");
}

// Card 4: two ways to say where the photographer was. The fields open on the right, where there is room.
function itineraryCard() {
  const f = S.form, birds = f.subject === "birds", n = daysWithPlace();
  return `<div class="card">
    <div class="r">4 · ${h(isEvent() ? t("Parts of the event") : t("Itinerary"))}</div>
    <div class="muted" style="font-size:15px">${h(birds
      ? t("Where were you each day? Studio uses it to name the folders and the photos. Choose one of the two ways.")
      : isEvent() ? t("Optional. Name the parts of each day (Getting ready, Ceremony, Party…) with the time each one started: the photos go to a folder per part. With nothing typed, each day gets one folder.")
      : t("Where were you each day? Studio uses it to name the folders and the photos."))}</div>
    <div class="btns">
      ${birds ? `<button class="b${n ? "" : " p"}" type="button" id="pick-ebird">${h(t("Choose the eBird spreadsheet"))}</button>
      <button class="help${S.org.pane === "help" ? " on" : ""}" type="button" id="help-ebird" aria-expanded="${S.org.pane === "help"}"
        aria-label="${h(t("How to download your eBird spreadsheet"))}" title="${h(t("How to download your eBird spreadsheet"))}">?</button>` : ""}
      <button class="b" type="button" id="type-itin">${h(isEvent() ? (n ? t("See or change the parts") : t("Name the parts")) : n ? t("See or change the itinerary") : t("Type the itinerary"))}</button>
    </div>
    <div class="muted" style="font-size:15px" id="itin-status">${h(itineraryStatus())}</div>
  </div>`;
}

function ebirdHelp() {
  const step = (n, text) => `<li><span class="num">${n}</span><span>${text}</span></li>`;
  return `<div style="display:flex;flex-wrap:wrap;align-items:end;justify-content:space-between;gap:12px">
      <div><div class="r">${h(t("eBird spreadsheet"))}</div><h2>${h(t("How to download your eBird spreadsheet"))}</h2></div>
      <div class="btns"><button class="b" type="button" id="help-close">${h(t("Close"))}</button></div>
    </div>
    <p class="lead" style="margin:0">${h(t("eBird keeps every checklist you sent and lets you download them all in one spreadsheet, called MyEBirdData.csv. Studio reads from it the places and the times of the days of your trip."))}</p>
    <ol class="steps">
      ${step(1, h(t("Open ebird.org in your browser and sign in to your account.")))}
      ${step(2, h(t("Go to “My eBird” and choose “Download my data”. The button below opens that page.")))}
      ${step(3, h(t("Press “Submit”. eBird prepares the file and sends an e-mail with a link. It usually takes a few minutes.")))}
      ${step(4, h(t("Open the link in the e-mail and save the file. It comes as a .zip: open it and MyEBirdData.csv is inside.")))}
      ${step(5, h(t("Come back here, fill in the first and last day of the trip and press “Choose the eBird spreadsheet”.")))}
    </ol>
    <div class="btns">
      <a class="b" href="https://ebird.org/downloadMyData" target="_blank" rel="noopener">${h(t("Open the eBird download page"))}</a>
      <button class="b p" type="button" id="help-pick">${h(t("Choose the eBird spreadsheet"))}</button>
    </div>
    <div class="promises">
      <div class="card"><div class="r">${h(t("Only the days of the trip"))}</div><div>${h(t("The spreadsheet has all your checklists. Studio uses only those between the first and the last day you gave."))}</div></div>
      <div class="card"><div class="r">${h(t("Stays on your computer"))}</div><div>${h(t("The file is read here. Studio does not sign in to eBird and sends nothing to it."))}</div></div>
      <div class="card"><div class="r">${h(t("No checklist that day?"))}</div><div>${h(t("The day comes empty and you type its place. A checklist sent after the download is not in the file: download it again."))}</div></div>
    </div>`;
}

function itineraryPane() {
  const f = S.form, n = daysWithPlace();
  const head = `<div style="display:flex;flex-wrap:wrap;align-items:end;justify-content:space-between;gap:12px">
      <div><div class="r">${h(isEvent() ? t("Parts of the event") : t("Itinerary"))}</div><h2>${h(isEvent() ? t("What happened each day") : t("Where you were each day"))}</h2></div>
      <div class="btns"><button class="b p" type="button" id="itin-done">${h(t("Done: back to the folder plan"))}</button></div>
    </div>`;
  if (!f.itinerary.length) return head + `<div class="empty">${h(t("Fill in the first and last day of the trip (step 1) to start."))}</div>`;
  const lead = S.org.source === "ebird"
    ? t("Filled from your eBird checklists. Check the places: short names make better folders. A day with no checklist is empty; type its place, or leave it empty and its photos stay where they are.")
    : isEvent() ? t("Name the first part of each day and add the others with the time each one started. A day left empty gets one folder, named “Event”.")
    : t("Type the place of each day. If you changed place during the day, add a place with the time you got there. A day left empty is not organised: its photos stay where they are.");
  const week = (iso) => new Date(iso + "T12:00:00").toLocaleDateString(S.lang === "pt" ? "pt-BR" : "en", { weekday: "short" });
  const rows = f.itinerary.map((d, i) => {
    const has = d.segments.some((g) => g.place.trim());
    return `<tr${has || isEvent() ? "" : ` class="todo"`}>
      <td class="when"><b>${h(fmtDay(d.date))}</b> <span class="small">${h(week(d.date))}</span></td>
      <td>${d.segments.map((g, j) => `<div class="seg">
        ${j === 0 ? `<span class="muted from">${h(t("from the start"))}</span>`
                  : `<input class="i" type="time" aria-label="${h(t("From"))}" value="${h(g.from)}" data-d="${i}" data-s="${j}" data-k="from">`}
        <input class="i place" aria-label="${h(t("Place"))} ${h(d.date)}" placeholder="${h(isEvent() ? t("Part (e.g. Ceremony)") : t("Place (e.g. Lagoa Azul)"))}" value="${h(g.place)}" data-d="${i}" data-s="${j}" data-k="place">
        ${g.hotspot ? `<span class="tag" title="${h(t("From an eBird checklist"))}">eBird</span>` : ""}
        ${j > 0 ? `<button class="x" type="button" aria-label="${h(t("Remove"))}" data-rmseg="${i}:${j}">×</button>` : ""}
      </div>`).join("")}</td>
      <td class="n"><button class="b small" type="button" data-addseg="${i}">${h(isEvent() ? t("+ Part after a time") : t("+ Place after a time"))}</button></td>
    </tr>`;
  }).join("");
  return head + `<p class="lead" style="margin:0">${h(lead)}</p>
    <div class="tablebox"><table class="itin2">
      <thead><tr><th>${h(t("Day"))}</th><th>${h(isEvent() ? t("Parts of the day") : t("Places of the day"))}</th><th></th></tr></thead>
      <tbody>${rows}</tbody></table></div>
    <div class="muted" style="font-size:15px" id="itin-count">${h(itineraryCount())}</div>`;
}

function pathCard(n, title, key, value, kind, hint) {
  return `<div class="card">
    <div class="r">${h(n)} · ${h(title)}</div>
    <input class="i" data-path="${key}" value="${h(value)}" placeholder="${h(t("Choose or paste the path"))}" aria-label="${h(title)}">
    ${hint ? `<div class="muted" style="font-size:15px">${h(hint)}</div>` : ""}
    <div class="btns"><button class="b" type="button" data-pick="${key}" data-kind="${kind}">${h(kind === "folder" ? t("Choose folder") : t("Choose file"))}</button></div>
  </div>`;
}

async function renderOrganize() {
  if (!S.form) S.form = formFromSheet(S.sheet);
  const f = S.form;
  const others = S.expeditions.length
    ? `<label class="f">${h(t("Saved expeditions"))}<select class="i" id="open-exp">
         <option value="">${h(t("New expedition"))}</option>
         ${S.expeditions.map((n) => `<option ${f.name === n ? "selected" : ""}>${h(n)}</option>`).join("")}
       </select></label>` : "";
  $("#screen").innerHTML = `<div class="layout">
  <aside class="side">
    <div><h1>${h(f.subject === "travel" ? t("Organise the trip") : f.subject === "event" ? t("Organise the event") : t("Organise the expedition"))}</h1>
      <p class="lead">${h(f.subject === "event" ? t("Say where the photos are and which event it was. Studio builds the folders and the names. Nothing changes before your OK.") : t("Say where the photos are and where you went. Studio builds the folders and the names. Nothing changes before your OK."))}</p>
      <p class="lead" style="font-size:15px">${h(t("Are your photos already in the folders you want? Organising is optional:"))} <a href="#folders">${h(t("open the folder as it is."))}</a></p></div>
    ${others}
    <div class="card">
      <div class="r">1 · ${h(f.subject === "event" ? t("The event") : t("The trip"))}</div>
      <label class="f">${h(t("The photos are of"))}<select class="i" data-f="subject">
        ${Object.keys(SUBJECTS()).map((k) => `<option value="${k}" ${f.subject === k ? "selected" : ""}>${h(SUBJECTS()[k])}</option>`).join("")}</select></label>
      <div class="grid2">
        <label class="f">${h(f.subject === "event" ? t("Kind of event or client") : t("Country"))}<input class="i" data-f="country" value="${h(f.country)}" placeholder="${h(f.subject === "event" ? t("e.g. Wedding") : "")}"></label>
        <label class="f">${h(f.subject === "birds" ? t("State") : f.subject === "event" ? t("Name of the event") : t("State or region"))}<input class="i" data-f="state" value="${h(f.state)}" placeholder="${h(f.subject === "event" ? t("e.g. Ana and João") : "")}"></label>
        <label class="f">${h(t("First day"))}<input class="i" type="date" data-f="start" value="${h(f.start)}"></label>
        <label class="f">${h(t("Last day"))}<input class="i" type="date" data-f="end" value="${h(f.end)}"></label>
      </div>
    </div>
    ${pathCard(2, t("Photo folder"), "photos", f.photos[0], "folder", t("The memory card or the folder you copied it to. Dates are read from each file."))}
    ${pathCard(3, f.subject === "travel" ? t("Where to keep the trip") : f.subject === "event" ? t("Where to keep the event") : t("Where to keep the expedition"), "parent", f.parent, "folder", f.parent && expeditionName() ? t("Studio will create {folder} here.", { folder: expeditionName() }) : f.subject === "event" ? t("Your events folder. Studio creates the folder of the event inside it.") : t("Your expeditions folder. Studio creates the expedition folder inside it."))}
    ${itineraryCard()}
    ${namesCard()}
    <div class="btns"><button class="b p" type="button" id="simulate">${h(t("Save and simulate the plan"))}</button></div>
  </aside>
  <main class="main" id="plan-area"></main>
</div>`;
  bindOrganize();
  await drawOrgPane();
}

// The right side of Organise: the folder plan, the itinerary of the trip or the eBird help.
async function drawOrgPane() {
  const area = $("#plan-area");
  if (!area) return;
  if (S.org.pane === "help") {
    area.innerHTML = ebirdHelp();
    $("#help-close").onclick = () => { S.org.pane = "plan"; renderOrganize(); };
    $("#help-pick").onclick = () => importEbird();
    return;
  }
  if (S.org.pane !== "itinerary") return renderPlan();
  const f = S.form;
  area.innerHTML = itineraryPane();
  $("#itin-done").onclick = () => { S.org.pane = "plan"; renderOrganize(); };
  const counts = () => {
    if ($("#itin-status")) $("#itin-status").textContent = itineraryStatus();
    if ($("#itin-count")) $("#itin-count").textContent = itineraryCount();
    $("#screen .names").outerHTML = namesCard();
  };
  area.querySelectorAll("[data-k]").forEach((el) => {
    el.onchange = () => {
      const g = f.itinerary[+el.dataset.d].segments[+el.dataset.s];
      g[el.dataset.k] = el.value;
      if (el.dataset.k !== "place") return;
      f.itinerary[+el.dataset.d].folder = "";
      g.hotspot = "";                                  // typed by hand: no longer the eBird place
      el.closest("tr").classList.toggle("todo", !f.itinerary[+el.dataset.d].segments.some((x) => x.place.trim()));
      counts();
    };
  });
  area.querySelectorAll("[data-addseg]").forEach((el) => {
    el.onclick = () => { f.itinerary[+el.dataset.addseg].segments.push({ from: "12:00", place: "", hotspot: "" }); drawOrgPane(); };
  });
  area.querySelectorAll("[data-rmseg]").forEach((el) => {
    el.onclick = () => { const [i, j] = el.dataset.rmseg.split(":"); f.itinerary[+i].segments.splice(+j, 1); drawOrgPane(); counts(); };
  });
}

// Chooses MyEBirdData.csv and fills the itinerary from it at once: no typing form opens.
async function importEbird() {
  const f = S.form;
  if (!f.start || !f.end) return toast(t("Fill in the first and last day of the trip first (step 1): Studio reads only the checklists of those days."), true);
  const before = f.ebird_csv;
  try {
    const picked = await api("/api/pick", { kind: "file" });
    if (!picked.path) return;
    f.ebird_csv = picked.path;
    const r = await api("/api/itinerary/ebird", { csv: f.ebird_csv, start: f.start, end: f.end });
    const got = Object.fromEntries(r.itinerary.map((d) => [String(d.date), d]));
    syncDays();
    f.itinerary = f.itinerary.map((d) => got[d.date] ? {
      date: d.date, folder: got[d.date].folder,
      segments: got[d.date].segments.map((g) => ({ from: g.from, place: pretty(g.place), hotspot: g.hotspot })),
    } : d);
    f.ebird_region = r.ebird_region || f.ebird_region;
    S.org.source = "ebird"; S.org.pane = "itinerary";
    toast(t("Days filled from your eBird checklists: {n} of {total}.", { n: r.itinerary.length, total: f.itinerary.length }));
    renderOrganize();
  } catch (e) { f.ebird_csv = before; fail(e); }
}

function bindOrganize() {
  const f = S.form;
  const sel = $("#open-exp");
  if (sel) sel.onchange = async () => {
    try {
      S.org = { pane: "plan", source: "" };
      if (!sel.value) { S.sheet = null; S.form = formFromSheet(null); S.plan = null; render(); return; }
      apply(await api("/api/expedition/open", { name: sel.value }));
      S.form = formFromSheet(S.sheet); S.plan = null; render();
    } catch (e) { fail(e); }
  };
  document.querySelectorAll("[data-f]").forEach((el) => {
    el.onchange = () => {
      f[el.dataset.f] = el.value;
      if (el.dataset.f === "start" && (!f.end || f.end < f.start)) f.end = f.start;
      if (el.dataset.f === "start" || el.dataset.f === "end") syncDays();
      if (el.dataset.f === "subject" && S.org.pane === "help") S.org.pane = "plan";
      renderOrganize();
    };
  });
  document.querySelectorAll("[data-path]").forEach((el) => {
    el.onchange = () => {
      const k = el.dataset.path;
      if (k === "photos") f.photos = [el.value.trim()]; else f[k] = el.value.trim();
      renderOrganize();
    };
  });
  document.querySelectorAll("[data-pick]").forEach((el) => {
    el.onclick = async () => {
      try {
        const r = await api("/api/pick", { kind: el.dataset.kind });
        if (!r.path) return;
        const k = el.dataset.pick;
        if (k === "photos") f.photos = [r.path]; else f[k] = r.path;
        renderOrganize();
      } catch (e) { fail(e); }
    };
  });
  if ($("#pick-ebird")) $("#pick-ebird").onclick = () => importEbird();
  if ($("#help-ebird")) $("#help-ebird").onclick = () => { S.org.pane = S.org.pane === "help" ? "plan" : "help"; renderOrganize(); };
  $("#type-itin").onclick = () => {
    if (!f.start || !f.end) return toast(t("Fill in the first and last day of the trip (step 1) to start."), true);
    syncDays();
    S.org.pane = "itinerary";
    renderOrganize();
  };
  $("#simulate").onclick = async () => {
    try {
      apply(await api("/api/expedition", { ...f, itinerary: f.itinerary }));
      S.form = formFromSheet(S.sheet);
      S.org.pane = "plan";
      frame();
      await api("/api/simulate", {});
      await watchJob(async () => { toast(t("Plan ready. Nothing was moved.")); await renderOrganize(); });
    } catch (e) { fail(e); }
  };
}

async function renderPlan() {
  const area = $("#plan-area");
  if (!area) return;
  try {
    S.plan = S.sheet ? await api("/api/plan") : { exists: false };
    S.logs = await api("/api/logs");
  } catch (e) { S.plan = { exists: false }; }
  const p = S.plan;
  const promises = `<div class="promises">
    <div class="card"><div class="r">${h(t("What is checked"))}</div><div>${h(t("The date comes from inside the file, never from the folder name. Each .xmp file goes with its RAW."))}</div></div>
    <div class="card"><div class="r">${h(t("It can be undone"))}</div><div>${h(t("Every move is logged. One button puts everything back where it was."))}</div></div>
    <div class="card"><div class="r">${h(t("Stays on your computer"))}</div><div>${h(t("The browser reads and writes straight to your folder. The RAW files are not sent to the internet."))}</div></div>
  </div>`;
  const head = `<div style="display:flex;flex-wrap:wrap;align-items:end;justify-content:space-between;gap:12px">
    <div><div class="r">${h(t("Folder plan · simulation"))}</div><h2>${h(t("Where each file comes from and where it goes"))}</h2></div>
    ${p.exists ? `<div class="btns"><a class="b" href="/api/plan.csv" download>${h(t("Download the plan as a spreadsheet"))}</a>
      <button class="b p" type="button" id="run" ${p.waiting ? "" : "disabled"}>${h(t("Approve and organise"))}</button></div>` : ""}
  </div>`;
  let body;
  if (!p.exists) {
    body = `<div class="empty">${h(t("Fill in the trip, the photo folder and the itinerary, then press “Save and simulate the plan”. Nothing is moved in the simulation."))}</div>`;
  } else {
    const rows = p.folders.map((g) => `<tr>
        <td>${h(fmtDay(g.day))}</td><td class="muted">${h(g.sources.join(" · "))}</td><td>${h(g.folder)}</td>
        <td class="muted">${h(g.places.map(pretty).join(" · "))}</td><td class="n">${g.photos}</td><td class="n">${g.videos}</td><td class="n">${g.sidecars}</td></tr>`).join("");
    const review = p.review.map((r) => `<tr>
        <td class="warn">—</td><td class="muted">${h(t("several"))}</td><td class="warn">${h(t("Stays where it is, for you to check"))}</td>
        <td class="muted">${h(r.text)}</td><td class="n" colspan="3">${r.n}</td></tr>`).join("");
    const files = p.files.slice(0, 2000).map((r) => `<tr><td>${h(r.source)}</td><td>${r.action === "move" ? h(r.destination) : `<span class="warn">${h(t("stays"))}</span>`}</td><td class="muted">${h(r.reason)}</td></tr>`).join("");
    body = `<div class="tablebox"><table style="min-width:760px">
      <thead><tr><th>${h(t("Date"))}</th><th>${h(t("Source (camera)"))}</th><th>${h(t("Destination"))}</th><th>${h(t("Places of the day"))}</th><th class="n">${h(t("Photos"))}</th><th class="n">${h(t("Videos"))}</th><th class="n">.xmp</th></tr></thead>
      <tbody>${rows}${review}</tbody></table></div>
      <div class="muted" style="font-size:15px">${h(t("To move: {n} files into {dest}. Left where they are, for you to check: {r}.", { n: p.moves, dest: p.destination, r: p.to_review }))}
        ${p.moves && !p.waiting ? `<b>${h(t("This plan has already been carried out."))}</b>` : ""}
        ${p.xmp_apart ? `<span class="warn">${h(t(".xmp that would end up apart from their RAW: {n}", { n: p.xmp_apart }))}</span>` : ""}</div>
      <details><summary>${h(t("See file by file ({n})", { n: p.files.length }))}</summary>
        <div class="tablebox"><table class="files"><thead><tr><th>${h(t("Source"))}</th><th>${h(t("Destination"))}</th><th>${h(t("Note"))}</th></tr></thead><tbody>${files}</tbody></table></div>
        ${p.files.length > 2000 ? `<div class="muted">${h(t("Showing the first 2000. The spreadsheet has them all."))}</div>` : ""}
      </details>`;
  }
  const logs = S.logs.length ? `<div class="card"><div class="r">${h(t("Moves done"))}</div>
    ${S.logs.map((l) => `<div class="row"><span>${h(l.when)} · ${h(t("{n} files", { n: l.files }))}${l.still_moved ? "" : ` · <span class="muted">${h(t("already undone"))}</span>`}</span>
      <span>${l.still_moved ? `<button class="b small" type="button" data-undo="${h(l.name)}">${h(t("Undo"))}</button>` : ""}</span></div>`).join("")}
  </div>` : "";
  area.innerHTML = head + body + promises + logs;
  const run = $("#run");
  if (run) run.onclick = async () => {
    if (!confirm(t("Move {n} files into {dest}? Every move is logged and can be undone.", { n: p.moves, dest: p.destination }))) return;
    try {
      await api("/api/run", {});
      await watchJob(async (r) => {
        toast(t("{n} files moved.", { n: r.moved }) + (r.n_skipped ? " " + t("{n} skipped (already there or missing).", { n: r.n_skipped }) : "")
          + (r.carried ? " " + t("Your stars, species and settings went along.") : ""), !!r.n_skipped);
        await renderPlan();
      });
    } catch (e) { fail(e); }
  };
  document.querySelectorAll("[data-undo]").forEach((el) => {
    el.onclick = async () => {
      if (!confirm(t("Put these files back where they were?"))) return;
      try {
        await api("/api/undo", { log: el.dataset.undo });
        await watchJob(async (r) => {
          toast(t("{n} files put back where they came from.", { n: r.put_back }) + (r.n_skipped ? " " + t("{n} skipped.", { n: r.n_skipped }) : ""), !!r.n_skipped);
          await renderPlan();
        });
      } catch (e) { fail(e); }
    };
  });
}

// ---------- Library ----------

const starText = (n) => (n ? "★".repeat(n) : "");
// The "develop" mark (✓) and the "only record" tag on a thumbnail.
const devBadge = (p) => (p.develop ? `<span class="devmark" title="${h(t("Marked to develop"))}">✓</span>` : "")
  + (p.record ? `<span class="recmark" title="${h(t("Only record of the scene"))}">${h(t("Only record"))}</span>` : "");
const devNote = (p) => (p.develop_yours ? (p.develop ? t("you marked it to develop") : t("you left it out of Develop"))
  : (p.develop ? t("goes to Develop (automatic)") : t("not for Develop (automatic)")));
const starKey = (p) => (p.stars === null || p.stars === undefined ? "none" : String(p.stars));

function visible() {
  const L = S.lib;
  let ps = L.photos.filter((p) => L.stars[starKey(p)] && (!L.place || p.place === L.place)
    && (!L.pending || !p.species) && (L.rejected || !p.rejected) && (!L.todev || p.develop));
  if (L.sort === "species") ps = [...ps].sort((a, b) => (a.species || "~").localeCompare(b.species || "~") || a.datetime.localeCompare(b.datetime));
  if (L.sort === "stars") ps = [...ps].sort((a, b) => (b.stars ?? -1) - (a.stars ?? -1) || a.datetime.localeCompare(b.datetime));
  return ps;
}

async function renderLibrary() {
  if (!S.sheet) {
    $("#screen").innerHTML = noWork();
    return;
  }
  const L = S.lib;
  try {
    const r = await api("/api/library");
    L.days = r.days; L.destination = r.destination; L.loose = r.loose;
  } catch (e) { fail(e); return; }
  if (!L.days.length) {
    $("#screen").innerHTML = noPhotos();
    return;
  }
  if (!L.day || !L.days.some((d) => d.day === L.day)) L.day = L.days[0].day;
  await loadDay();
}

async function loadDay() {
  const L = S.lib;
  try {
    L.photos = (await api(`/api/library/${L.day}`)).photos;
  } catch (e) { fail(e); L.photos = []; }
  L.sel = 0; L.place = "";
  if (L.want) {
    const i = visible().findIndex((p) => p.key === L.want);
    if (i >= 0) L.sel = i;
    L.want = "";
  }
  drawLibrary();
  speciesNames();
}

function drawLibrary() {
  const L = S.lib;
  const day = L.days.find((d) => d.day === L.day);
  const ps = visible();
  if (L.sel >= ps.length) L.sel = Math.max(0, ps.length - 1);
  const places = {};
  L.photos.forEach((p) => { if (p.place) places[p.place] = (places[p.place] || 0) + 1; });
  const count = (k) => L.photos.filter((p) => starKey(p) === k).length;
  const pending = L.photos.filter((p) => !p.species).length;
  const rejected = L.photos.filter((p) => p.rejected).length;
  const box = (k, label) => `<label class="row"><span><input type="checkbox" data-star="${k}" ${L.stars[k] ? "checked" : ""}> ${label}</span><span class="muted">${count(k)}</span></label>`;
  const birds = subject() === "birds";          // travel and event photos carry no species
  if (!birds) { L.pending = false; if (L.sort === "species") L.sort = "time"; }
  $("#screen").innerHTML = `
  <div class="bar2">
    <div class="crumb">${h(L.destination)} › <b>${h(dayCrumb(day))}</b></div>
    <label class="muted" style="font-size:15px">${h(t("Sort by"))}
      <select class="i" id="sort" style="width:auto;margin-left:8px">
        <option value="time" ${L.sort === "time" ? "selected" : ""}>${h(t("Time of the photo"))}</option>
        ${birds ? `<option value="species" ${L.sort === "species" ? "selected" : ""}>${h(t("Species"))}</option>` : ""}
        <option value="stars" ${L.sort === "stars" ? "selected" : ""}>${h(t("Stars"))}</option>
      </select></label>
  </div>
  <div class="layout">
    <aside class="lib-side">
      <div class="list"><div class="r">${h(daysTitle())}</div>
        ${L.days.map((d) => `<button class="dayitem${d.day === L.day ? " on" : ""}" type="button" data-day="${d.day}">${h(dayName(d))}</button>`).join("")}
      </div>
      ${Object.keys(places).length ? `<div class="list"><div class="r">${h(t("Places of the day"))}</div>
        ${Object.entries(places).map(([pl, n]) => `<button class="row placeitem${L.place === pl ? " on" : ""}" type="button" data-place="${h(pl)}"><span>${h(pretty(pl))}</span><span class="muted">${n}</span></button>`).join("")}
      </div>` : ""}
      <div class="list"><div class="r">${h(t("Filter"))}</div>
        ${[5, 4, 3, 2, 1].map((n) => box(String(n), `<span class="stars">${starText(n)}</span>`)).join("")}
        ${box("0", h(t("Zero stars")))}
        ${box("none", h(t("Not rated")))}
        ${birds ? `<label class="row"><span><input type="checkbox" id="f-pending" ${L.pending ? "checked" : ""}> ${h(t("Species pending only"))}</span><span class="warn">${pending}</span></label>` : ""}
        <label class="row"><span><input type="checkbox" id="f-rejected" ${L.rejected ? "checked" : ""}> ${h(t("Show rejected"))}</span><span class="muted">${rejected}</span></label>
        <label class="row"><span><input type="checkbox" id="f-todev" ${L.todev ? "checked" : ""}> ✓ ${h(t("To develop only"))}</span><span class="muted">${L.photos.filter((p) => p.develop).length}</span></label>
      </div>
      <div class="list"><div class="r">${h(t("Automatic stars"))}</div>
        <div class="btns"><button class="b small" type="button" id="rate-day">${h(t("This day"))}</button>
          ${L.days.length > 1 ? `<button class="b small" type="button" id="rate-all">${h(t("All days ({n})", { n: L.days.length }))}</button>` : ""}</div>
        <div class="muted" style="font-size:14px">${h(birds
          ? t("Finds the bird in each photo and rates sharpness, pose and size. The species is not needed. Your own stars are kept.")
          : t("From 1 to 4: sharp faces, open eyes, the light, the best of each burst. Eyes that look closed hold a photo at 3. You give the 5 stars; change any photo with the keys 1 to 5. Your own stars are kept."))}</div>
      </div>
    </aside>
    <main class="grid" id="grid" aria-label="${h(t("Photos"))}">
      ${ps.map((p, i) => `<button class="th${i === L.sel ? " on" : ""}${p.rejected ? " rej" : ""}" type="button" data-i="${i}" aria-label="${h(p.name)}"${p.origin === "automatic" && WHY()[p.why] ? ` title="${h(t("Automatic rating") + ": " + WHY()[p.why])}"` : ""}>
        <img loading="lazy" src="/api/thumb/${L.day}/${encodeURIComponent(p.key)}" alt="">
        <span class="l1"><span class="stars">${starText(p.stars)}</span>${devBadge(p)}<span class="small">${h(p.time.slice(0, 5))}</span></span>
        ${birds ? `<span class="sp${p.species ? "" : " pend"}">${h(p.species || (p.suggested ? t("{name}?", { name: p.suggested }) : t("Species pending")))}</span>` : ""}
        <span class="small">${h(p.name)}</span>
      </button>`).join("") || `<div class="empty">${h(t("No photo matches the filters."))}</div>`}
    </main>
    <aside class="view" id="view"></aside>
  </div>`;
  $("#foot").innerHTML = `<span>${h(t("{n} photos in the day", { n: L.photos.length }))}</span><span>${h(t("{n} shown", { n: ps.length }))}</span><span>${h(t("Photos stay on your computer. Nothing is deleted: rejects only get a mark."))}</span>`;
  bindLibrary();
  drawView();
}

function drawView() {
  const L = S.lib;
  const p = visible()[L.sel];
  const v = $("#view");
  if (!p) { v.innerHTML = ""; return; }
  v.innerHTML = `<div class="pic"><img src="/api/thumb/${L.day}/${encodeURIComponent(p.key)}?size=l" alt="${h(p.species || p.name)}"></div>
  <div class="meta">
    <div class="starbtns" role="group" aria-label="${h(t("Stars"))}">
      ${[1, 2, 3, 4, 5].map((n) => `<button type="button" data-set="${n}" class="${(p.stars || 0) >= n ? "on" : ""}" aria-label="${h(t("{n} stars", { n }))}">★</button>`).join("")}
    </div>
    <div class="small">${p.origin === "you" ? h(t("Your rating")) : p.origin === "automatic" ? h(t("Automatic rating")) + (WHY()[p.why] ? ": " + h(WHY()[p.why]) : "") : p.origin === "xmp" ? h(t("Rating from the .xmp")) : h(t("Not rated"))}</div>
    <div class="btns" style="margin:8px 0 0;align-items:center">
      <button class="b small${p.develop ? " p" : ""}" type="button" id="develop" aria-pressed="${p.develop}" ${p.rejected ? "disabled" : ""}>${h(p.develop ? "✓ " + t("Develop") : t("Develop"))}</button>
      ${p.record ? `<span class="tag" title="${h(t("Only record of the scene"))}">${h(t("Only record"))}</span>` : ""}
    </div>
    <div class="small muted">${h(devNote(p))}${p.develop_yours ? ` · <a href="#" id="develop-auto">${h(t("back to automatic"))}</a>` : ""}</div>
    ${subject() === "birds" ? `<label class="f" style="margin-top:8px">${h(t("Species (name used in the file)"))}
      <input class="i" id="species" value="${h(p.species)}" placeholder="${h(p.suggested ? t("Suggested: {name}", { name: p.suggested }) : t("Species pending"))}"></label>` : ""}
    <div class="btns" style="margin:8px 0">
      <button class="b small" type="button" id="reject">${h(p.rejected ? t("Keep") : t("Reject"))}</button>
      ${subject() === "birds" ? `<button class="b small" type="button" id="landscape">${h(p.landscape ? t("It is a bird photo") : t("It is a landscape"))}</button>` : ""}
    </div>
    <div class="r" style="margin-top:8px">${h(t("Metadata"))}</div>
    <div class="row"><span class="muted">${h(t("Place"))}</span><span>${h(pretty(p.place) || "—")}</span></div>
    <div class="row"><span class="muted">${h(t("Date and time"))}</span><span>${L.day.startsWith("1900") ? "" : `${h(fmtDay(L.day))}/${h(L.day.slice(0, 4))} · `}${h(p.time || "—")}</span></div>
    <div class="row"><span class="muted">${h(t("Original"))}</span><span>${h(p.name)}</span></div>
    <div id="exif"></div>
    <div class="keys">${t("Keys: {stars} stars · {zero} clear · {x} reject · {d} develop · {arrows} next photo", {
      stars: "<kbd>1</kbd>–<kbd>5</kbd>", zero: "<kbd>0</kbd>", x: "<kbd>X</kbd>", d: "<kbd>D</kbd>", arrows: "<kbd>←</kbd> <kbd>→</kbd>" })}</div>
  </div>`;
  v.querySelectorAll("[data-set]").forEach((el) => (el.onclick = () => setMark(p, { stars: +el.dataset.set === p.stars ? null : +el.dataset.set })));
  $("#reject").onclick = () => setMark(p, { rejected: !p.rejected });
  if ($("#landscape")) $("#landscape").onclick = () => setMark(p, { landscape: !p.landscape });
  $("#develop").onclick = () => setMark(p, { develop: !p.develop });
  if ($("#develop-auto")) $("#develop-auto").onclick = (e) => { e.preventDefault(); setMark(p, { develop: null }); };
  if ($("#species")) {
    spAttach($("#species"), spAll, (name) => setMark(p, { species: name }), groupLabel);
    $("#species").onchange = (e) => { if (e.target.value.trim() !== (p.species || "")) setMark(p, { species: e.target.value.trim() }); };
  }
  loadInfo(p);
}

async function loadInfo(p) {
  const L = S.lib;
  const k = L.day + "/" + p.key;
  if (!L.info[k]) {
    try { L.info[k] = await api(`/api/library/${L.day}/${encodeURIComponent(p.key)}/info`); } catch (e) { return; }
  }
  const x = L.info[k];
  const el = $("#exif");
  if (!el || visible()[L.sel] !== p) return;
  const cam = [x.model, x.fnumber && `f/${x.fnumber}`, x.exposure && `${x.exposure} s`, x.iso && `ISO ${x.iso}`, x.focal && `${x.focal} mm`].filter(Boolean).join(" · ");
  el.innerHTML = (cam ? `<div class="row"><span class="muted">${h(t("Camera"))}</span><span>${h(cam)}</span></div>` : "")
    + (x.lens ? `<div class="row"><span class="muted">${h(t("Lens"))}</span><span>${h(x.lens)}</span></div>` : "")
    + `<div class="row"><span class="muted">.xmp</span><span>${h(x.xmp === "user" ? t("yours (never changed)") : x.xmp === "studio" ? t("written by Studio") : t("none"))}</span></div>`
    + `<div class="row"><span class="muted">${h(t("File"))}</span><span class="small">${h(x.path)} · ${x.size_mb} MB</span></div>`;
}

async function setMark(p, change) {
  try {
    const r = await api(`/api/library/${S.lib.day}/${encodeURIComponent(p.key)}`, change);
    if (r && "develop" in r) { p.develop = r.develop; p.develop_yours = r.develop_yours; p.record = r.record; }
    if ("stars" in change) { p.stars = change.stars; p.origin = change.stars === null ? "" : "you"; }
    if ("rejected" in change) p.rejected = change.rejected;
    if ("landscape" in change) p.landscape = change.landscape;
    if ("species" in change) p.species = change.species;
    const keep = p;
    const i = visible().indexOf(keep);
    if (i >= 0) S.lib.sel = i;
    drawLibrary();
  } catch (e) { fail(e); }
}

function bindLibrary() {
  const L = S.lib;
  $("#sort").onchange = (e) => { L.sort = e.target.value; L.sel = 0; drawLibrary(); };
  document.querySelectorAll("[data-day]").forEach((el) => (el.onclick = () => { L.day = el.dataset.day; loadDay(); }));
  document.querySelectorAll("[data-place]").forEach((el) => (el.onclick = () => { L.place = L.place === el.dataset.place ? "" : el.dataset.place; L.sel = 0; drawLibrary(); }));
  document.querySelectorAll("[data-star]").forEach((el) => (el.onchange = () => { L.stars[el.dataset.star] = el.checked; L.sel = 0; drawLibrary(); }));
  if ($("#f-pending")) $("#f-pending").onchange = (e) => { L.pending = e.target.checked; L.sel = 0; drawLibrary(); };
  $("#f-rejected").onchange = (e) => { L.rejected = e.target.checked; L.sel = 0; drawLibrary(); };
  $("#f-todev").onchange = (e) => { L.todev = e.target.checked; L.sel = 0; drawLibrary(); };
  if ($("#rate-day")) $("#rate-day").onclick = () => runSteps([L.day], false);
  if ($("#rate-all")) $("#rate-all").onclick = () => {
    if (confirm(subject() === "birds" ? t("Find the birds and give stars to every photo of this work? With many photos it takes a while. Nothing is moved or renamed.") : starsQuestion(null))) runSteps("all", false);
  };
  document.querySelectorAll("#grid [data-i]").forEach((el) => (el.onclick = () => select(+el.dataset.i)));
}

// Why a photo got its automatic stars (the codes rate.py and people.py write in ratings.json).
const WHY = () => ({
  best_in_burst: t("the best of its burst"), close_to_best: t("nearly as good as the best of its burst"),
  good_photo: t("a good photo, not in a burst"), usable: t("usable"),
  best_of_poor_scene: t("the best of a burst with no good photo"),
  softer_than_burst: t("less sharp than the best of its burst"), subject_soft: t("the subject is not sharp"),
  eyes_closed: t("eyes look closed, kept at 3★"), nothing_sharp: t("nothing sharp in the frame"), no_image: t("frame all black or all white"),
  not_read: t("the photo could not be read"), below_min_sharpness: t("the bird is not sharp"),
  best_of_scene: t("the best of its scene"), another_pose: t("another pose of the scene"),
  species_has_better_5: t("the species has better photos that day"),
  no_bird_alone: t("no bird found"), no_bird_in_burst: t("no bird found, inside a burst"),
});

function select(i) {
  const L = S.lib;
  const n = visible().length;
  if (!n) return;
  L.sel = Math.min(Math.max(i, 0), n - 1);
  document.querySelectorAll("#grid .th").forEach((el) => el.classList.toggle("on", +el.dataset.i === L.sel));
  const el = document.querySelector(`#grid [data-i="${L.sel}"]`);
  if (el) el.scrollIntoView({ block: "nearest" });
  drawView();
}

document.addEventListener("keydown", (e) => {
  if (screen() !== "library" || !S.lib.photos.length) return;
  if (e.target.closest("input, select, textarea") || e.metaKey || e.ctrlKey || e.altKey) return;
  const p = visible()[S.lib.sel];
  if (e.key === "ArrowRight" || e.key === "ArrowDown") { select(S.lib.sel + 1); e.preventDefault(); }
  else if (e.key === "ArrowLeft" || e.key === "ArrowUp") { select(S.lib.sel - 1); e.preventDefault(); }
  else if (p && /^[0-5]$/.test(e.key)) setMark(p, { stars: +e.key });
  else if (p && (e.key === "x" || e.key === "X")) setMark(p, { rejected: !p.rejected });
  else if (p && (e.key === "d" || e.key === "D")) setMark(p, { develop: !p.develop });
});

// ---------- Identify ----------

async function speciesNames() {
  // One list of the country's species for every species field (an HTML datalist).
  if (S.idf.names && S.idf.namesLang === S.lang) return;
  try {
    S.idf.names = (await api("/api/species")).names;
    S.idf.namesLang = S.lang;
    S.idf.spl = null;
  } catch (e) { S.idf.names = []; }
  let dl = $("#spnames");
  if (!dl) { dl = document.createElement("datalist"); dl.id = "spnames"; document.body.appendChild(dl); }
  dl.innerHTML = S.idf.names.map((n) => `<option value="${h(n.name)}">${h(n.sci)}</option>`).join("");
}

/** The list the species search looks in (search.js): species, other groups' species, and the groups. */
function spAll() {
  const I = S.idf, groups = (I.view && I.view.groups) || [];
  if (!I.spl || I.splGroups !== groups.length) { I.spl = spSearchList(I.names || [], groups); I.splGroups = groups.length; }
  return I.spl;
}
const groupLabel = (id) => (((S.idf.view && S.idf.view.groups) || []).find((g) => g.id === id) || {}).label || id;
const groupSelect = (sc) => (S.idf.view.groups || []).length ? `<select class="i grp" data-grp="${h(sc.scene)}" aria-label="${h(t("Not a bird? Choose the group"))}">
    <option value="">${h(t("Not a bird?"))}</option>${S.idf.view.groups.map((g) => `<option value="${h(g.id)}">${h(g.label)}</option>`).join("")}</select>` : "";

/** The group of a typed name: a known name of a group list wins; a bird name is a bird; else the hint
 * (the scene's group), else none and the server decides. */
function groupOf(name, hint) {
  const f = spFold(name);
  const n = (S.idf.names || []).find((x) => spFold(x.name) === f || spFold(x.sci) === f);
  if (n) return n.group || "bird";
  return hint || "";
}

const pct = (p) => `${Math.round(p * 100)}%`;
const STATUS = () => ({ confirmed: t("Species confirmed"), suggested: t("Species suggested"), pending: t("Species pending"), no_bird: t("No bird found"), discarded: t("Discarded") });

async function renderIdentify() {
  if (!S.sheet) {
    $("#screen").innerHTML = noWork();
    return;
  }
  const L = S.lib, I = S.idf;
  try {
    const r = await api("/api/library");
    L.days = r.days; L.destination = r.destination; L.loose = r.loose;
  } catch (e) { fail(e); return; }
  if (!L.days.length) {
    $("#screen").innerHTML = noPhotos();
    return;
  }
  if (!I.day || !L.days.some((d) => d.day === I.day)) I.day = L.day && L.days.some((d) => d.day === L.day) ? L.day : L.days[0].day;
  await loadIdentify();
  speciesNames();
}

async function loadIdentify() {
  try { S.idf.view = await api(`/api/identify/${S.idf.day}`); } catch (e) { fail(e); return; }
  drawIdentify();
}

function sceneCard(sc) {
  const I = S.idf;
  const thumbs = sc.keys.slice(0, 8).map((k) => `<button class="mini${k === sc.best ? " on" : ""}" type="button" data-open="${h(k)}" aria-label="${h(k)}">
      <img loading="lazy" src="/api/thumb/${I.day}/${encodeURIComponent(k)}" alt=""><span class="stars">${starText(sc.stars[k])}</span></button>`).join("")
    + (sc.keys.length > 8 ? `<span class="muted small">+${sc.keys.length - 8}</span>` : "");
  const top = sc.top[0];
  const badge = (o) => o.on_list ? `<span class="tag ok">${h(t("on your checklist"))}</span>` : `<span class="tag">${h(t("not on your checklists"))}</span>`;
  const others = sc.top.slice(sc.status === "confirmed" ? 0 : 1, 5).filter((o) => o.name !== sc.current)
    .map((o) => `<button class="b small" type="button" data-pick-sp="${h(o.name)}" data-scene="${h(sc.scene)}">${h(o.name)} · ${pct(o.p)}</button>`).join("");
  const gtop = (sc.group_top || []).map((o) => `<button class="b small" type="button" data-pick-sp="${h(o.name)}" data-group="${h(sc.group)}" data-scene="${h(sc.scene)}">${h(o.name)} · ${pct(o.p)}</button>`).join("");
  return `<div class="card scene st-${sc.status}" data-sc="${h(sc.scene)}">
    <div class="l1"><span class="r">${h(t("Scene {n}", { n: sc.scene }))} · ${h(sc.time.slice(0, 5))} · ${h(pretty(sc.place))}</span>
      <span class="tag st">${h(STATUS()[sc.status])}</span>${groupTag(sc)}</div>
    <div class="strip">${thumbs}</div>
    ${sc.group_suggested ? `
      <div class="sugg"><span class="spname">${h(t("Looks like: {group}", { group: sc.group_label.toLowerCase() }))}</span> <span class="muted">${pct(sc.group_p)}</span></div>
      <div class="muted small">${h(t("Not a bird: it stays out of eBird. Choose the name or type it."))}</div>
      ${gtop ? `<div class="btns">${gtop}</div>` : ""}
      <div class="seg">
        <input class="i" data-sp-input="${h(sc.scene)}" data-group="${h(sc.group)}" placeholder="${h(t("Type the name"))}" aria-label="${h(t("Name"))}">
        <button class="b small" type="button" data-pick-sp="" data-group="${h(sc.group)}" data-scene="${h(sc.scene)}">${h(t("Just “{group}”", { group: sc.group_label }))}</button>
      </div>`
    : sc.birds.length ? `
      ${top ? `<div class="sugg"><span class="spname">${h(sc.current || top.name)}</span>
        ${sc.status !== "confirmed" ? `<span class="muted">${h(top.sci)}${sc.sides ? "" : ` · ${pct(top.p)}`}</span> ${badge(top)}` : ""}</div>` : ""}
      ${bothSides(sc)}
      ${sc.status === "pending" && top && !(sc.sides && sc.sides.doubt) ? `<div class="muted small">${h(sc.namable ? "" : sc.sides && sc.sides.replaced ? t("Taken from your checklist, not from the model: confirm it or choose another.") : (S.idf.view.checklists ? t("Low confidence or not on your checklists: confirm it or choose another.") : t("No eBird checklist for this day: confirm the species to use it in the name.")))}</div>` : ""}
      ${others ? `<div class="muted small">${h(t("Other options"))}</div><div class="btns">${others}</div>` : ""}
      <div class="seg">
        <input class="i" data-sp-input="${h(sc.scene)}" placeholder="${h(t("Type another species"))}" aria-label="${h(t("Species"))}">
        ${sc.status !== "confirmed" && (sc.current || top) ? `<button class="b small p" type="button" data-confirm="${h(sc.scene)}" data-name="${h(sc.current || top.name)}">${h(t("Confirm"))}</button>` : ""}
        ${sc.status === "confirmed" ? `<button class="b small" type="button" data-pick-sp="" data-scene="${h(sc.scene)}">${h(t("Undo confirmation"))}</button>` : ""}
      </div>
      <div class="small">${h(t("Edited photo name"))}: ${h(sc.file_name)}</div>`
    : `${sc.confirmed ? `<div class="sugg"><span class="spname">${h(sc.confirmed)}</span></div>` : ""}
      <div class="muted small">${h(t("The detector found no bird here. Stars: 1 if alone, 2 in a burst."))}</div>
      <div class="muted small">${h(t("Not a bird? Choose the group (it stays out of eBird):"))}</div>
      <div class="btns">${(I.view.groups || []).map((g) => `<button class="b small${sc.group === g.id && !sc.group_suggested ? " p" : ""}" type="button" data-pick-sp="" data-group="${h(g.id)}" data-scene="${h(sc.scene)}">${h(g.label)}</button>`).join("")}</div>
      <div class="seg"><input class="i" data-sp-input="${h(sc.scene)}" placeholder="${h(t("A bird after all? Type the species"))}" aria-label="${h(t("Name"))}">
        ${sc.status === "confirmed" ? `<button class="b small" type="button" data-pick-sp="" data-scene="${h(sc.scene)}">${h(t("Undo confirmation"))}</button>` : ""}</div>`}
    ${sc.group_suggested || !sc.birds.length ? "" : `<div class="seg">${groupSelect(sc)}</div>`}
  </div>`;
}

// A day with no eBird checklist: the user can say the state, and its species weigh more (identify.py).
function whereCard(v) {
  if (v.checklists) return "";
  const help = `<div class="small2">${h(t("Suggestions are better with your eBird checklists of the day or the itinerary."))} <a href="#organize">${h(t("Add the eBird spreadsheet or the itinerary"))}</a></div>`;
  if (!v.regions || !v.regions.length) return help;
  const name = (code) => (v.regions.find((r) => r.code === code) || {}).name || code;
  const stale = v.ran && (v.used_region || "") !== (v.region || "");
  return `${help}
    <label class="f">${h(t("Or say where these photos were taken"))}<select class="i" id="id-where">
      <option value="">${h(t("Anywhere in the country"))}</option>
      ${v.regions.map((r) => `<option value="${h(r.code)}" ${v.region === r.code ? "selected" : ""}>${h(r.name)}</option>`).join("")}</select></label>
    ${v.region && S.lib.days.length > 1 ? `<button class="b small" type="button" id="id-where-all">${h(t("Use {place} for every day with no checklist", { place: name(v.region) }))}</button>` : ""}
    ${stale ? `<div class="warn small2">${h(t("The place changed: identify again to use it."))}</div>`
      : v.ran && v.used_region ? `<div class="muted small2">${h(t("Used: the {n} species recorded in {place} weigh more.", { n: v.region_species, place: name(v.used_region) }))}</div>` : ""}`;
}

function drawIdentify() {
  const L = S.lib, I = S.idf, v = I.view;
  const day = L.days.find((d) => d.day === I.day);
  const lists = v.checklists
    ? t("eBird checklists of the day: {n} ({s} species). Species on them weigh more.", { n: v.checklists, s: v.checklist_species })
    : t("No eBird checklist for this day. Studio still suggests, but the names stay “species pending” until you confirm.");
  let side = `<div class="list"><div class="r">${h(daysTitle())}</div>
      ${L.days.map((d) => `<button class="dayitem${d.day === I.day ? " on" : ""}" type="button" data-iday="${d.day}">${h(dayName(d))}</button>`).join("")}
    </div>
    ${needsCountry() ? countryCard() : ""}
    <div class="card"><div class="r">${h(t("This day"))}</div>
      <div class="row"><span class="muted">${h(t("Photos"))}</span><span>${v.photos}</span></div>
      <div class="muted" style="font-size:15px">${h(lists)}</div>
      ${whereCard(v)}
      <div class="btns"><button class="b${v.ran ? "" : " p"}" type="button" id="run-id" ${needsCountry() ? "disabled" : ""}>${h(v.ran ? t("Identify again") : t("Identify and rate this day"))}</button>
        ${L.days.length > 1 ? `<button class="b" type="button" id="run-id-all" ${needsCountry() ? "disabled" : ""}>${h(t("All days ({n})", { n: L.days.length }))}</button>` : ""}</div>
      ${v.ran ? "" : `<div class="muted" style="font-size:15px">${h(t("Finds the birds, groups the bursts, suggests the species and gives stars. The first time it downloads the models and the species names."))}</div>`}
    </div>`;
  let main;
  if (!v.ran) {
    main = `<div class="empty">${h(t("This day has not been identified yet."))}</div>`;
  } else {
    const c = v.counts || {};
    const toCheck = (c.suggested || 0) + (c.pending || 0);
    side += `<div class="card"><div class="r">${h(t("Result"))}</div>
      <div class="row"><span class="muted">${h(t("Photos with a bird"))}</span><span>${v.with_bird}</span></div>
      <div class="row"><span class="muted">${h(t("Scenes (bursts)"))}</span><span>${v.scenes.length}</span></div>
      <div class="row"><span class="muted">${h(t("Confirmed"))}</span><span>${c.confirmed || 0}</span></div>
      <div class="row"><span class="muted">${h(t("Suggested"))}</span><span>${c.suggested || 0}</span></div>
      <div class="row"><span class="muted">${h(t("Species pending"))}</span><span class="${c.pending ? "warn" : ""}">${c.pending || 0}</span></div>
      ${v.approved && v.approved.at ? `<div class="row"><span class="muted">${h(t("Approved"))}</span><span>${h(t("on the tablet, {day} at {time}", { day: fmtDay(v.approved.at.slice(0, 10)), time: v.approved.at.slice(11, 16) }))}</span></div>` : ""}
      <div class="row"><span class="muted">${h(t("Stars"))}</span><span class="stars">${[5, 4, 3, 2, 1].map((n) => `${n}★ ${v.stars[n] || 0}`).join(" · ")}</span></div>
      <div class="btns">
        <button class="b" type="button" id="accept-all" ${c.suggested ? "" : "disabled"}>${h(t("Accept all suggestions ({n})", { n: c.suggested || 0 }))}</button>
        <button class="b" type="button" id="write-xmp">${h(t("Write stars and species to the .xmp"))}</button>
      </div>
      <div class="muted" style="font-size:14px">${h(t("Only .xmp files written by Studio, or new ones. Yours are never changed."))}</div>
    </div>
    <div class="card"><div class="r">${h(t("Species of the day"))}</div>
      ${v.species.map((g) => `<div class="row"><span>${g.confirmed ? "✓ " : ""}${h(g.name)}</span><span class="muted">${h(t("{n} photos", { n: g.photos }))}</span></div>`).join("")
        || `<div class="muted" style="font-size:15px">—</div>`}
    </div>`;
    const shown = v.scenes.filter((s) => I.filter === "all" || (I.filter === "check" ? (s.status === "suggested" || s.status === "pending")
      : I.filter === "confirmed" ? s.status === "confirmed" : I.filter === "discarded" ? s.status === "discarded"
        : s.status === "no_bird" || (s.status === "confirmed" && !s.birds.length)));   // a group chosen here stays in view
    const tab = (id, label, n) => `<button class="b small${I.filter === id ? " p" : ""}" type="button" data-filter="${id}">${h(label)} (${n})</button>`;
    main = `<div style="display:flex;flex-wrap:wrap;align-items:end;justify-content:space-between;gap:12px">
        <div><div class="r">${h(t("Identify and rate"))}</div><h2>${h(t("Check the species of each scene"))}</h2></div>
        <div class="btns">${tab("check", t("To check"), toCheck)}${tab("confirmed", t("Confirmed"), c.confirmed || 0)}${tab("no_bird", t("No bird"), c.no_bird || 0)}${tab("discarded", t("Discarded scenes"), c.discarded || 0)}${tab("all", t("All"), v.scenes.length)}</div>
      </div>
      <div class="scenes">${shown.map(sceneCard).join("") || `<div class="empty">${h(I.filter === "check" ? t("Nothing left to check on this day.") : t("No scene here."))}</div>`}</div>`;
  }
  $("#screen").innerHTML = `<div class="bar2"><div class="crumb">${h(L.destination)} › <b>${h(dayCrumb(day))}</b></div></div>
    <div class="layout"><aside class="lib-side">${side}</aside><main class="main">${main}</main></div>`;
  $("#foot").innerHTML = `<span>${h(t("The species is a suggestion until you confirm it. The RAW files never change name."))}</span>`;
  bindIdentify();
}

const groupTag = (sc) => sc.group && !sc.group_suggested ? ` <span class="tag">${h(sc.group_label)}</span>` : "";

async function confirmScene(scene, species, group) {
  try {
    await api(`/api/identify/${S.idf.day}/confirm`, group ? { scene, species, group } : { scene, species });
    await loadIdentify();
  } catch (e) { fail(e); }
}

function bindIdentify() {
  const I = S.idf;
  bindCountry();
  if ($("#run-id-all")) $("#run-id-all").onclick = () => {
    if (confirm(t("Find the birds, suggest the species and give stars to every photo of this work? With many photos it takes a while. Nothing is moved or renamed."))) runSteps("all", true);
  };
  document.querySelectorAll("[data-iday]").forEach((el) => (el.onclick = () => { I.day = el.dataset.iday; loadIdentify(); }));
  document.querySelectorAll("[data-filter]").forEach((el) => (el.onclick = () => { I.filter = el.dataset.filter; drawIdentify(); }));
  document.querySelectorAll("[data-confirm]").forEach((el) => (el.onclick = () => confirmScene(el.dataset.confirm, el.dataset.name)));
  document.querySelectorAll("[data-pick-sp]").forEach((el) => (el.onclick = () => confirmScene(el.dataset.scene, el.dataset.pickSp, el.dataset.group)));
  document.querySelectorAll("[data-sp-input]").forEach((el) => {
    spAttach(el, spAll, (name, group) => confirmScene(el.dataset.spInput, name, group), groupLabel);
    el.addEventListener("keydown", (e) => {
      const v = el.value.trim();
      if (e.key === "Enter" && v) { e.preventDefault(); confirmScene(el.dataset.spInput, v, groupOf(v, el.dataset.group)); }
    });
  });
  document.querySelectorAll("[data-grp]").forEach((el) => (el.onchange = () => { if (el.value) confirmScene(el.dataset.grp, "", el.value); }));
  document.querySelectorAll("[data-open]").forEach((el) => (el.onclick = () => {
    const sc = el.closest("[data-sc]") && I.view.scenes.find((x) => x.scene === el.closest("[data-sc]").dataset.sc);
    if (sc) openSceneView(sc.scene, Math.max(0, sc.keys.indexOf(el.dataset.open)));
  }));
  if ($("#id-where")) $("#id-where").onchange = async (e) => {
    try { await api(`/api/identify/${S.idf.day}/where`, { region: e.target.value }); await loadIdentify(); if ($("#id-where")) $("#id-where").focus(); } catch (err) { fail(err); }
  };
  if ($("#id-where-all")) $("#id-where-all").onclick = async () => {
    try { const r = await api(`/api/identify/${S.idf.day}/where`, { region: S.idf.view.region, all: true }); toast(t("Place saved for {n} days.", { n: r.days })); } catch (err) { fail(err); }
  };
  $("#run-id").onclick = async () => {
    try {
      await api(`/api/identify/${I.day}`, {});
      await watchJob(async () => { toast(t("Day identified. Check the scenes marked “To check”.")); I.filter = "check"; await loadIdentify(); });
    } catch (e) { fail(e); }
  };
  const acc = $("#accept-all");
  if (acc) acc.onclick = async () => {
    if (!confirm(t("Accept the suggested species of {n} scenes?", { n: I.view.counts.suggested }))) return;
    try {
      await api(`/api/identify/${I.day}/confirm`, { accept_suggestions: true });
      await loadIdentify();
    } catch (e) { fail(e); }
  };
  const wx = $("#write-xmp");
  if (wx) wx.onclick = async () => {
    if (!confirm(t("Write the stars and species of this day to the .xmp files? Bridge and Lightroom will see them. Your own .xmp files are left as they are."))) return;
    try {
      await api(`/api/identify/${I.day}/xmp`, {});
      await watchJob(async (r) => toast(t("New .xmp: {a}. Studio .xmp updated: {b}. Your .xmp left untouched: {c}.", { a: r.new || 0, b: r.updated || 0, c: r.user_untouched || 0 })));
    } catch (e) { fail(e); }
  };
}

// Large view of a scene's photos, with the species: all the options and a field to type another.
function openSceneView(scene, i) {
  S.idf.sv = { scene, i, only: false };
  let el = $("#idview");
  if (!el) {
    el = document.createElement("div");
    el.id = "idview";
    document.body.appendChild(el);
    el.onclick = (e) => { if (e.target.id === "idview") closeSceneView(); };
  }
  el.hidden = false;
  drawSceneView();
}

function closeSceneView() {
  S.idf.sv = null;
  const el = $("#idview");
  if (el) el.hidden = true;
}

function drawSceneView() {
  const I = S.idf, V = I.sv;
  const sc = V && I.view.scenes.find((x) => x.scene === V.scene);
  if (!sc) { closeSceneView(); return; }
  V.i = Math.min(Math.max(V.i, 0), sc.keys.length - 1);
  const k = sc.keys[V.i];
  const rej = sc.rejected.includes(k);
  const own = sc.names[k] || "";              // this photo's own name, when the scene has two species
  const split = new Set(Object.values(sc.names)).size > 1;
  const opts = sc.top.filter((o) => o.name !== sc.confirmed)
    .map((o) => `<button class="b small" type="button" data-svpick="${h(o.name)}" data-group="bird">${h(o.name)} · ${pct(o.p)}${o.on_list ? " ●" : ""}</button>`).join("");
  const gopts = (sc.group_top || []).filter((o) => o.name !== sc.confirmed)
    .map((o) => `<button class="b small" type="button" data-svpick="${h(o.name)}" data-group="${h(sc.ai_group)}">${h(o.name)} · ${pct(o.p)}</button>`).join("");
  const chips = (I.view.groups || []).map((g) => `<button class="b small${sc.group === g.id && !sc.group_suggested ? " p" : ""}" type="button" data-svpick="" data-group="${h(g.id)}">${h(g.label)}</button>`).join("");
  $("#idview").innerHTML = `<div class="svbox" role="dialog" aria-modal="true" aria-label="${h(t("Scene {n}", { n: sc.scene }))}">
    <div class="svpic"><img src="/api/thumb/${I.day}/${encodeURIComponent(k)}?size=l" alt="${h(k)}">
      <div class="svnav">
        <button class="b small" type="button" id="sv-prev" ${V.i ? "" : "disabled"} aria-label="${h(t("Previous photo"))}">‹</button>
        <span class="small">${V.i + 1} / ${sc.keys.length} · ${h(k)}${rej ? ` <span class="tag rejtag">${h(t("Discarded"))}</span>` : ""}</span>
        <button class="b small" type="button" id="sv-next" ${V.i < sc.keys.length - 1 ? "" : "disabled"} aria-label="${h(t("Next photo"))}">›</button>
      </div>
      <div class="svmark">
        <div class="starbtns" role="group" aria-label="${h(t("Stars"))}">
          ${[1, 2, 3, 4, 5].map((n) => `<button type="button" data-svstar="${n}" class="${(sc.stars[k] || 0) >= n ? "on" : ""}" aria-label="${h(t("{n} stars", { n }))}">★</button>`).join("")}
        </div>
        <button class="b small" type="button" id="sv-rej">${h(rej ? t("Keep") : t("Discard"))}</button>
      </div>
    </div>
    <div class="svside">
      <div class="l1"><span class="r">${h(t("Scene {n}", { n: sc.scene }))} · ${h(sc.time.slice(0, 5))} · ${h(pretty(sc.place))}</span>
        <button class="b small" type="button" id="sv-close">${h(t("Close"))}</button></div>
      <div><span class="spname">${h(sc.confirmed || sc.current || (sc.group_suggested ? t("Looks like: {group}", { group: sc.group_label.toLowerCase() }) : t("Species pending")))}</span> <span class="tag st">${h(STATUS()[sc.status])}</span>${groupTag(sc)}</div>
      ${split ? `<div class="small">${h(t("This photo: {name}", { name: own || t("Species pending") }))}</div>` : ""}
      ${gopts ? `<div class="muted small2">${h(t("Not a bird? Options from Studio ({group}, {p}):", { group: sc.ai_group_label.toLowerCase(), p: pct(sc.group_p || 0) }))}</div>
        <div class="btns">${gopts}</div>` : ""}
      ${sc.group ? "" : sc.birds.length ? `
        ${bothSides(sc)}
        <div class="muted small2">${h(t("Options from Studio (● = on your checklist):"))}</div>
        <div class="btns">${opts}</div>`
      : `<div class="muted small2">${h(t("The detector found no bird here. Stars: 1 if alone, 2 in a burst."))}</div>`}
        <div class="seg">
          <input class="i" id="sv-type" placeholder="${h(t("Type the right name"))}" aria-label="${h(t("Name"))}">
          <button class="b p" type="button" id="sv-ok">${h(t("Save"))}</button>
        </div>
        <div class="muted small2">${h(t("Not a bird? Choose the group (it stays out of eBird):"))}</div>
        <div class="btns">${chips}</div>
        ${sc.status === "confirmed" ? `<div class="btns"><button class="b small" type="button" data-svpick="" data-group="">${h(t("Undo confirmation"))}</button></div>` : ""}
        ${sc.keys.length > 1 ? `<div class="btns"><span class="muted small2">${h(t("Applies to:"))}</span>
          <button class="b small${V.only ? "" : " p"}" type="button" data-only="0">${h(t("the {n} photos of the scene", { n: sc.keys.length }))}</button>
          <button class="b small${V.only ? " p" : ""}" type="button" data-only="1">${h(t("only this photo"))}</button></div>
          ${V.only ? `<div class="muted small2">${h(t("Two species in the scene? Name the scene with one, then this photo with the other."))}</div>` : ""}`
        : `<div class="muted small2">${h(t("Applies to this photo."))}</div>`}
        ${sc.current || sc.confirmed ? `<div class="small">${h(t("Edited photo name"))}: ${h(sc.file_name)}</div>` : ""}
      <div class="btns"><button class="b small" type="button" id="sv-lib">${h(t("Open in the Library"))}</button></div>
      <div class="keys">${t("Keys: {stars} stars · {zero} clear · {x} discard · {arrows} photos of the scene · {esc} close", {
        stars: "<kbd>1</kbd>–<kbd>5</kbd>", zero: "<kbd>0</kbd>", x: "<kbd>X</kbd>", arrows: "<kbd>←</kbd> <kbd>→</kbd>", esc: "<kbd>Esc</kbd>" })}</div>
    </div>
  </div>`;
  const save = async (name, group) => {
    try {
      const body = { scene: sc.scene, species: name };
      if (group) body.group = group;
      if (V.only && sc.keys.length > 1) body.keys = [k];
      await api(`/api/identify/${I.day}/confirm`, body);
      I.view = await api(`/api/identify/${I.day}`);
      const label = name || ((I.view.groups || []).find((g) => g.id === group) || {}).label;
      toast(label ? t("Saved: {name}", { name: label }) : t("Confirmation undone"));
      drawIdentify();
      drawSceneView();
    } catch (e) { fail(e); }
  };
  $("#sv-close").onclick = closeSceneView;
  $("#sv-prev").onclick = () => { V.i -= 1; drawSceneView(); };
  $("#sv-next").onclick = () => { V.i += 1; drawSceneView(); };
  $("#sv-lib").onclick = () => { closeSceneView(); S.lib.day = I.day; S.lib.want = k; location.hash = "#library"; };
  document.querySelectorAll("#idview [data-svpick]").forEach((b) => (b.onclick = () => save(b.dataset.svpick, b.dataset.group)));
  document.querySelectorAll("#idview [data-only]").forEach((b) => (b.onclick = () => { V.only = b.dataset.only === "1"; drawSceneView(); }));
  document.querySelectorAll("#idview [data-svstar]").forEach((b) => (b.onclick = () => markInView(k, { stars: +b.dataset.svstar === sc.stars[k] ? null : +b.dataset.svstar })));
  $("#sv-rej").onclick = () => markInView(k, { rejected: !rej });
  spAttach($("#sv-type"), spAll, (name, group) => save(name, group), groupLabel);
  const ok = $("#sv-ok");
  if (ok) {
    ok.onclick = () => { const v = $("#sv-type").value.trim(); if (v) save(v, groupOf(v, sc.group_suggested || (sc.status === "confirmed" && sc.group) ? sc.group : "")); };
    $("#sv-type").onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); ok.click(); } };
  }
}

/** Stars or discard for one photo, from the scene view (same as the Library). */
async function markInView(key, change) {
  const I = S.idf;
  try {
    await api(`/api/library/${I.day}/${encodeURIComponent(key)}`, change);
    I.view = await api(`/api/identify/${I.day}`);
    if ("rejected" in change) toast(change.rejected ? t("Discarded: it stays out of the edited photos. The file is not deleted.") : t("Kept"));
    drawIdentify();
    drawSceneView();
  } catch (e) { fail(e); }
}

document.addEventListener("keydown", (e) => {
  if (!S.idf.sv || screen() !== "identify") return;
  if (e.key === "Escape") { closeSceneView(); return; }
  if (e.target.closest("input, select, textarea")) return;
  const V = S.idf.sv, sc = S.idf.view.scenes.find((x) => x.scene === V.scene), k = sc && sc.keys[V.i];
  if (k && /^[0-5]$/.test(e.key)) { markInView(k, { stars: e.key === "0" ? null : +e.key }); e.preventDefault(); return; }
  if (k && (e.key === "x" || e.key === "X")) { markInView(k, { rejected: !sc.rejected.includes(k) }); e.preventDefault(); return; }
  if (e.key === "ArrowRight") { S.idf.sv.i += 1; drawSceneView(); e.preventDefault(); }
  else if (e.key === "ArrowLeft") { S.idf.sv.i -= 1; drawSceneView(); e.preventDefault(); }
});
window.addEventListener("hashchange", closeSceneView);

// ---------- Send a folder to iNaturalist (inat_folder.py) ----------
// For photos already chosen and edited elsewhere. Depends on no other step: no work is opened and
// nothing is written beside the photos.

async function renderInatFolder() {
  const I = S.inf;
  if (!I.path) { location.hash = "#folders"; return; }
  try {
    I.view = await api("/api/inatfolder?path=" + encodeURIComponent(I.path));
  } catch (e) { fail(e); location.hash = "#folders"; return; }
  inatFolderPicks();
  drawInatFolder();
}

// Where the folder's photos can go. iNaturalist: Studio sends. eBird and WikiAves: the browser extension.
const IF_SITES = () => ({ inat: "iNaturalist", ebird: "eBird", wikiaves: "WikiAves" });
// What an observation still needs for the destination chosen ("" = it can go) and whether it is all there.
function ifState(o) {
  const site = S.inf.site || "inat";
  if (site === "inat") return { why: o.where ? (o.when ? "" : "date") : "place", sent: o.sent, queued: 0, target: o.target };
  const x = o.sites[site];
  return { why: x.why, sent: x.sent >= o.photos.length, queued: x.queued, target: "" };
}
const ifCan = (o) => { const x = ifState(o); return !x.why && !x.sent && x.queued < o.photos.length; };

// Ticked by default: every observation that can go. One that just became able to go is ticked too.
function inatFolderPicks() {
  const I = S.inf, site = I.site || "inat";
  I.picks = I.picks || {}; I.wasAll = I.wasAll || {};
  const pick = (I.picks[site] = I.picks[site] || {}), was = (I.wasAll[site] = I.wasAll[site] || {});
  I.view.observations.forEach((o) => {
    const can = ifCan(o);
    if (!(o.id in pick) || !can || was[o.id] === false) pick[o.id] = can;
    was[o.id] = can;
  });
  I.pick = pick;
}

function drawInatFolder() {
  const I = S.inf, v = I.view;
  if (!v) return;
  const site = I.site || "inat", st = v.status;
  const chosen = v.observations.filter((o) => I.pick[o.id] && ifCan(o));
  const n = chosen.length, nph = chosen.reduce((a, o) => a + o.photos.length - (site === "inat" ? 0 : o.sites[site].sent + o.sites[site].queued), 0);
  const queued = site === "inat" ? 0 : v.observations.reduce((a, o) => a + o.sites[site].queued, 0);
  const tabs = `<div class="btns" role="group" aria-label="${h(t("Where to publish"))}">${Object.entries(IF_SITES()).map(([k, label]) =>
      `<button class="b${site === k ? " p" : ""}" type="button" data-if-site="${k}" aria-pressed="${site === k}">${h(label)}</button>`).join("")}</div>`;
  const conn = st.connected
    ? `<div class="row small2"><span>${h(t("Connected as {login} ({hours} h left).", { login: st.login || "?", hours: Math.floor(st.hours_left) }))}</span>
        <button class="b small" type="button" id="if-out">${h(t("Disconnect"))}</button></div>`
    : `<div class="small2">${t("To connect: open {link} while logged in to iNaturalist. The page shows a short text with a long code: copy all of it and paste it here. It lasts 24 hours and Studio keeps it only while open, never on disk.", { link: `<a href="https://www.inaturalist.org/users/api_token" target="_blank" rel="noopener">inaturalist.org/users/api_token</a>` })}</div>
        <div class="btns"><label class="f" style="flex:1 1 240px">${h(t("Your iNaturalist key"))}<input class="i" type="password" id="if-key" autocomplete="off"></label>
        <button class="b p" type="button" id="if-in" style="align-self:flex-end">${h(t("Connect"))}</button></div>`;
  const pl = v.place;
  const placeNow = pl
    ? `<div class="row small2"><span><b>${h(pl.name || t("Coordinates you typed"))}</b> · ${h(pl.lat)}, ${h(pl.lon)} · ${h(t("within {m} m", { m: pl.accuracy }))}</span>
        <button class="b small" type="button" id="if-place-clear">${h(t("Change the place"))}</button></div>`
    : `<div class="btns"><label class="f" style="flex:1 1 280px">${h(t("Town, park or reserve, or coordinates (latitude, longitude)"))}
          <input class="i" id="if-place-q" value="${h(I.q)}" autocomplete="off" placeholder="${h(t("e.g. Ubatuba, or -23.4336, -45.0838"))}"></label>
        <button class="b" type="button" id="if-place-go" style="align-self:flex-end">${h(t("Search"))}</button></div>
        ${I.places ? (I.places.length
          ? `<div class="list" role="list">${I.places.map((x, i) => `<button class="dayitem" type="button" role="listitem" data-if-place="${i}">${h(x.name)} <span class="muted small2">· ${h(t("within {m} m", { m: x.accuracy }))}</span></button>`).join("")}</div>`
          : `<div class="muted small2">${h(t("No place found with this name. Try the town, or paste the coordinates."))}</div>`) : ""}`;
  const placeCard = site === "inat" && (v.no_place || pl) ? `<section class="card${v.no_place && !pl ? " warnbox" : ""}">
      <h3 style="margin:0">${h(t("Where were the photos taken?"))}</h3>
      <div class="small2">${h(v.no_place && !pl
        ? (v.no_place === 1 ? t("1 observation has no GPS inside its photos. iNaturalist needs a place: say where it was.") : t("{n} observations have no GPS inside their photos. iNaturalist needs a place: say where they were.", { n: v.no_place }))
        : t("Used only for the photos with no GPS inside them. The ones with GPS keep their own place."))}</div>
      ${placeNow}</section>` : "";
  const dateCard = site === "inat" && (v.no_date || v.date) ? `<section class="card${v.no_date && !v.date ? " warnbox" : ""}">
      <h3 style="margin:0">${h(t("When were the photos with no date taken?"))}</h3>
      <div class="small2">${h(t("Some files have no date inside (edited copies often lose it). The day you give is used only for them."))}</div>
      <label class="f" style="max-width:240px">${h(t("Day"))}<input class="i" type="date" id="if-date" value="${h(v.date)}"></label></section>` : "";
  const top = site === "inat" ? `<section class="card"><h3 style="margin:0">${h(t("Your iNaturalist account"))}</h3>${conn}</section>${placeCard}${dateCard}`
    : site === "ebird" ? `<section class="card${v.checklist ? "" : " warnbox"}"><h3 style="margin:0">${h(t("The eBird checklist of these photos"))}</h3>
        <div class="small2">${h(t("The photos are attached to a checklist that already exists in your eBird account. Paste its link (or its code, such as S123456789). An observation can name another checklist below."))}</div>
        <label class="f" style="max-width:520px">${h(t("Checklist link or code"))}<input class="i" id="if-check" value="${h(v.checklist)}" autocomplete="off" placeholder="https://ebird.org/checklist/S…"></label>
        <div class="small2">${h(t("Only photos with the species named by you go to eBird, never a captive animal. Each photo goes to its species on the checklist: the species must be on it."))}</div></section>`
    : `<section class="card"><h3 style="margin:0">WikiAves</h3>
        <div class="small2">${h(t("Only birds photographed in Brazil, with the species named by you, never a captive bird. The extension puts the files on the upload page and fills in the species; you tick the terms and click send yourself."))}</div>
        <div class="row small2"><span>${h(t("Today: {s} sent, {w} waiting, {l} left of your limit of {n} a day.", { s: v.wikiaves_today.sent, w: v.wikiaves_today.waiting, l: v.wikiaves_today.left, n: v.wikiaves_today.limit }))}</span></div></section>`;
  const WHY = { place: t("needs a place"), date: t("needs a date"), species: t("needs the species"), captive: t("captive: not published"), checklist: t("needs a checklist") };
  const one = (o, i) => {
    const x = ifState(o);
    const whereTxt = !o.where ? t("no place yet") : o.where.source === "gps" ? t("place: the photo's GPS") : t("place: {name}", { name: o.where.name || `${o.where.lat}, ${o.where.lon}` });
    const whenTxt = o.day ? `${o.day.slice(8, 10)}/${o.day.slice(5, 7)}/${o.day.slice(0, 4)}${o.time ? " · " + o.time : ""}` : t("no date yet");
    const tag = x.sent ? (x.target ? `<a class="tag ok" href="https://www.inaturalist.org/observations/${encodeURIComponent(x.target)}" target="_blank" rel="noopener">${h(t("sent"))}</a>` : `<span class="tag ok">${h(t("sent"))}</span>`)
      : x.why ? `<span class="tag">${h(WHY[x.why])}</span>` : x.queued ? `<span class="tag ok">${h(t("waiting for the extension"))}</span>` : "";
    const locked = site === "inat" && o.sent;        // on iNaturalist already: its name and photos no longer change here
    return `<section class="card ifobs${x.sent ? " done" : ""}" aria-label="${h(t("Observation {n}", { n: i + 1 }))}">
      <div class="ifhead">
        <label><input type="checkbox" data-if-pick="${h(o.id)}" ${I.pick[o.id] && ifCan(o) ? "checked" : ""} ${ifCan(o) ? "" : "disabled"}> <b>${h(t("Observation {n}", { n: i + 1 }))}</b></label>
        <span class="muted small2">${h(whenTxt)}${site === "inat" ? ` · ${h(whereTxt)}` : site === "ebird" && o.checklist ? ` · ${h(o.checklist)}` : ""} · ${h(o.photos.length === 1 ? t("1 photo") : t("{n} photos", { n: o.photos.length }))}</span>
        ${tag}
      </div>
      <div class="ifphotos">${o.photos.map((name, k) => `<figure>
          <img loading="lazy" src="${thumbUrl(joinPath(v.path, name))}" alt="${h(name)}">
          <figcaption class="small2">${h(name)}</figcaption>
          ${k > 0 && !locked ? `<button class="b small" type="button" data-if-cut="${h(name)}">${h(t("Another animal from here"))}</button>` : ""}
        </figure>`).join("")}</div>
      ${locked ? "" : `<div class="btns">
        <label class="f" style="flex:1 1 280px">${h(site === "inat" ? t("Species (optional)") : t("Species"))}
          <input class="i" data-if-sp="${h(o.id)}" list="if-dl-${i}" value="${h(o.species)}" autocomplete="off" placeholder="${h(site === "inat" ? t("Type the name; leave empty if you do not know") : t("Type the name and choose it from the list"))}">
          <datalist id="if-dl-${i}"></datalist></label>
        ${site === "ebird" ? `<label class="f" style="flex:0 1 200px">${h(t("Another checklist (optional)"))}<input class="i" data-if-check="${h(o.id)}" value="${h(o.own_checklist)}" autocomplete="off" placeholder="S…"></label>` : ""}
        <label class="ifcheck"><input type="checkbox" data-if-captive="${h(o.id)}" ${o.captive ? "checked" : ""}> ${h(t("Captive or cultivated (zoo, garden, pet)"))}</label>
        ${i > 0 ? `<button class="b small" type="button" data-if-join="${h(o.id)}" style="align-self:flex-end">${h(t("Same animal as the observation above"))}</button>` : ""}
      </div>${o.common ? `<div class="muted small2">${h(o.common)}</div>` : ""}`}
    </section>`;
  };
  const list = v.observations.length
    ? v.observations.map(one).join("")
    : `<div class="empty">${h(t("No JPEG photo directly in this folder. Export the edited photos as JPEG and open that folder."))}</div>`;
  const sendBar = !v.observations.length ? "" : site === "inat" ? `<div class="btns ifsend">
        <button class="b p" type="button" id="if-send" ${n && st.connected ? "" : "disabled"}>${h(n === 1 ? t("Send to iNaturalist (1 observation)") : t("Send to iNaturalist ({n} observations)", { n }))}</button>
        <button class="b small" type="button" id="if-mark" ${n ? "" : "disabled"}>${h(t("I already sent these"))}</button>
        ${!st.connected ? `<span class="muted small2" style="align-self:center">${h(t("Connect to iNaturalist first."))}</span>` : ""}
      </div>
      ${n > v.max_per_batch ? `<div class="warn small2">${h(t("At most {n} per send: the others wait for the next one.", { n: v.max_per_batch }))}</div>` : ""}
      <div class="muted small2">${h(v.geoprivacy === "open" ? t("The place is sent as it is and is public; iNaturalist hides the place of threatened species by itself. Do not send photos of nests.") : t("Do not send photos of nests."))}</div>`
    : `<div class="btns ifsend">
        <button class="b p" type="button" id="if-approve" ${nph ? "" : "disabled"}>${h(site === "ebird" ? t("Approve for eBird ({n} photos)", { n: nph }) : t("Approve for WikiAves ({n} photos)", { n: nph }))}</button>
        <button class="b small" type="button" id="if-mark" ${n ? "" : "disabled"}>${h(t("I already sent these"))}</button>
        ${queued ? `<button class="b small" type="button" id="if-drop">${h(t("Take out of the queue ({n})", { n: queued }))}</button>` : ""}
      </div>
      ${queued ? `<div class="card"><div class="small2">${site === "ebird"
        ? h(t("Waiting: {n} photos. Now open each checklist on eBird, in Chrome or Edge with the Natviu Studio extension, with Studio still open: the extension offers to attach them.", { n: queued }))
          + " " + [...new Set(v.observations.filter((o) => o.sites.ebird.queued).map((o) => o.checklist))].map((c) => `<a href="https://ebird.org/checklist/${encodeURIComponent(c)}/media" target="_blank" rel="noopener">${h(c)}</a>`).join(" · ")
        : h(t("Waiting: {n} photos. Now open the WikiAves upload page, in Chrome or Edge with the Natviu Studio extension, with Studio still open.", { n: queued }))
          + ` <a href="https://www.wikiaves.com.br/registro_enviarmidia.php" target="_blank" rel="noopener">wikiaves.com.br</a>`}</div></div>` : ""}
      <div class="muted small2">${h(t("The photos go out in your name, in public. Check species and place before approving."))} ${h(t("Do not send photos of nests."))}</div>`;
  $("#screen").innerHTML = `<div class="bar2"><div class="crumb">${h(v.path)}</div>
      <button class="b small" type="button" id="if-back">${h(t("Back to the folder"))}</button></div>
    <div class="layout"><main class="main" id="ifmain">
      <div><h1>${h(t("Publish this folder"))}</h1>
        <p class="lead">${h(t("For photos you already chose and edited. Studio reads the date and the GPS inside each JPEG and puts the photos taken close together in one observation: one observation is one animal. Nothing is written in this folder."))}</p>
        ${site === "inat" ? `<p class="lead" style="font-size:15px">${h(t("You do not need to know the species: an observation with no name is identified by the iNaturalist community."))}</p>` : ""}</div>
      ${tabs}${top}
      ${v.more ? `<div class="warn small2">${h(t("This folder has more photos than Studio shows at once: {n} are left out. Send these first, or split the folder.", { n: v.more }))}</div>` : ""}
      ${list}
      ${sendBar}
    </main></div>`;
  $("#foot").innerHTML = `<span>${h(t("{o} observations · {p} photos", { o: v.observations.length, p: v.photos }))}</span><span>${h(t("Species and place names are asked to iNaturalist as you type. The photos only leave your computer when you press Send."))}</span>`;
  bindInatFolder();
}

function bindInatFolder() {
  const I = S.inf, v = I.view, site = I.site || "inat";
  const save = async (body, keep) => {
    const y = scrollY;
    try { I.view = await api("/api/inatfolder/save", Object.assign({ path: I.path }, body)); } catch (e) { fail(e); return; }
    inatFolderPicks();
    drawInatFolder();
    scrollTo(0, y);
    if (keep && $(keep)) $(keep).focus();
  };
  $("#if-back").onclick = () => { location.hash = "#folders"; };
  document.querySelectorAll("[data-if-site]").forEach((el) => (el.onclick = () => {
    I.site = el.dataset.ifSite; inatFolderPicks(); drawInatFolder();
    const again = document.querySelector(`[data-if-site="${I.site}"]`); if (again) again.focus();
  }));
  const inb = $("#if-in");
  if (inb) inb.onclick = async () => {
    const key = $("#if-key").value.trim();
    if (!key) { $("#if-key").focus(); return; }
    try { const r = await api("/api/inat/connect", { key }); toast(t("Connected as {login}.", { login: r.login })); await renderInatFolder(); } catch (e) { fail(e); }
  };
  if ($("#if-out")) $("#if-out").onclick = async () => { try { await api("/api/inat/disconnect", {}); await renderInatFolder(); } catch (e) { fail(e); } };
  document.querySelectorAll("[data-if-pick]").forEach((el) => (el.onchange = () => { I.pick[el.dataset.ifPick] = el.checked; drawInatFolder(); const again = document.querySelector(`[data-if-pick="${CSS.escape(el.dataset.ifPick)}"]`); if (again) again.focus(); }));
  // species: suggestions from iNaturalist while typing; the choice is saved when the field is left
  const found = {};
  document.querySelectorAll("[data-if-sp]").forEach((el) => {
    let timer;
    el.oninput = () => {
      clearTimeout(timer);
      const q = el.value.trim();
      if (q.length < 2) return;
      timer = setTimeout(async () => {
        try {
          const r = await api("/api/inatfolder/taxa?q=" + encodeURIComponent(q));
          const dl = document.getElementById(el.getAttribute("list"));
          if (!dl) return;
          dl.innerHTML = r.results.map((x) => `<option value="${h(x.sci)}" label="${h(x.common ? `${x.common} · ${x.sci}` : x.sci)}"></option>`).join("");
          r.results.forEach((x) => { found[x.sci.toLowerCase()] = x; });
        } catch (e) { /* no suggestions without the internet: the name typed still goes */ }
      }, 300);
    };
    el.onchange = () => {
      const name = el.value.trim(), hit = found[name.toLowerCase()];
      save({ photos: { [el.dataset.ifSp]: { species: name, taxon_id: hit ? hit.id : null, common: hit ? hit.common : "" } } });
    };
  });
  document.querySelectorAll("[data-if-captive]").forEach((el) => (el.onchange = () => save({ photos: { [el.dataset.ifCaptive]: { captive: el.checked } } }, `[data-if-captive="${CSS.escape(el.dataset.ifCaptive)}"]`)));
  document.querySelectorAll("[data-if-check]").forEach((el) => (el.onchange = () => save({ photos: { [el.dataset.ifCheck]: { checklist: el.value } } }, `[data-if-check="${CSS.escape(el.dataset.ifCheck)}"]`)));
  document.querySelectorAll("[data-if-cut]").forEach((el) => (el.onclick = () => save({ photos: { [el.dataset.ifCut]: { cut: "new" } } })));
  document.querySelectorAll("[data-if-join]").forEach((el) => (el.onclick = () => save({ photos: { [el.dataset.ifJoin]: { cut: "join" } } })));
  if ($("#if-check")) $("#if-check").onchange = (e) => {
    if (e.target.value.trim() && !/\bS\d{5,12}\b/.test(e.target.value)) { toast(t("This does not look like an eBird checklist: paste its link, or its code (S and numbers)."), true); return; }
    save({ checklist: e.target.value }, "#if-check");
  };
  // place: a name searched on iNaturalist, or coordinates typed
  const search = async () => {
    const q = $("#if-place-q").value.trim();
    I.q = q;
    const m = q.match(/^\s*(-?\d{1,2}(?:[.,]\d+)?)\s*[,;\s]\s*(-?\d{1,3}(?:[.,]\d+)?)\s*$/);
    if (m) { await save({ place: { name: "", lat: +m[1].replace(",", "."), lon: +m[2].replace(",", "."), accuracy: 100 } }); return; }
    if (q.length < 3) { $("#if-place-q").focus(); return; }
    try { I.places = (await api("/api/inatfolder/places?q=" + encodeURIComponent(q))).results; } catch (e) { fail(e); return; }
    drawInatFolder();
    if ($("#if-place-q")) $("#if-place-q").focus();
  };
  if ($("#if-place-go")) { $("#if-place-go").onclick = search; $("#if-place-q").onkeydown = (e) => { if (e.key === "Enter") search(); }; }
  document.querySelectorAll("[data-if-place]").forEach((el) => (el.onclick = () => { const x = I.places[+el.dataset.ifPlace]; I.places = null; I.q = ""; save({ place: x }); }));
  if ($("#if-place-clear")) $("#if-place-clear").onclick = () => save({ place: null }, "#if-place-q");
  if ($("#if-date")) $("#if-date").onchange = (e) => save({ date: e.target.value }, "#if-date");
  const chosen = () => v.observations.filter((o) => I.pick[o.id] && ifCan(o)).map((o) => o.id);
  if ($("#if-send")) $("#if-send").onclick = async () => {
    const ids = chosen();
    const unnamed = v.observations.filter((o) => ids.includes(o.id) && !o.species).length;
    if (!confirm((ids.length === 1 ? t("Send 1 observation to iNaturalist, as {login}?", { login: v.status.login || "?" }) : t("Send {n} observations to iNaturalist, as {login}?", { n: ids.length, login: v.status.login || "?" }))
        + (unnamed ? "\n" + t("With no species name: {n}. The iNaturalist community will identify them.", { n: unnamed }) : ""))) return;
    try {
      await api("/api/inatfolder/send", { path: I.path, ids });
      await watchJob(async (r) => {
        if (r) toast(r.failed.length ? t("{n} sent; {f} failed: {list}", { n: r.sent, f: r.failed.length, list: r.failed.map((x) => `${x.species} (${x.error})`).join("; ") })
                                     : t("{n} observations sent to iNaturalist.", { n: r.sent }), !!r.failed.length);
      });
      if (screen() === "inat") await renderInatFolder();
    } catch (e) { fail(e); }
  };
  if ($("#if-approve")) $("#if-approve").onclick = async () => {
    try {
      const r = await api("/api/inatfolder/approve", { path: I.path, site, ids: chosen() });
      toast(t("Approved: {n} photos wait for the extension.", { n: r.queued }));
      await renderInatFolder();
    } catch (e) { fail(e); }
  };
  if ($("#if-drop")) $("#if-drop").onclick = async () => {
    try { await api("/api/inatfolder/drop", { path: I.path, site }); await renderInatFolder(); } catch (e) { fail(e); }
  };
  if ($("#if-mark")) $("#if-mark").onclick = async () => {
    const ids = chosen();
    if (!confirm(t("Mark {n} observations as already sent? Studio will not offer them again.", { n: ids.length }))) return;
    try { await api("/api/inatfolder/mark", { path: I.path, ids, site: site === "inat" ? "" : site }); await renderInatFolder(); } catch (e) { fail(e); }
  };
}

// ---------- Develop ----------

const CTRL = () => ({ "light.exposure": t("Exposure"), "light.contrast": t("Contrast"), "light.highlights": t("Highlights"), "light.shadows": t("Shadows"), "light.whites": t("Whites"), "light.blacks": t("Blacks") });
const COLOR = () => ({ "wb.temp": t("Temperature"), "wb.tint": t("Tint"), "color.vibrance": t("Vibrance"), "color.saturation": t("Saturation") });
const DETAIL = () => ({ "detail.sharpenAmount": t("Sharpening"), "effects.clarity": t("Clarity"), "detail.nrLuminance": t("Noise reduction") });
const RNG = { "light.exposure": [-2, 2, 0.05], "light.contrast": [-100, 100, 5], "light.highlights": [-100, 100, 5], "light.shadows": [-100, 100, 5],
  "light.whites": [-100, 100, 5], "light.blacks": [-100, 100, 5], "wb.temp": [-3000, 3000, 100], "wb.tint": [-60, 60, 2],
  "color.vibrance": [-100, 100, 5], "color.saturation": [-100, 100, 5],
  "detail.sharpenAmount": [0, 150, 5], "effects.clarity": [-100, 100, 5], "detail.nrLuminance": [0, 100, 5] };
// Develop panel sections: open or closed as the user left them (kept in this browser).
const DEV_OPEN = { light: true, colour: true, detail: false, crop: true, file: false };
function devOpen(id) {
  try { const v = JSON.parse(localStorage.getItem("devOpen") || "{}"); return id in v ? v[id] : DEV_OPEN[id]; } catch { return DEV_OPEN[id]; }
}
function devSection(id, title, body) {
  return `<details class="devsec" data-sec="${id}" ${devOpen(id) ? "open" : ""}><summary>${h(title)}</summary><div class="devbody">${body}</div></details>`;
}
function bindSections() {
  document.querySelectorAll("details.devsec").forEach((d) => (d.ontoggle = () => {
    let v = {};
    try { v = JSON.parse(localStorage.getItem("devOpen") || "{}"); } catch {}
    v[d.dataset.sec] = d.open;
    localStorage.setItem("devOpen", JSON.stringify(v));
  }));
}

async function renderDevelop() {
  if (!S.sheet) {
    $("#screen").innerHTML = noWork();
    return;
  }
  const L = S.lib, D = S.dev;
  try {
    const r = await api("/api/library");
    L.days = r.days; L.destination = r.destination; L.loose = r.loose;
  } catch (e) { fail(e); return; }
  if (!L.days.length) {
    $("#screen").innerHTML = noPhotos();
    return;
  }
  if (!D.day || !L.days.some((d) => d.day === D.day)) D.day = S.idf.day && L.days.some((d) => d.day === S.idf.day) ? S.idf.day : L.days[0].day;
  await loadDevelop();
}

async function loadDevelop() {
  const D = S.dev;
  try {
    D.view = await api(`/api/develop/${D.day}?min_stars=${D.min}`);
    D.fell = D.noraw = false;
    if (!D.view.photos.length && D.min !== 0) {       // nothing marked (no stars yet, or none high enough): every photo of the day
      const all = await api(`/api/develop/${D.day}?min_stars=0`);
      if (all.photos.length) { D.view = all; D.fell = true; }
      else D.noraw = true;                            // a day of JPEGs only: there is nothing Develop can open
    }
  } catch (e) { fail(e); return; }
  if (D.want) {                                       // asked from the Folders screen: go to that photo
    const i = D.view.photos.findIndex((p) => p.key === D.want || p.key.startsWith(D.want + "-"));
    if (i >= 0) D.sel = i;
    D.want = "";
  }
  if (D.sel >= D.view.photos.length) D.sel = 0;
  D.pv = null;
  drawDevelop();
  if (D.view.engine && D.view.photos.length) renderPhoto();
}

function devPhoto() { return S.dev.view && S.dev.view.photos[S.dev.sel]; }
// The photos ticked on the film strip, to export a few at once (only the ones still listed for the day).
function devPicked() {
  const D = S.dev, ticked = (D.pick || {})[D.day] || {};
  return D.view ? D.view.photos.map((p) => p.key).filter((k) => ticked[k]) : [];
}

function drawDevelop() {
  const L = S.lib, D = S.dev, v = D.view;
  const day = L.days.find((d) => d.day === D.day);
  const engine = v.engine ? "" : `<div class="card"><div class="r">${h(t("LightCraft"))}</div>
      <div class="muted" style="font-size:15px">${h(t("Studio develops the RAW files with LightCraft, a free program. Install its command-line tool and give its location here."))}</div>
      <input class="i" id="lc-path" placeholder="/…/lightcraft-cli" aria-label="${h(t("LightCraft location"))}">
      <input class="i" id="lc-models" placeholder="${h(t("Noise model folder (optional)"))}" aria-label="${h(t("Noise model folder (optional)"))}">
      <div class="btns"><button class="b p" type="button" id="lc-save">${h(t("Save"))}</button></div></div>`;
  const tg = D.targets;
  const side = `<div class="list"><div class="r">${h(daysTitle())}</div>
      ${L.days.map((d) => `<button class="dayitem${d.day === D.day ? " on" : ""}" type="button" data-dday="${d.day}">${h(dayName(d))}</button>`).join("")}
    </div>
    ${engine}
    <div class="card"><div class="r">${h(t("Photos to develop"))}</div>
      <label class="row"><span><input type="radio" name="min" value="5" ${D.min === 5 && !D.fell ? "checked" : ""}> ✓ ${h(t("The photos marked to develop"))}</span></label>
      ${subject() === "birds" ? `<label class="row"><span><input type="radio" name="min" value="4" ${D.min === 4 && !D.fell ? "checked" : ""}> ${h(t("Also the 4 stars"))}</span></label>` : ""}
      <label class="row"><span><input type="radio" name="min" value="0" ${D.min === 0 || D.fell ? "checked" : ""}> ${h(t("All the photos of the day"))}</span></label>
      ${D.fell ? `<div class="muted" style="font-size:14px">${h(v.ran ? t("No photo of this day is marked to develop, so all of them are shown.") : t("This day has no stars yet, so all its photos are shown. Stars are not needed to develop."))}</div>` : ""}
      <div class="muted" style="font-size:14px">${h(subject() === "birds" ? t("Marked automatically: 5★, landscapes with 4★ and the only record of a scene. Mark or unmark any photo in the Library or on the tablet (key D); rejected photos are left out.")
                                                                         : t("Marked automatically: 4★ and 5★ photos. Mark or unmark any photo in the Library or on the tablet (key D); rejected photos are left out."))}
      <div class="muted" style="font-size:14px">${h(t("Only RAW files are developed; photos that are only JPEG are not listed here."))}</div></div>
    </div>
    <div class="card"><div class="r">${h(t("Export"))}</div>
      <label class="row"><span><input type="checkbox" checked disabled> ${h(t("Full size (Edited folder)"))}</span></label>
      ${subject() === "birds" ? `<label class="row"><span><input type="checkbox" data-tg="wikiaves" ${tg.wikiaves ? "checked" : ""}> ${h(t("WikiAves (up to 8 MB)"))}</span></label>
      <label class="row"><span><input type="checkbox" data-tg="ebird" ${tg.ebird ? "checked" : ""}> ${h(t("eBird (2400 px)"))}</span></label>` : ""}
      <label class="row"><span><input type="checkbox" data-tg="custom" ${tg.custom ? "checked" : ""}> ${h(t("Custom"))}</span></label>
      ${tg.custom ? `<div class="grid2"><label class="f">${h(t("Long side (px)"))}<input class="i" type="number" min="400" max="12000" step="100" id="c-side" value="${D.side}"></label>
        <label class="f">${h(t("JPEG quality"))}<input class="i" type="number" min="50" max="100" id="c-q" value="${D.quality}"></label></div>` : ""}
      <div class="btns">
        <button class="b p" type="button" id="exp-day" ${v.engine && v.photos.length ? "" : "disabled"}>${h(t("Export the day ({n})", { n: v.photos.length }))}</button>
        <button class="b" type="button" id="exp-one" ${v.engine && v.photos.length ? "" : "disabled"}>${h(t("Export this photo"))}</button>
        <button class="b" type="button" id="exp-some" ${v.engine && devPicked().length ? "" : "disabled"}>${h(t("Export the chosen ({n})", { n: devPicked().length }))}</button>
        ${devPicked().length ? `<button class="b small" type="button" id="exp-none">${h(t("Clear the choice"))}</button>` : ""}
      </div>
      <div class="muted" style="font-size:14px">${h(t("One photo, a few or the whole day: tick the photos on the strip above the picture to export only those."))}</div>
      <div class="muted" style="font-size:14px">${h(t("About 15 s per photo. A JPEG that is replaced goes to _to_delete."))}</div>
    </div>`;
  let main;
  if (!v.photos.length) main = `<div class="empty">${h(D.min === 0 || D.noraw ? t("This day has no RAW photo to develop.") : t("No photo with these stars on this day."))}</div>`;
  else {
    const p = devPhoto();
    main = `<div class="strip film">${v.photos.map((x, i) => `<span class="minibox"><button class="mini${i === D.sel ? " on" : ""}" type="button" data-dsel="${i}" aria-label="${h(x.key)}">
        <img loading="lazy" src="/api/thumb/${D.day}/${encodeURIComponent(x.key)}" alt="">${x.exported && x.exported.when ? `<span class="done">✓</span>` : ""}</button>
        <input type="checkbox" class="minipick" data-dpick="${h(x.key)}" ${devPicked().includes(x.key) ? "checked" : ""} aria-label="${h(t("Choose {name} to export", { name: x.key }))}"></span>`).join("")}</div>
      <div class="devwrap">
        <div class="devpic"><img id="dev-img" alt="${h(p.file_name)}" src="/api/thumb/${D.day}/${encodeURIComponent(p.key)}?size=l">
          <div id="dev-state" class="devstate">${h(!v.engine ? t("LightCraft was not found. Give its location in Develop.") : subject() === "birds" ? t("Preparing: measuring the light on the bird…") : t("Preparing: measuring the light…"))}</div></div>
        <aside class="devctl" id="dev-ctl"></aside>
      </div>`;
  }
  $("#screen").innerHTML = `<div class="bar2"><div class="crumb">${h(L.destination)} › <b>${h(dayCrumb(day))}</b></div></div>
    <div class="layout"><aside class="lib-side">${side}</aside><main class="main">${main}</main></div>`;
  $("#foot").innerHTML = `<span>${h(t("The RAW files and your .xmp files are never changed. Keys: B before/after, arrows next photo."))}</span>`;
  drawControls();
  bindDevelop();
}

function drawControls() {
  const D = S.dev, p = devPhoto(), el = $("#dev-ctl");
  if (!el || !p) return;
  const pv = D.pv || {};
  const auto = pv.auto || {}, adj = p.adjust || {};
  const wb = pv.wb || {};
  const slider = ([k, label]) => {
    const [lo, hi, st] = RNG[k];
    const d = +(adj[k] || 0);
    const fin = pv.final && k in pv.final ? pv.final[k] : null;
    const sign = (d > 0 ? "+" : "") + d;
    const note = k.startsWith("wb.") ? (k in wb ? t("{v} (camera {a}, yours {d})", { v: fin ?? wb[k], a: wb[k], d: sign }) + (k === "wb.temp" ? " K" : "") : "")
      : fin === null ? (d ? t("yours {d}", { d: sign }) : "") : t("{v} (auto {a}, yours {d})", { v: fin, a: auto[k] ?? 0, d: sign });
    return `<label class="f slider">${h(label)} <span class="muted">${h(note)}</span>
      <input type="range" min="${lo}" max="${hi}" step="${st}" value="${d}" data-ctl="${k}" ${p.respect ? "disabled" : ""}></label>`;
  };
  if (D.cropping) {
    el.innerHTML = `<div class="r">${h(t("Crop"))}</div>
      <div class="muted small">${h(t("Drag on the photo to draw the crop, inside it to move it, or a corner to resize it."))}</div>
      <label class="row"><span><input type="checkbox" id="crop-lock" ${D.cropLock ? "checked" : ""}> ${h(t("Keep the camera's shape"))}</span></label>
      <div class="btns"><button class="b p small" type="button" id="crop-ok">${h(t("Apply the crop"))}</button>
        <button class="b small" type="button" id="crop-cancel">${h(t("Cancel"))}</button></div>
      <div class="btns"><button class="b small" type="button" id="crop-auto">${h(t("Back to the automatic crop"))}</button></div>`;
    bindCrop();
    return;
  }
  el.innerHTML = `<div class="btns"><button class="b small${D.before ? " p" : ""}" type="button" id="dev-ba">${h(D.before ? t("Before (camera)") : t("After"))}</button></div>
    <div class="btns devtools">
      <button class="b small" type="button" id="dev-reset">${h(t("Reset"))}</button>
      <button class="b small" type="button" id="dev-copy">${h(t("Copy settings"))}</button>
      <button class="b small" type="button" id="dev-paste" ${D.clip ? "" : "disabled"}>${h(t("Paste"))}</button>
      <button class="b small" type="button" id="dev-burst">${h(t("Apply to the burst"))}</button>
    </div>
    ${p.respect ? `<div class="muted small">${h(t("This photo has your own .xmp: Studio keeps your light and crop."))}</div>` : ""}
    ${devSection("light", t("Light"), Object.entries(CTRL()).map(slider).join(""))}
    ${devSection("colour", t("Colour"), Object.entries(COLOR()).map(slider).join(""))}
    ${devSection("detail", t("Detail"), Object.entries(DETAIL()).map(slider).join("")
      + `<div class="muted small">${h(t("The export also removes noise by the photo's ISO."))}</div>`)}
    ${devSection("crop", t("Crop"), `<div class="small">${h(p.no_crop ? t("Whole frame.") : pv.user_crop ? t("Your crop.") : (subject() === "birds" ? t("Automatic crop (the bird is never cut).") : t("Automatic crop.")))}</div>
    <div class="btns"><button class="b small" type="button" id="dev-crop" ${p.respect ? "disabled" : ""}>${h(t("Draw the crop"))}</button></div>
    <label class="row"><span><input type="checkbox" id="dev-nocrop" ${p.no_crop ? "checked" : ""} ${p.respect ? "disabled" : ""}> ${h(t("No crop (whole frame)"))}</span></label>`)}
    ${devSection("file", t("File"), `<div class="small">${h(p.file_name)}</div>
    ${p.exported && p.exported.when ? `<div class="small">${h(t("Exported on {when}:", { when: p.exported.when }))}<br>${p.exported.files.map(h).join("<br>")}</div>` : `<div class="small">${h(t("Not exported yet."))}</div>`}`)}`;
  bindSections();
  bindControls();
}

let devTimer;
async function renderPhoto(change) {
  const D = S.dev, p = devPhoto();
  if (!p) return;
  const n = ++D.busy;
  const st = $("#dev-state");
  if (st) { st.hidden = false; st.textContent = p.prepared ? t("Rendering…") : subject() === "birds" ? t("Preparing: measuring the light on the bird…") : t("Preparing: measuring the light…"); }
  try {
    const r = await api(`/api/develop/${D.day}/${encodeURIComponent(p.key)}/preview`, change || {});
    if (n !== D.busy || devPhoto() !== p) return;        // an older request: a newer one is coming
    if (!$("#dev-img")) return;                          // the user moved to another tab meanwhile
    D.pv = r; p.prepared = true; p.adjust = r.adjust; p.no_crop = r.no_crop; p.respect = r.respect;
    p.crop = r.crop; p.user_crop = r.user_crop;
    D.after = r.url;
    if (!D.before && !D.cropping) $("#dev-img").src = r.url;
    if (st) st.hidden = true;
    drawControls();
  } catch (e) { if (st) st.hidden = true; fail(e); }
}

function changeAdjust() {
  const D = S.dev, p = devPhoto();
  const adj = {};
  document.querySelectorAll("[data-ctl]").forEach((el) => { if (+el.value) adj[el.dataset.ctl] = +el.value; });
  p.adjust = adj;
  clearTimeout(devTimer);
  devTimer = setTimeout(() => renderPhoto({ adjust: adj }), 450);
}

function toggleBefore() {
  const D = S.dev, p = devPhoto();
  if (!p || D.cropping) return;
  D.before = !D.before;
  $("#dev-img").src = D.before || !D.after ? `/api/thumb/${D.day}/${encodeURIComponent(p.key)}?size=l` : D.after;
  const b = $("#dev-ba");
  if (b) { b.textContent = D.before ? t("Before (camera)") : t("After"); b.classList.toggle("p", D.before); }
}

function bindControls() {
  const D = S.dev, p = devPhoto();
  document.querySelectorAll("[data-ctl]").forEach((el) => (el.oninput = changeAdjust));
  $("#dev-ba").onclick = toggleBefore;
  $("#dev-nocrop").onchange = (e) => renderPhoto({ no_crop: e.target.checked });
  $("#dev-reset").onclick = () => renderPhoto({ adjust: {}, no_crop: false, crop: null });
  $("#dev-crop").onclick = startCrop;
  $("#dev-copy").onclick = () => { D.clip = { adjust: { ...(p.adjust || {}) }, no_crop: !!p.no_crop }; toast(t("Settings copied.")); drawControls(); };
  $("#dev-paste").onclick = () => D.clip && renderPhoto({ adjust: D.clip.adjust, no_crop: D.clip.no_crop });
  $("#dev-burst").onclick = async () => {
    try {
      const r = await api(`/api/develop/${D.day}/copy`, { from: p.key, to: "burst" });
      toast(r.copied ? t("Settings applied to {n} photos of the burst.", { n: r.copied }) : t("This burst has only this photo."));
      const keep = D.sel; await loadDevelop(); D.sel = keep;
    } catch (e) { fail(e); }
  };
}

window.addEventListener("resize", () => drawCropBox());

// ---------- crop drawn by hand: on the whole frame (the camera's preview), in fractions of it ----------

function startCrop() {
  const D = S.dev, p = devPhoto(), pv = D.pv || {};
  if (!p) return;
  D.cropping = true;
  if (D.cropLock === undefined) D.cropLock = true;
  D.box = (pv.user_crop || pv.crop || p.user_crop || p.crop || [0, 0, 1, 1]).slice();
  const img = $("#dev-img");
  img.onload = () => drawCropBox();
  img.src = `/api/thumb/${D.day}/${encodeURIComponent(p.key)}?size=l`;
  drawControls();
  if (img.complete) drawCropBox();
}

function stopCrop() {
  const D = S.dev;
  D.cropping = false;
  const layer = $("#crop-layer");
  if (layer) {
    const host = layer.parentElement;
    host.onpointerdown = host.onpointermove = host.onpointerup = null;
    host.classList.remove("cropping");
    layer.remove();
  }
  const img = $("#dev-img");
  if (img) { img.onload = null; if (D.after && !D.before) img.src = D.after; }
}

/** Where the picture really is inside the <img> box (object-fit: contain), relative to .devpic. */
function picRect() {
  const img = $("#dev-img"), host = img.parentElement.getBoundingClientRect(), r = img.getBoundingClientRect();
  const s = Math.min(r.width / img.naturalWidth, r.height / img.naturalHeight);
  const w = img.naturalWidth * s, hh = img.naturalHeight * s;
  return { x: r.left - host.left + (r.width - w) / 2, y: r.top - host.top + (r.height - hh) / 2, w, h: hh };
}

function drawCropBox() {
  const D = S.dev, img = $("#dev-img");
  if (!D.cropping || !img || !img.naturalWidth) return;
  let layer = $("#crop-layer");
  if (!layer) {
    layer = document.createElement("div");
    layer.id = "crop-layer";
    layer.className = "croplayer";
    layer.innerHTML = `<div class="cropbox"><i></i><i></i><i></i><i></i></div>`;
    img.parentElement.appendChild(layer);
    img.parentElement.classList.add("cropping");
    bindCropDrag(img.parentElement, layer);
  }
  const R = picRect(), [l, tp, r, b] = D.box;
  Object.assign(layer.style, { left: `${R.x}px`, top: `${R.y}px`, width: `${R.w}px`, height: `${R.h}px` });
  Object.assign(layer.firstChild.style, { left: `${l * 100}%`, top: `${tp * 100}%`, width: `${(r - l) * 100}%`, height: `${(b - tp) * 100}%` });
}

/** Listens on the whole photo panel, so a corner on the frame's edge is easy to grab. */
function bindCropDrag(host, layer) {
  const D = S.dev;
  let start = null;
  const at = (e) => {
    const r = layer.getBoundingClientRect();
    return [Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), Math.min(1, Math.max(0, (e.clientY - r.top) / r.height))];
  };
  host.onpointerdown = (e) => {
    e.preventDefault();
    host.setPointerCapture(e.pointerId);
    const [x, y] = at(e), [l, tp, r, b] = D.box;
    const near = 0.04, corner = [[l, tp, r, b], [r, tp, l, b], [l, b, r, tp], [r, b, l, tp]]
      .find(([cx, cy]) => Math.abs(x - cx) < near && Math.abs(y - cy) < near);
    if (corner) start = { x: corner[2], y: corner[3], box: D.box.slice(), move: false };   // resize from the opposite corner
    else start = { x, y, box: D.box.slice(), move: (r - l) * (b - tp) < 0.95 && x > l && x < r && y > tp && y < b };   // a box filling the frame is drawn over
  };
  host.onpointermove = (e) => {
    if (!start) return;
    const [x, y] = at(e);
    if (start.move) {                                  // move the box, inside the frame
      const [l, tp, r, b] = start.box, w = r - l, hh = b - tp;
      const nl = Math.min(1 - w, Math.max(0, l + x - start.x)), nt = Math.min(1 - hh, Math.max(0, tp + y - start.y));
      D.box = [nl, nt, nl + w, nt + hh];
    } else {                                           // draw a new box from the first point
      let w = Math.abs(x - start.x), hh = Math.abs(y - start.y);
      if (D.cropLock) {                                // same share of width and height = the camera's shape
        const side = Math.max(w, hh);
        const room = Math.min(x >= start.x ? 1 - start.x : start.x, y >= start.y ? 1 - start.y : start.y);
        w = hh = Math.min(side, room);
      }
      const l = x >= start.x ? start.x : start.x - w, tp = y >= start.y ? start.y : start.y - hh;
      D.box = [l, tp, l + w, tp + hh];
    }
    drawCropBox();
  };
  host.onpointerup = () => { start = null; };
}

function bindCrop() {
  const D = S.dev;
  $("#crop-lock").onchange = (e) => {
    D.cropLock = e.target.checked;
    if (D.cropLock) {                                  // make the current box the camera's shape, around its centre
      const [l, tp, r, b] = D.box, side = Math.min(r - l, b - tp), cx = (l + r) / 2, cy = (tp + b) / 2;
      D.box = [cx - side / 2, cy - side / 2, cx + side / 2, cy + side / 2];
      drawCropBox();
    }
  };
  $("#crop-cancel").onclick = () => { stopCrop(); drawControls(); };
  $("#crop-auto").onclick = () => { stopCrop(); renderPhoto({ crop: null }); };
  $("#crop-ok").onclick = () => {
    const [l, tp, r, b] = D.box;
    if (r - l < 0.05 || b - tp < 0.05) { toast(t("The crop is too small."), true); return; }
    stopCrop();
    renderPhoto({ crop: D.box.map((v) => Math.round(v * 10000) / 10000) });
  };
}

function devSelect(i) {
  const D = S.dev;
  D.cropping = false;
  if (!D.view || !D.view.photos.length) return;
  D.sel = Math.min(Math.max(i, 0), D.view.photos.length - 1);
  D.pv = null; D.after = null; D.before = false;
  drawDevelop();
  renderPhoto();
}

async function exportKeys(keys) {
  const D = S.dev;
  const targets = { ...D.targets };
  if (targets.custom) targets.custom = { long_side: +D.side, quality: +D.quality };
  if (subject() !== "birds") { delete targets.wikiaves; delete targets.ebird; }     // sites for bird photos only
  try {
    await api(`/api/develop/${D.day}/export`, { keys, targets });
    await watchJob(async (r) => {
      toast(t("JPEGs exported: {n}.", { n: r.done }) + (r.failed.length ? " " + t("Failed: {n} (see the terminal).", { n: r.failed.length }) : ""), !!r.failed.length);
      if (r.failed.length) console.warn(r.failed);
      const keep = D.sel; await loadDevelop(); D.sel = keep;
    });
  } catch (e) { fail(e); }
}

function bindDevelop() {
  const D = S.dev;
  document.querySelectorAll("[data-dday]").forEach((el) => (el.onclick = () => { D.day = el.dataset.dday; D.sel = 0; loadDevelop(); }));
  document.querySelectorAll("input[name=min]").forEach((el) => (el.onchange = () => { D.min = +el.value; D.sel = 0; loadDevelop(); }));
  document.querySelectorAll("[data-tg]").forEach((el) => (el.onchange = () => {
    D.targets[el.dataset.tg] = el.checked;
    drawDevelop();                                   // keeps the rendered photo on screen
    if (D.after && !D.before) $("#dev-img").src = D.after;
    if (D.pv && $("#dev-state")) $("#dev-state").hidden = true;
  }));
  const cs = $("#c-side"); if (cs) cs.onchange = (e) => (D.side = +e.target.value);
  const cq = $("#c-q"); if (cq) cq.onchange = (e) => (D.quality = +e.target.value);
  document.querySelectorAll("[data-dsel]").forEach((el) => (el.onclick = () => devSelect(+el.dataset.dsel)));
  const save = $("#lc-save");
  if (save) save.onclick = async () => {
    try { await api("/api/develop/engine", { path: $("#lc-path").value, noise_models: $("#lc-models").value }); await loadDevelop(); }
    catch (e) { fail(e); }
  };
  const ed = $("#exp-day");
  if (ed) ed.onclick = () => {
    if (confirm(t("Develop and export {n} photos? It takes about 15 s per photo.", { n: D.view.photos.length }))) exportKeys(D.view.photos.map((p) => p.key));
  };
  const eo = $("#exp-one");
  if (eo) eo.onclick = () => devPhoto() && exportKeys([devPhoto().key]);
  document.querySelectorAll("[data-dpick]").forEach((el) => (el.onchange = () => {
    D.pick = D.pick || {};
    (D.pick[D.day] = D.pick[D.day] || {})[el.dataset.dpick] = el.checked;
    const n = devPicked().length, some = $("#exp-some");     // no redraw: the picture and its sliders stay as they are
    if (some) { some.disabled = !(D.view.engine && n); some.textContent = t("Export the chosen ({n})", { n }); }
    if (!!n !== !!$("#exp-none")) { drawDevelop(); const again = document.querySelector(`[data-dpick="${CSS.escape(el.dataset.dpick)}"]`); if (again) again.focus(); }
  }));
  const es = $("#exp-some");
  if (es) es.onclick = () => {
    const keys = devPicked();
    if (keys.length && confirm(t("Develop and export {n} photos? It takes about 15 s per photo.", { n: keys.length }))) exportKeys(keys);
  };
  if ($("#exp-none")) $("#exp-none").onclick = () => { if (D.pick) D.pick[D.day] = {}; drawDevelop(); };
}

document.addEventListener("keydown", (e) => {
  if (screen() !== "develop" || !S.dev.view) return;
  if (e.target.closest("input, select, textarea") || e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.key === "ArrowRight") { devSelect(S.dev.sel + 1); e.preventDefault(); }
  else if (e.key === "ArrowLeft") { devSelect(S.dev.sel - 1); e.preventDefault(); }
  else if (e.key === "b" || e.key === "B") toggleBefore();
});

// ---------- eBird checklists from the photos (the server side is checklists.py) ----------

async function renderChecklists() {
  if (!S.sheet) {
    $("#screen").innerHTML = noWork();
    return;
  }
  const L = S.lib, C = S.chk;
  try {
    const r = await api("/api/library");
    L.days = r.days; L.destination = r.destination; L.loose = r.loose;
  } catch (e) { fail(e); return; }
  if (!L.days.length) {
    $("#screen").innerHTML = noPhotos();
    return;
  }
  if (!C.day || !L.days.some((d) => d.day === C.day)) C.day = S.idf.day && L.days.some((d) => d.day === S.idf.day) ? S.idf.day : L.days[0].day;
  await loadChecklists();
}

async function loadChecklists() {
  const C = S.chk;
  try { C.view = await api(`/api/checklists/${C.day}`); } catch (e) { fail(e); return; }
  C.pick = {};
  (C.view.outings || []).forEach((o) => { C.pick[o.id] = o.species.length > 0 && !o.built; });
  C.built = null;
  drawChecklists();
}

function spList(list) {
  return list.map((s) => `<div class="row"><span>${h(s.name)} ${s.confirmed ? "" : `<span class="tag">${h(t("suggested"))}</span>`}</span><span class="muted">${h(s.photos === 1 ? t("1 photo") : t("{n} photos", { n: s.photos }))} · ${h(t("count {n}", { n: s.count }))}</span></div>`).join("");
}

function drawChecklists() {
  const L = S.lib, C = S.chk, v = C.view;
  const day = L.days.find((d) => d.day === C.day);
  const side = `<div class="list"><div class="r">${h(daysTitle())}</div>
      ${L.days.map((d) => `<button class="dayitem${d.day === C.day ? " on" : ""}" type="button" data-cday="${d.day}">${h(dayName(d))}</button>`).join("")}
    </div>
    <div class="card"><div class="r">${h(t("Your eBird data"))}</div>
      <div class="path small">${h(v.ebird_csv || t("No file yet."))}</div>
      <div class="btns">
        ${v.ebird_csv ? `<button class="b small" type="button" id="eb-again">${h(t("Read again"))}</button>` : ""}
        <button class="b small" type="button" id="eb-pick">${h(t("Choose the file"))}</button>
      </div>
      <div class="muted small2">${t("Download it on eBird: {link}. After importing new checklists there, download it again and read it here.", { link: `<a href="https://ebird.org/downloadMyData" target="_blank" rel="noopener">${h(t("My eBird › Download my data"))}</a>` })}</div>
    </div>`;
  let main;
  if (!v.ran) {
    main = `<div class="empty">${h(t("Identify this day first."))} <a href="#identify">${h(t("Identify"))}</a></div>`;
  } else {
    const mine = v.checklists.map((c) => `<div class="card">
        <div class="l1"><span class="r">${h(c.time)} · ${h(c.place)}</span><a class="small" href="https://ebird.org/checklist/${encodeURIComponent(c.subId)}" target="_blank" rel="noopener">${h(c.subId)}</a></div>
        <div class="muted small2">${h(t("{d} min · {s} species on the checklist · {n} photos with a bird inside its time", { d: c.duration, s: c.species_count, n: c.photos }))}</div>
        ${c.missing.length
          ? `<div>${h(t("Photographed but not on this checklist:"))}</div>${spList(c.missing)}
             <div class="btns"><a class="b small" href="https://ebird.org/checklist/${encodeURIComponent(c.subId)}" target="_blank" rel="noopener">${h(t("Open the checklist on eBird to add them"))}</a></div>`
          : `<div class="muted small2">${h(t("Every species you photographed is on it."))}</div>`}
        ${c.pending ? `<div class="warn small2">${h(t("{n} photos have the species pending and were not compared. Confirm them in Identify.", { n: c.pending }))}</div>` : ""}
      </div>`).join("") || `<div class="muted">${h(t("No eBird checklist of yours on this day."))}</div>`;
    const outs = v.outings.map((o) => `<div class="card${C.pick[o.id] ? " picked" : ""}">
        <label class="l1"><span><input type="checkbox" data-out="${h(o.id)}" ${C.pick[o.id] ? "checked" : ""} ${o.species.length ? "" : "disabled"}>
          <b>${h(o.start)}–${h(o.end)}</b> · ${h(pretty(o.place))}</span><span class="muted small2">${h(o.photos === 1 ? t("1 photo") : t("{n} photos", { n: o.photos }))}</span></label>
        ${spList(o.species) || `<div class="muted small2">${h(t("No species named yet."))}</div>`}
        ${o.pending ? `<div class="warn small2">${h(t("{n} photos have the species pending and stay out. Confirm them in Identify.", { n: o.pending }))}</div>` : ""}
        <div class="muted small2">${h(o.lat !== null ? t("Place: {name} (coordinates from {source}).", { name: o.location, source: o.location_source === "gps" ? t("the photos' GPS") : t("your eBird hotspot") }) : t("Place: {name}. eBird will ask you to choose it on the map.", { name: o.location }))}</div>
        ${o.built ? `<div class="small">${h(t("File already built: {when}", { when: o.built }))}</div>` : ""}
      </div>`).join("");
    const n = Object.values(C.pick).filter(Boolean).length;
    main = `<div><div class="r">${h(t("eBird checklists"))}</div><h2>${h(t("Your checklists and your photos"))}</h2>
        <p class="lead">${h(t("{a} of {b} photos with a bird are inside one of your checklists.", { a: v.covered, b: v.with_bird }))}</p></div>
      <h3>${h(t("Your checklists of the day"))}</h3><div class="scenes">${mine}</div>
      <h3>${h(t("Photos with no checklist"))}</h3>
      ${v.outings.length ? `<div class="muted small2">${h(t("Each group of photos can become a new checklist (protocol Incidental: only the species photographed, not a complete count)."))}</div>
        <div class="scenes">${outs}</div>
        <div class="btns"><button class="b p" type="button" id="eb-build" ${n ? "" : "disabled"}>${h(n === 1 ? t("Build the eBird file (1 checklist)") : t("Build the eBird file ({n} checklists)", { n }))}</button></div>`
        : `<div class="muted">${h(t("Every photo with a bird is inside one of your checklists."))}</div>`}
      ${C.built ? `<div class="card names">
        <div class="r">${h(t("eBird file ready"))}</div>
        <div><a href="/api/checklists/${C.day}/file/${encodeURIComponent(C.built.name)}" download>${h(C.built.name)}</a> · ${h(t("Checklists: {n}. Species lines: {r}.", { n: C.built.checklists, r: C.built.rows }))}</div>
        <div class="path small">${h(C.built.file)}</div>
        <ol class="steps">
          <li>${t("On eBird, open {link}.", { link: `<a href="https://ebird.org/import/upload.form" target="_blank" rel="noopener">${h(t("Submit › Import data"))}</a>` })}</li>
          <li>${h(t("Choose “eBird Record Format” and the file above."))}</li>
          <li>${h(t("eBird asks you to confirm the place and any species it does not know. Click “Apply fixes”."))}</li>
          <li>${h(t("Then download your eBird data again and click “Read again”: these photos will show inside the new checklists."))}</li>
        </ol></div>` : ""}`;
  }
  $("#screen").innerHTML = `<div class="bar2"><div class="crumb">${h(L.destination)} › <b>${h(dayCrumb(day))}</b></div></div>
    <div class="layout"><aside class="lib-side">${side}</aside><main class="main">${main}</main></div>`;
  $("#foot").innerHTML = `<span>${h(t("Studio never sends anything to eBird. You upload the file yourself, and eBird shows everything before saving."))}</span>`;
  document.querySelectorAll("[data-cday]").forEach((el) => (el.onclick = () => { C.day = el.dataset.cday; loadChecklists(); }));
  document.querySelectorAll("[data-out]").forEach((el) => (el.onchange = () => { C.pick[el.dataset.out] = el.checked; drawChecklists(); }));
  const refresh = async (csv) => {
    try { await api("/api/checklists/refresh", { csv }); apply(await api("/api/state")); toast(t("Your eBird data was read again.")); await loadChecklists(); } catch (e) { fail(e); }
  };
  if ($("#eb-again")) $("#eb-again").onclick = () => refresh("");
  $("#eb-pick").onclick = async () => {
    try { const r = await api("/api/pick", { kind: "file" }); if (r.path) await refresh(r.path); } catch (e) { fail(e); }
  };
  const b = $("#eb-build");
  if (b) b.onclick = async () => {
    try {
      C.built = await api(`/api/checklists/${C.day}/build`, { outings: Object.keys(C.pick).filter((k) => C.pick[k]) });
      const keep = C.built;
      await loadChecklists();
      C.built = keep;
      drawChecklists();
    } catch (e) { fail(e); }
  };
}

// ---------- review from a tablet or phone (the server side is tablet.py) ----------

function drawTablet() {
  const T = S.tab, x = T.info || {};
  const el = $("#tabpanel");
  el.hidden = !T.open;
  if (!T.open) return;
  const devs = (x.devices || []).map((d) => d || t("device")).join(", ");
  el.innerHTML = `<div class="card tabcard" role="dialog" aria-modal="true" aria-labelledby="tabtitle">
    <div class="r">${h(t("Review from a tablet or phone"))}</div>
    <h2 id="tabtitle">${h(x.on ? t("Open this on the tablet") : t("Review the day from the sofa"))}</h2>
    ${x.on ? `
      <div class="tabopen">
        ${x.qr ? `<div class="qr">${x.qr}</div>` : ""}
        <div class="tabtext">
          <div class="muted">${h(t("Scan the QR code with the tablet camera, or type this address in its browser:"))}</div>
          <div class="tabaddr">${h(x.url)}</div>
          <div class="muted">${h(t("Code"))}</div>
          <div class="tabcode">${h(x.code)}</div>
          <div class="${x.devices.length ? "" : "muted"}">${h(x.devices.length ? t("Devices connected: {list}", { list: devs }) : t("No device connected yet."))}</div>
          ${x.locked ? `<div class="warn">${h(t("Too many wrong codes were typed. Give a new code to enter again."))}</div>` : ""}
        </div>
      </div>
      ${firewallNote(x)}
      <div class="muted small2">${h(t("The tablet must be on the same Wi-Fi as this computer. Use it on your home Wi-Fi, not on a public one. If the computer asks whether Python may accept incoming connections, choose Allow."))}</div>
      <div class="btns">
        <button class="b" type="button" id="tab-code">${h(t("New code"))}</button>
        <button class="b" type="button" id="tab-off">${h(t("Turn off"))}</button>
        <button class="b p" type="button" id="tab-close">${h(t("Close"))}</button>
      </div>` : `
      <p class="lead">${h(subject() === "birds" ? t("Give stars, confirm the species and approve the day from a tablet or phone. Only the review: nothing is moved or exported from there. What you mark there shows up here.")
                                    : t("Give stars and approve the day from a tablet or phone. Only the review: nothing is moved or exported from there. What you mark there shows up here."))}</p>
      <div class="btns">
        <button class="b p" type="button" id="tab-on">${h(t("Turn on"))}</button>
        <button class="b" type="button" id="tab-close">${h(t("Close"))}</button>
      </div>`}
  </div>`;
  const act = async (body) => {
    try { T.info = await api("/api/tablet", body); T.on = T.info.on; frame(); drawTablet(); } catch (e) { fail(e); }
  };
  $("#tab-close").onclick = () => { T.open = false; drawTablet(); $("#tablet").focus(); };
  if ($("#tab-on")) $("#tab-on").onclick = () => act({ on: true });
  if ($("#tab-off")) $("#tab-off").onclick = () => act({ on: false });
  if ($("#tab-code")) $("#tab-code").onclick = () => act({ new_code: true });
  if ($("#tab-fw")) $("#tab-fw").onclick = () => act({ fix_firewall: true });
}

// Windows Firewall (firewall.py): blocked for this program, or a network Windows calls "Public".
function firewallNote(x) {
  const fw = x.firewall || {};
  if (x.fixing) return `<div class="fwnote">${h(t("Windows is asking for permission. Choose Yes in its window."))}</div>`;
  if (fw.state === "blocked") return `<div class="fwnote warn">
      <b>${h(t("Windows Firewall is blocking the tablet."))}</b>
      ${h(t("Once someone chose Cancel when Windows asked about this program. Studio can ask Windows to let the tablet in, on private networks only (home Wi-Fi)."))}
      <div class="btns"><button class="b p small" type="button" id="tab-fw">${h(t("Let the tablet in"))}</button></div></div>`;
  if (fw.state === "public") return `<div class="fwnote warn">
      <b>${h(t("Windows treats this Wi-Fi as a public network, and blocks the tablet there."))}</b>
      ${h(t("If it is your home Wi-Fi: open Settings › Network and internet › Wi-Fi › this network, and choose Private network. Then turn the tablet off and on here."))}</div>`;
  return "";
}

$("#tablet").onclick = async () => {
  try { S.tab.info = await api("/api/tablet"); S.tab.on = S.tab.info.on; } catch (e) { fail(e); return; }
  S.tab.open = true;
  drawTablet();
};
$("#tabpanel").onclick = (e) => { if (e.target.id === "tabpanel") { S.tab.open = false; drawTablet(); } };
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && S.tab.open) { S.tab.open = false; drawTablet(); } });

let tabTimer = null;
function tabletWatch() {
  // Every 3 s: is the tablet on, and did it change something? Then show it here.
  if (tabTimer) return;
  tabTimer = setInterval(async () => {
    let x;
    try { x = await api("/api/tablet"); } catch (e) { return; }
    const before = S.tab.changes;
    S.tab.info = x; S.tab.changes = x.changes;
    if (S.tab.open) drawTablet();
    if (x.on !== S.tab.on) { S.tab.on = x.on; frame(); }
    if (!x.on || before === null || before === x.changes) return;
    if (document.activeElement && document.activeElement.closest("input, select, textarea")) return;
    if (screen() === "library" && S.lib.day) {
      const p = visible()[S.lib.sel];
      S.lib.want = p ? p.key : "";
      await loadDay();
    } else if (screen() === "identify" && S.idf.day) await loadIdentify();
    else return;
    toast(t("Changes from the tablet are here."));
  }, 3000);
}

// ---------- Publish on eBird and WikiAves (the server side is publish.py; the browser extension sends) ----------

async function renderPublish() {
  if (!S.sheet) {
    $("#screen").innerHTML = noWork();
    return;
  }
  const L = S.lib, P = S.pub;
  try {
    const r = await api("/api/library");
    L.days = r.days; L.destination = r.destination; L.loose = r.loose;
  } catch (e) { fail(e); return; }
  if (!L.days.length) {
    $("#screen").innerHTML = noPhotos();
    return;
  }
  if (!P.day || !L.days.some((d) => d.day === P.day)) P.day = S.chk.day && L.days.some((d) => d.day === S.chk.day) ? S.chk.day : L.days[0].day;
  await loadPublish();
}

async function loadPublish() {
  const P = S.pub;
  try { P.view = await api(`/api/publish/${P.day}`); } catch (e) { fail(e); return; }
  const queued = new Set(P.view.queue.map((i) => i.id));
  P.pick = { ebird: {}, wikiaves: {} };
  P.view.ebird.forEach((c) => c.photos.forEach((x) => { P.pick.ebird[x.key] = !x.sent && !queued.has(`ebird:${P.day}:${x.key}`); }));
  P.view.wikiaves.forEach((x) => { P.pick.wikiaves[x.key] = !x.sent && !queued.has(`wikiaves:${P.day}:${x.key}`); });
  try { P.inat = await api(`/api/inat/${P.day}`); } catch (e) { P.inat = null; }
  P.ipick = {};
  if (P.inat) P.inat.observations.forEach((o) => { P.ipick[o.id] = !o.sent; });
  drawPublish();
}

function drawPublish() {
  const L = S.lib, P = S.pub, v = P.view;
  const day = L.days.find((d) => d.day === P.day);
  const queued = new Set(v.queue.map((i) => i.id));
  const why = {
    not_confirmed: t("species not confirmed"), not_bird: t("not a bird"), captive: t("captive birds"),
    not_exported: t("not developed yet"), ebird_no_checklist: t("eBird: no checklist at that time"),
    ebird_species_not_on_checklist: t("eBird: species not on the checklist"),
    inat_no_place: t("iNaturalist: no place (no GPS and no checklist)"),
  };
  const skipped = Object.entries(v.skipped || {}).map(([k, n]) => `${h(why[k] || k)}: ${n}`).join(" · ");
  const photo = (site, x) => {
    const q = queued.has(`${site}:${P.day}:${x.key}`);
    return `<label class="pubph${x.sent || q ? " done" : ""}">
      <img src="/api/thumb/${P.day}/${encodeURIComponent(x.key)}" alt="" loading="lazy">
      <span><input type="checkbox" data-pub="${site}" data-key="${h(x.key)}" ${P.pick[site][x.key] ? "checked" : ""} ${x.sent || q ? "disabled" : ""}>
      <b>${h(x.species)}</b></span>
      <span class="muted small2">${h(x.key)} · ${h(x.time)} · ${"★".repeat(x.stars || 0)}</span>
      ${x.sent ? `<span class="tag ok">${h(t("sent"))}</span>` : q ? `<span class="tag">${h(t("waiting for the extension"))}</span>` : ""}
    </label>`;
  };
  const n = (site) => Object.values(P.pick[site]).filter(Boolean).length;
  const wt = v.wikiaves_today || { sent: 0, waiting: 0, left: v.per_day };
  const side = `<div class="list"><div class="r">${h(daysTitle())}</div>
      ${L.days.map((d) => `<button class="dayitem${d.day === P.day ? " on" : ""}" type="button" data-pday="${d.day}">${h(dayName(d))}</button>`).join("")}
    </div>
    <div class="card"><div class="r">${h(t("Captive birds"))}</div>
      <div class="muted small2">${h(t("Zoos, parks with captive birds, breeders: nothing from these places is published. WikiAves can expel an account for photos of captive birds."))}</div>
      ${v.places.map((p) => `<label class="row"><span><input type="checkbox" data-captive="${h(p.place)}" ${p.captive ? "checked" : ""}> ${h(pretty(p.place))}</span></label>`).join("")
        || `<div class="muted small2">${h(t("No place in the itinerary for this day."))}</div>`}
    </div>
    <div class="card"><div class="r">${h(t("Browser extension"))}</div>
      <div class="muted small2">${h(t("Studio never logs in to eBird or WikiAves. The Natviu Studio extension works in your own browser, where you are logged in, and only with the photos you approved here."))}</div>
      <div class="muted small2">${h(t("Install it once: Chrome or Edge › Extensions › Developer mode › Load unpacked › the “extension” folder of Natviu Studio."))}</div>
    </div>`;
  const ebird = v.ebird.map((c) => `<div class="card">
      <div class="l1"><span class="r">${h(c.time)} · ${h(c.place)}</span><a class="small" href="${h(c.url)}" target="_blank" rel="noopener">${h(c.subId)}</a></div>
      ${c.photos.length ? `<div class="pubgrid">${c.photos.map((x) => photo("ebird", x)).join("")}</div>` : ""}
      ${c.missing.length ? `<div class="warn small2">${h(t("Not on this checklist, so not attached: {list}. Add them on eBird first (eBird checklists tab).", { list: c.missing.join(", ") }))}</div>` : ""}
    </div>`).join("") || `<div class="muted">${h(t("No photo of this day fits one of your eBird checklists."))}</div>`;
  const wa = v.wikiaves_country
    ? (v.wikiaves.length ? `<div class="pubgrid">${v.wikiaves.map((x) => photo("wikiaves", x)).join("")}</div>`
      : `<div class="muted">${h(t("No photo of this day can go to WikiAves."))}</div>`)
    : `<div class="muted">${h(t("WikiAves is for birds of Brazil."))}</div>`;
  const qe = v.queue.filter((i) => i.site === "ebird"), qw = v.queue.filter((i) => i.site === "wikiaves");
  const lists = [...new Set(qe.map((i) => i.target))];
  const queue = v.queue.length ? `<div class="card names"><div class="r">${h(t("Approved, waiting for the extension"))}</div>
      ${qe.length ? `<div>${h(t("eBird: {n} photos.", { n: qe.length }))} ${t("Open each checklist and click “Attach” in the Natviu Studio box: {links}", { links: lists.map((l) => `<a href="https://ebird.org/checklist/${encodeURIComponent(l)}/media" target="_blank" rel="noopener">${h(l)}</a>`).join(", ") })}</div>` : ""}
      ${qw.length ? `<div>${h(t("WikiAves: {n} photos.", { n: qw.length }))} ${t("Open {link}: the extension fills in the files; you tick the terms and click “Enviar Arquivos”.", { link: `<a href="https://www.wikiaves.com.br/registro_indicarlocal.php" target="_blank" rel="noopener">${h(t("WikiAves › Send"))}</a>` })}</div>` : ""}
      <div class="btns"><button class="b small" type="button" id="pub-drop">${h(t("Take them out of the queue"))}</button></div>
    </div>` : "";
  const main = `<div><div class="r">${h(t("Publish"))}</div><h2>${h(t("Your photos on eBird, WikiAves and iNaturalist"))}</h2>
      <p class="lead">${h(t("Only 5★ photos, developed, with the species you confirmed. Nothing goes out without your OK, and nothing goes twice."))}</p>
      ${skipped ? `<div class="muted small2">${h(t("Left out:"))} ${skipped}</div>` : ""}</div>
    ${queue}
    <h3>eBird</h3>
    <div class="muted small2">${h(t("Each photo goes to the checklist whose time covers it, at most 2 per species."))}</div>
    <div class="scenes">${ebird}</div>
    <div class="btns">
      <button class="b p" type="button" data-approve="ebird" ${n("ebird") ? "" : "disabled"}>${h(t("Approve for eBird ({n} photos)", { n: n("ebird") }))}</button>
      <button class="b small" type="button" data-mark="ebird" ${n("ebird") ? "" : "disabled"}>${h(t("I already sent these"))}</button>
    </div>
    <h3>WikiAves</h3>
    <div class="muted small2">${h(t("The best 2 of each species of the day, {u} per upload.", { u: v.per_upload }))}</div>
    ${v.wikiaves_country ? `<div class="row small2"><label>${h(t("Your WikiAves limit (photos a day):"))}
      <input class="i" type="number" min="1" max="1000" id="wa-limit" value="${v.per_day}" style="width:90px"></label></div>
      <div class="small2">${h(t("Today: {sent} sent, {waiting} waiting for the extension, {left} left.", wt))}</div>
      ${wt.left === 0 ? `<div class="warn small2">${h(t("WikiAves limit reached for today. Come back tomorrow."))}</div>`
        : n("wikiaves") > wt.left ? `<div class="warn small2">${h(t("Only {left} more today: the first {left} ticked go to the queue, the others wait for tomorrow.", wt))}</div>` : ""}` : ""}
    ${wa}
    ${v.wikiaves_country ? `<div class="btns">
      <button class="b p" type="button" data-approve="wikiaves" ${n("wikiaves") && wt.left ? "" : "disabled"}>${h(t("Approve for WikiAves ({n} photos)", { n: n("wikiaves") }))}</button>
      <button class="b small" type="button" data-mark="wikiaves" ${n("wikiaves") ? "" : "disabled"}>${h(t("I already sent these"))}</button>
    </div>` : ""}
    ${inatBlock()}`;
  $("#screen").innerHTML = `<div class="bar2"><div class="crumb">${h(L.destination)} › <b>${h(dayCrumb(day))}</b></div></div>
    <div class="layout"><aside class="lib-side">${side}</aside><main class="main">${main}</main></div>`;
  $("#foot").innerHTML = `<span>${h(t("The photos go out in your name, in public. Check species and place before approving."))}</span>`;
  document.querySelectorAll("[data-pday]").forEach((el) => (el.onclick = () => { P.day = el.dataset.pday; loadPublish(); }));
  document.querySelectorAll("[data-pub]").forEach((el) => (el.onchange = () => { P.pick[el.dataset.pub][el.dataset.key] = el.checked; drawPublish(); }));
  document.querySelectorAll("[data-captive]").forEach((el) => (el.onchange = async () => {
    try { await api("/api/publish/captive", { place: el.dataset.captive, captive: el.checked }); await loadPublish(); } catch (e) { fail(e); }
  }));
  const chosen = (site) => Object.keys(P.pick[site]).filter((k) => P.pick[site][k]);
  document.querySelectorAll("[data-approve]").forEach((el) => (el.onclick = async () => {
    const site = el.dataset.approve;
    try {
      const r = await api(`/api/publish/${P.day}/approve`, { site, keys: chosen(site) });
      toast(t("{n} photos approved. Open the site: the extension does the rest.", { n: r.queued }));
      await loadPublish();
    } catch (e) { fail(e); }
  }));
  document.querySelectorAll("[data-mark]").forEach((el) => (el.onclick = async () => {
    const site = el.dataset.mark, keys = chosen(site);
    if (!confirm(t("Mark {n} photos as already sent? They will not be offered again.", { n: keys.length }))) return;
    try { await api(`/api/publish/${P.day}/mark`, { site, keys }); await loadPublish(); } catch (e) { fail(e); }
  }));
  const lim = $("#wa-limit");
  if (lim) lim.onchange = async () => {
    try { await api("/api/publish/limit", { wikiaves_per_day: Number(lim.value) }); await loadPublish(); } catch (e) { fail(e); }
  };
  bindInat();
  const drop = $("#pub-drop");
  if (drop) drop.onclick = async () => {
    try { await api("/api/publish/drop", { ids: v.queue.map((i) => i.id) }); await loadPublish(); } catch (e) { fail(e); }
  };
}

// iNaturalist: Studio sends directly (inaturalist.py), with the key the user copies from the site
function inatBlock() {
  const P = S.pub, v = P.inat;
  if (!v) return "";
  const st = v.status;
  const ni = Object.values(P.ipick).filter(Boolean).length;
  const conn = st.connected
    ? `<div class="row small2"><span>${h(t("Connected as {login} ({hours} h left).", { login: st.login || "?", hours: Math.floor(st.hours_left) }))}</span>
        <button class="b small" type="button" id="inat-out">${h(t("Disconnect"))}</button></div>`
    : `<div class="card"><div class="small2">${t("To connect: open {link} while logged in to iNaturalist. The page shows a short text with a long code: copy all of it and paste it here. It lasts 24 hours and Studio keeps it only while open, never on disk.", { link: `<a href="https://www.inaturalist.org/users/api_token" target="_blank" rel="noopener">inaturalist.org/users/api_token</a>` })}</div>
        <div class="row"><input class="i" type="password" id="inat-key" autocomplete="off" placeholder="${h(t("Paste the key here"))}" style="flex:1">
        <button class="b p small" type="button" id="inat-in">${h(t("Connect"))}</button></div></div>`;
  const obs = v.observations.map((o) => `<label class="pubph${o.sent ? " done" : ""}">
      <img src="/api/thumb/${P.day}/${encodeURIComponent(o.keys[0])}" alt="" loading="lazy">
      <span><input type="checkbox" data-inat="${h(o.id)}" ${P.ipick[o.id] ? "checked" : ""} ${o.sent ? "disabled" : ""}> <b>${h(o.species)}</b></span>
      <span class="muted small2">${h(o.time)} · ${h(pretty(o.place))} · ${h(o.keys.length === 1 ? t("1 photo") : t("{n} photos", { n: o.keys.length }))}</span>
      ${o.sent ? (o.target ? `<a class="tag ok" href="https://www.inaturalist.org/observations/${encodeURIComponent(o.target)}" target="_blank" rel="noopener">${h(t("sent"))}</a>` : `<span class="tag ok">${h(t("sent"))}</span>`) : ""}
    </label>`).join("");
  return `<h3>iNaturalist</h3>
    <div class="muted small2">${h(t("One observation per bird: per species on each eBird checklist, the best photo and others of the same scene. Place: the photo's GPS, else the checklist's."))}</div>
    ${conn}
    ${obs ? `<div class="pubgrid">${obs}</div>` : `<div class="muted">${h(t("No photo of this day can go to iNaturalist."))}</div>`}
    <div class="btns">
      <button class="b p" type="button" id="inat-send" ${ni && st.connected ? "" : "disabled"}>${h((ni === 1 ? t("Send to iNaturalist (1 observation)") : t("Send to iNaturalist ({n} observations)", { n: ni })))}</button>
      <button class="b small" type="button" id="inat-mark" ${ni ? "" : "disabled"}>${h(t("I already sent these"))}</button>
    </div>
    ${ni > v.max_per_batch ? `<div class="warn small2">${h(t("At most {n} per send: the others wait for the next one.", { n: v.max_per_batch }))}</div>` : ""}`;
}

function bindInat() {
  const P = S.pub;
  if (!P.inat) return;
  document.querySelectorAll("[data-inat]").forEach((el) => (el.onchange = () => { P.ipick[el.dataset.inat] = el.checked; drawPublish(); }));
  const chosen = () => Object.keys(P.ipick).filter((k) => P.ipick[k]);
  const inb = $("#inat-in");
  if (inb) inb.onclick = async () => {
    const key = $("#inat-key").value.trim();
    if (!key) return;
    try { const r = await api("/api/inat/connect", { key }); toast(t("Connected as {login}.", { login: r.login })); await loadPublish(); } catch (e) { fail(e); }
  };
  const out = $("#inat-out");
  if (out) out.onclick = async () => { try { await api("/api/inat/disconnect", {}); await loadPublish(); } catch (e) { fail(e); } };
  const send = $("#inat-send");
  if (send) send.onclick = async () => {
    const ids = chosen();
    if (!confirm(t("Send {n} observations to iNaturalist, in your name and in public?", { n: ids.length }))) return;
    try {
      await api(`/api/inat/${P.day}/send`, { ids });
      await watchJob(async (r) => {
        if (r) toast(r.failed.length ? t("{n} sent; {f} failed: {list}", { n: r.sent, f: r.failed.length, list: r.failed.map((x) => `${x.species} (${x.error})`).join("; ") })
                                     : t("{n} observations sent to iNaturalist.", { n: r.sent }), !!r.failed.length);
        await loadPublish();
      });
    } catch (e) { fail(e); }
  };
  const mark = $("#inat-mark");
  if (mark) mark.onclick = async () => {
    const picked = P.inat.observations.filter((o) => P.ipick[o.id]);
    const keys = picked.flatMap((o) => o.keys);
    if (!confirm(t("Mark {n} observations ({p} photos) as already sent? They will not be offered again.", { n: picked.length, p: keys.length }))) return;
    try { await api(`/api/publish/${P.day}/mark`, { site: "inaturalist", keys }); await loadPublish(); } catch (e) { fail(e); }
  };
}

// ---------- The expedition book (the server side is book.py) ----------

async function renderBook() {
  if (!S.sheet) {
    $("#screen").innerHTML = noWork();
    return;
  }
  const B = S.book;
  $("#screen").innerHTML = `<div class="layout"><main class="main"><div class="empty">${h(t("Loading…"))}</div></main></div>`;
  try { B.view = await api("/api/book"); } catch (e) { fail(e); return; }
  if (!B.cover || !B.view.covers.some((c) => c.key === B.cover)) B.cover = B.view.best;
  drawBook();
}

function drawBook() {
  const B = S.book, v = B.view;
  const ready = v.photos > 0;
  const opts = v.covers.map((c) => `<option value="${h(c.key)}" ${c.key === B.cover ? "selected" : ""}>${h(fmtDay(c.day))} · ${h(c.name || t("Species pending"))} · ${h(c.key)}</option>`).join("");
  const main = `<div><div class="r">${h(t("Book"))}</div><h2>${h(t("The expedition book"))}</h2>
      <p class="lead">${h(t("A PDF to keep, give or print (A4 or square): a cover, the edited 5★ photos by day or by species, species, place and time, and the species list of the trip."))}</p></div>
    <div class="card">
      <div>${h(v.days_with_photos === 1 ? t("1 day with photos · {s} species · {p} photos", { s: v.species, p: v.photos }) : t("{d} days with photos · {s} species · {p} photos", { d: v.days_with_photos, s: v.species, p: v.photos }))}${v.others ? " · " + h(t("other animals or subjects: {n}", { n: v.others })) : ""}</div>
      ${v.missing.length ? `<div class="muted small2">${h(t("Days with no developed 5★ photo yet (they stay out): {days}.", { days: v.missing.map(fmtDay).join(", ") }))} <a href="#develop">${h(t("Develop"))}</a></div>` : ""}
      ${ready ? `
      <div class="bkopts">
        <span>${h(t("Photos per page:"))}</span>
        <div class="bkchoice"><label><input type="radio" name="bk-pp" value="1" ${B.per_page === 1 ? "checked" : ""}> ${h(t("1, the whole page ({n} pages)", { n: v.pages_by[B.size][B.order][1] }))}</label>
          <label><input type="radio" name="bk-pp" value="2" ${B.per_page === 2 ? "checked" : ""}> ${h(t("2, large ({n} pages)", { n: v.pages_by[B.size][B.order][2] }))}</label>
          <label><input type="radio" name="bk-pp" value="4" ${B.per_page === 4 ? "checked" : ""}> ${h(t("4, smaller ({n} pages)", { n: v.pages_by[B.size][B.order][4] }))}</label></div>
        <span>${h(t("Page size:"))}</span>
        <div class="bkchoice"><label><input type="radio" name="bk-size" value="a4" ${B.size === "a4" ? "checked" : ""}> ${h(t("A4 (21 × 29.7 cm)"))}</label>
          <label><input type="radio" name="bk-size" value="square" ${B.size === "square" ? "checked" : ""}> ${h(t("Square (21 × 21 cm), like a photo book"))}</label></div>
        <span>${h(t("Order of the photos:"))}</span>
        <div class="bkchoice"><label><input type="radio" name="bk-order" value="day" ${B.order === "day" ? "checked" : ""}> ${h(t("By day"))}</label>
          <label><input type="radio" name="bk-order" value="species" ${B.order === "species" ? "checked" : ""}> ${h(t("By species, A to Z"))}</label></div>
        <label for="bk-text">${h(t("Text on the cover:"))}</label>
        <input class="i" id="bk-text" maxlength="200" placeholder="${h(t("e.g. A family trip to Pará"))}" value="${h(B.text)}">
        <label for="bk-cover">${h(t("Cover photo:"))}</label>
        <select class="i" id="bk-cover">${opts}</select>
      </div>
      <div class="btns"><button class="b" type="button" id="bk-preview">${h(t("Show a preview"))}</button>
        <button class="b p" type="button" id="bk-make">${h(v.file ? t("Make the PDF again") : t("Make the PDF"))}</button>
        ${v.file ? `<button class="b" type="button" id="bk-open">${h(t("Open the PDF"))}</button>
        <button class="b small" type="button" id="bk-folder">${h(t("Open the folder"))}</button>` : ""}</div>
      ${v.file ? `<div class="muted small2">${h(v.file)}</div>` : ""}`
      : `<div class="muted">${h(t("No developed 5★ photo yet. Develop and export some photos first."))} <a href="#develop">${h(t("Develop"))}</a></div>`}
    </div>
    ${ready ? bookCaptions(v, B) : ""}
    ${ready && B.preview ? bookPreview(B.preview) : ""}`;
  $("#screen").innerHTML = `<div class="layout"><main class="main">${main}</main></div>`;
  $("#foot").innerHTML = `<span>${h(t("The book uses only the photos you developed. An older PDF goes to the _to_delete folder."))}</span>`;
  // a change of options makes the preview old: show it again with the new ones
  const again = () => { if (B.preview) { B.preview = null; drawBook(); } };
  document.querySelectorAll("[name=bk-pp]").forEach((el) => (el.onchange = () => { B.per_page = Number(el.value); again(); }));
  document.querySelectorAll("[name=bk-size]").forEach((el) => (el.onchange = () => { B.size = el.value; B.preview = null; drawBook(); }));
  document.querySelectorAll("[name=bk-order]").forEach((el) => (el.onchange = () => { B.order = el.value; B.preview = null; drawBook(); }));
  const txt = $("#bk-text");
  if (txt) {
    txt.oninput = () => { B.text = txt.value; };
    txt.onchange = () => { B.text = txt.value; again(); };
  }
  const cov = $("#bk-cover");
  if (cov) cov.onchange = () => { B.cover = cov.value; again(); };
  const prev = $("#bk-preview");
  if (prev) prev.onclick = async () => {
    try {
      await api("/api/book/preview", { per_page: B.per_page, cover: B.cover, order: B.order, cover_text: B.text, size: B.size });
      await watchJob(async (r) => {
        B.preview = { pages: r.pages, stamp: Date.now() };
        drawBook();
        const el = $("#bk-pages");
        if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    } catch (e) { fail(e); }
  };
  const caps = $("#bk-caps");
  if (caps) caps.ontoggle = () => { B.capsOpen = caps.open; };
  document.querySelectorAll("#bk-caps input[data-key]").forEach((el) => (el.onchange = async () => {
    try {
      const r = await api("/api/book/caption", { day: el.dataset.day, key: el.dataset.key, text: el.value });
      const p = v.book_photos.find((x) => x.key === el.dataset.key && x.day === el.dataset.day);
      if (p) p.caption = r.caption;
      el.value = r.caption;
      const n = v.book_photos.filter((x) => x.caption).length;
      $("#bk-caps-n").textContent = capsCount(n);
      toast(r.caption ? t("Caption kept.") : t("Caption removed."));
      if (B.preview) { B.preview = null; const pv = $("#bk-pages"); if (pv) pv.remove(); }
    } catch (e) { fail(e); }
  }));
  document.querySelectorAll("#bk-pages .bkpage").forEach((el) => (el.onclick = () => el.classList.toggle("big")));
  const make = $("#bk-make");
  if (make) make.onclick = async () => {
    try {
      await api("/api/book", { per_page: B.per_page, cover: B.cover, order: B.order, cover_text: B.text, size: B.size });
      await watchJob(async (r) => { toast(t("Book ready: {n} pages.", { n: r.pages })); await renderBook(); });
    } catch (e) { fail(e); }
  };
  const open = (folder) => async () => { try { await api("/api/book/open", { folder }); } catch (e) { fail(e); } };
  if ($("#bk-open")) $("#bk-open").onclick = open(false);
  if ($("#bk-folder")) $("#bk-folder").onclick = open(true);
}

const capsCount = (n) => (n === 1 ? t("1 written") : n ? t("{n} written", { n }) : t("optional: a short text of yours under any photo"));

// The user's own captions: one line per photo of the book, kept as soon as the field is left.
function bookCaptions(v, B) {
  const n = v.book_photos.filter((p) => p.caption).length;
  return `<details class="card bkcaps" id="bk-caps" ${B.capsOpen ? "open" : ""}>
      <summary><b>${h(t("Your captions"))}</b> <span class="muted small2" id="bk-caps-n">${h(capsCount(n))}</span></summary>
      <div class="bkcaplist">${v.book_photos.map((p, i) => `<div class="bkcap">
        <img loading="lazy" src="/api/thumb/${encodeURIComponent(p.day)}/${encodeURIComponent(p.key)}" alt="">
        <div><div class="small2"><b>${h(p.name || t("Species pending"))}</b> <span class="muted">${h(fmtDay(p.day))} ${h(p.time)} · ${h(p.key)}</span></div>
        <input class="i" maxlength="160" data-day="${h(p.day)}" data-key="${h(p.key)}" value="${h(p.caption)}" ${i === 0 ? `placeholder="${h(t("e.g. The first one we saw, right by the hotel"))}"` : ""} aria-label="${h(t("Caption"))}"></div></div>`).join("")}</div>
    </details>`;
}

function bookPreview(pv) {
  const pages = Array.from({ length: pv.pages }, (_, i) => i + 1);
  return `<div class="card" id="bk-pages">
      <div class="r">${h(t("Preview"))}</div>
      <div class="muted small2">${h(t("{n} pages, as they will be printed. Click a page to see it larger.", { n: pv.pages }))}</div>
      <div class="bkpages">${pages.map((n) => `<figure class="bkpage" title="${h(t("Page {n}", { n }))}">
        <img loading="lazy" src="/api/book/page/${n}?v=${pv.stamp}" alt="${h(t("Page {n}", { n }))}"><figcaption>${n}</figcaption></figure>`).join("")}</div>
    </div>`;
}

// ---------- Posts for Instagram and Facebook (posts.py): made here, posted by the user ----------

const ICON_NAMES = () => ({ natviu: t("Natviu mark"), pin: t("Place pin"), star: t("Star"), heart: t("Heart"), camera: t("Camera") });
const STYLE_NAMES = () => ({ serif_bold: t("Title"), serif: t("Plain"), serif_italic: t("Italic"), sans: t("Simple") });
const STATUS_NAMES = () => ({ draft: t("Draft"), ready: t("Ready to post"), approved: t("Approved"), posted: t("Posted") });

async function renderPosts() {
  if (!S.sheet) {
    $("#screen").innerHTML = noWork();
    return;
  }
  $("#screen").innerHTML = `<div class="layout"><main class="main"><div class="empty">${h(t("Loading…"))}</div></main></div>`;
  try { S.posts.view = await api("/api/posts"); } catch (e) { fail(e); return; }
  const P = S.posts;
  if (!P.cloud) { try { P.cloud = await api("/api/cloud"); } catch (e) { P.cloud = { connected: false }; } }
  if (P.cur && !P.view.posts.some((p) => p.id === P.cur)) P.cur = null;
  drawPosts();
}

const curPost = () => S.posts.view.posts.find((p) => p.id === S.posts.cur);
const slideSrc = (p, i, w) => `/api/posts/${p.id}/slide/${i}?w=${w}&v=${S.posts.stamp || 0}`;
const mediaSrc = (p, i) => `/api/posts/${p.id}/media/${i}?v=${S.posts.stamp || 0}`;
const isVideo = (p, i) => (p.kinds || [])[i] === "video";
// a slide's small picture: the image as it will be saved, or the video itself (muted, first frame)
const slideThumb = (p, i, w) => isVideo(p, i)
  ? `<video src="${mediaSrc(p, i)}#t=0.5" muted playsinline preload="metadata" aria-label="${h(t("Video"))}"></video>`
  : `<img loading="lazy" src="${slideSrc(p, i, w)}" alt="">`;
const campName = (id) => ((S.posts.view.campaigns || []).find((c) => c.id === id) || {}).name || "";
const whenText = (w) => (w ? `${fmtDay(w.slice(0, 10))} ${w.slice(11, 16)}` : t("No date"));

function drawPosts() {
  const P = S.posts, v = P.view;
  const camps = v.campaigns || [];
  if (P.camp && P.camp !== "-" && !camps.some((c) => c.id === P.camp)) P.camp = "";
  const shown = v.posts.filter((p) => !P.camp || (P.camp === "-" ? !p.campaign : p.campaign === P.camp));
  const dated = shown.filter((p) => p.when), undated = shown.filter((p) => !p.when);
  const inCamp = P.camp && P.camp !== "-" ? shown : [];
  const toApprove = inCamp.filter((p) => p.status !== "approved" && p.status !== "posted").length;
  const item = (p) => `<button class="card pitem${p.id === P.cur ? " picked" : ""}" type="button" data-post="${h(p.id)}">
      ${slideThumb(p, 0, 160)}
      <div><div class="small2"><b>${h(whenText(p.when))}</b> <span class="tag pst-${h(p.status)}">${h(STATUS_NAMES()[p.status])}</span></div>
      <div class="muted small2">${h(p.note || (p.caption || "").split("\n")[0] || t("No caption"))}</div>
      <div class="muted small2">${h(isVideo(p, 0) ? t("Video") : p.slides.length === 1 ? t("1 photo") : t("{n} photos", { n: p.slides.length }))}${p.cloud ? " · ☁ " + h(p.cloud.status === "posted" ? t("posted by the cloud") : p.cloud_stale ? t("changed, not sent yet") : t("in the cloud")) : p.cloud_stale ? " · ☁ " + h(t("not sent yet")) : ""}${p.problems.length ? " · ⚠ " + h(t("needs a look")) : ""}</div></div></button>`;
  const side = `<aside class="side posts-side">
      <div><div class="r">${h(t("Posts"))}</div><h2>${h(t("Your agenda"))}</h2></div>
      <label class="f small2">${h(t("Campaign"))}
        <select class="i" id="ps-camp">
          <option value="" ${!P.camp ? "selected" : ""}>${h(t("All posts"))}</option>
          ${camps.map((c) => `<option value="${h(c.id)}" ${P.camp === c.id ? "selected" : ""}>${h(c.name)}</option>`).join("")}
          ${camps.length ? `<option value="-" ${P.camp === "-" ? "selected" : ""}>${h(t("Not in a campaign"))}</option>` : ""}
        </select></label>
      <div class="btns"><button class="b small" type="button" id="ps-newcamp">${h(t("New campaign"))}</button>
        ${inCamp.length ? `<button class="b small" type="button" id="ps-rencamp">${h(t("Rename"))}</button>` : ""}
        ${toApprove ? `<button class="b small p" type="button" id="ps-appcamp" title="${h(t("Approves every post of this campaign that has a date and nothing to fix: they may go out at their time."))}">${h(t("Approve all ({n})", { n: toApprove }))}</button>` : ""}</div>
      ${inCamp.length ? `<div class="muted small2">${h(t("{n} posts · {a} approved", { n: inCamp.length, a: inCamp.filter((p) => p.status === "approved").length }))}</div>` : ""}
      ${(S.posts.cloud || {}).connected && shown.some((p) => p.cloud_stale) ? `<div class="btns"><button class="b small p" type="button" id="ps-sync" title="${h(t("Approved posts go to your cloud and post by themselves at their time; changed ones go again; posts no longer approved are held there."))}">${h(t("Send to the cloud ({n})", { n: shown.filter((p) => p.cloud_stale).length }))}</button></div>` : ""}
      <div class="btns"><button class="b p" type="button" id="ps-new">${h(t("New post"))}</button>
        <button class="b" type="button" id="ps-newfile" title="${h(t("A post from a ready image or a video on the computer, such as a designed card or a Reel."))}">${h(t("New post from a file"))}</button>
        ${dated.length ? `<button class="b" type="button" id="ps-ics" title="${h(t("Adds the scheduled posts to the computer's calendar, with a reminder before each one."))}">${h(t("Add to my calendar"))}</button>` : ""}</div>
      ${cloudCard()}
      ${shown.length ? "" : `<div class="muted small2">${h(t("No post yet. Choose photos to make the first one."))}</div>`}
      ${dated.length ? `<div class="r">${h(t("Scheduled"))}</div>${dated.map(item).join("")}` : ""}
      ${undated.length ? `<div class="r">${h(t("No date yet"))}</div>${undated.map(item).join("")}` : ""}
    </aside>`;
  let main;
  if (P.picking) main = postPicker();
  else if (curPost()) main = postEditor(curPost());
  else main = `<div><div class="r">${h(t("Posts"))}</div><h2>${h(t("Posts for Instagram and Facebook"))}</h2>
      <p class="lead">${h(t("Choose developed photos, add texts and icons, write the caption and pick a date. Studio makes the images in Instagram's size and keeps the agenda; you post them from the phone or with a scheduler such as Meta Business Suite."))}</p></div>
    <div class="card"><div>${h(t("{n} developed photos can go in a post.", { n: v.photos.filter((p) => p.ok).length }))}</div>
      ${subject() === "birds" ? `<div class="muted small2">${h(t("Left out: species still pending and photos from captive places."))}</div>` : ""}
      <div class="btns"><button class="b p" type="button" id="ps-new2">${h(t("New post"))}</button></div></div>`;
  $("#screen").innerHTML = `<div class="layout">${side}<main class="main posts">${main}</main></div>`;
  $("#foot").innerHTML = `<span>${h(t("Studio never posts by itself: the images and the caption go to the Posts folder, for you to post."))}</span>`;
  bindPosts();
}

// The user's own cloud (cloud/ on Cloudflare): Telegram reminders, the phone agenda, posting by itself
function cloudCard() {
  const c = S.posts.cloud || { connected: false };
  if (!c.connected) return `<details class="card"><summary class="r">${h(t("Cloud (optional)"))}</summary>
      <div class="muted small2">${h(t("Your own cloud keeps the agenda on the phone, reminds you on Telegram and can post by itself. You install it once on your Cloudflare account (free): see “Use with AI” for help."))}</div>
      <label class="f">${h(t("Cloud address"))}<input class="i" id="cl-url" placeholder="https://natviu-studio-cloud.….workers.dev" autocomplete="off"></label>
      <label class="f">${h(t("Cloud key"))}<input class="i" id="cl-key" type="password" placeholder="${h(t("The cloud key"))}" autocomplete="off"></label>
      <div class="btns"><button class="b small p" type="button" id="cl-in">${h(t("Connect"))}</button></div></details>`;
  const chip = (on, n) => `<span class="tag${on ? " ok" : ""}">${on ? "✓" : "–"} ${h(n)}</span>`;
  return `<div class="card"><div class="r">${h(t("Cloud"))}</div>
      <div class="small2"><a href="${h(c.url)}" target="_blank" rel="noopener">${h(c.url.replace(/^https?:\/\//, ""))}</a></div>
      ${c.error ? `<div class="warn small2">${h(c.error)}</div>` : `<div class="small2">${chip(c.telegram, "Telegram")} ${chip(c.meta && c.instagram, "Instagram")} ${chip(c.meta && c.facebook, "Facebook")} ${chip(c.connector, "Claude")}</div>
      ${c.meta ? "" : `<div class="muted small2">${h(t("To post by itself, set up Instagram and Facebook in the cloud first (part 3 of cloud/README.md)."))}</div>`}`}
      <div class="btns"><button class="b small" type="button" id="cl-pull">${h(t("Update from the cloud"))}</button>
        <button class="b small" type="button" id="cl-out">${h(t("Disconnect"))}</button></div></div>`;
}

function cloudSend(p) {
  const c = S.posts.cloud || {};
  if (!c.connected) return "";
  const pc = p.cloud;
  return `<div class="row small2"><label>${h(t("In the cloud:"))}
      <select class="i small" id="cl-mode">
        <option value="remind" ${!pc || pc.mode !== "auto" ? "selected" : ""}>${h(t("Telegram reminder at the time"))}</option>
        <option value="auto" ${pc && pc.mode === "auto" ? "selected" : ""} ${c.meta ? "" : "disabled"}>${h(t("Post by itself (after you approve it on the phone)"))}</option>
      </select></label>
      ${c.meta ? "" : `<span class="muted">${h(t("Posting by itself needs Instagram and Facebook set up in the cloud."))}</span>`}
      <button class="b small" type="button" id="cl-send" ${p.problems.length || (pc && pc.status === "posted") ? "disabled" : ""}>${h(pc ? t("Send to the cloud again") : t("Send to the cloud"))}</button></div>
    ${pc ? `<div class="muted small2">${h(t("Sent on {when}.", { when: fmtDay(pc.sent_at.slice(0, 10)) + " " + pc.sent_at.slice(11, 16) }))}
      ${pc.links ? Object.entries(pc.links).map(([k, u]) => `<a href="${h(u)}" target="_blank" rel="noopener">${h(k)}</a>`).join(" · ") : ""}</div>` : ""}`;
}

function bindCloud() {
  const P = S.posts;
  const go = async (fn, ok) => { try { await fn(); if (ok) toast(ok); P.cloud = null; await renderPosts(); } catch (e) { fail(e); } };
  if ($("#cl-in")) $("#cl-in").onclick = () => go(() => api("/api/cloud/connect", { url: $("#cl-url").value, key: $("#cl-key").value }), t("Connected to your cloud."));
  if ($("#cl-out")) $("#cl-out").onclick = () => confirm(t("Disconnect Studio from the cloud? The posts already there stay there.")) && go(() => api("/api/cloud/disconnect", {}));
  if ($("#cl-pull")) $("#cl-pull").onclick = () => go(async () => { const r = await api("/api/cloud/pull", {}); toast(t("{n} changes brought from the cloud.", { n: r.changed })); });
  const send = $("#cl-send");
  if (send) send.onclick = () => {
    const p = curPost(), mode = $("#cl-mode").value;
    go(async () => {
      clearTimeout(postTimer);
      await api(`/api/posts/${p.id}`, { slides: p.slides, caption: $("#ps-cap") ? $("#ps-cap").value : p.caption });
      await api(`/api/posts/${p.id}/cloud`, { mode });
    }, mode === "auto" ? t("Sent. Approve it on the phone so it posts by itself at the time.") : t("Sent. The cloud reminds you on Telegram at the time."));
  };
}

function postPicker() {
  const P = S.posts, v = P.view;
  const adding = P.picking === "add" || P.picking === "replace";
  const cur = adding ? curPost() : null;
  const room = P.picking === "replace" ? 1 : v.max_slides - (cur ? cur.slides.length : 0);
  const cards = v.photos.map((p) => {
    const n = P.picked.findIndex((x) => x[0] === p.day && x[1] === p.key);
    return `<button class="th pick${n >= 0 ? " on" : ""}" type="button" data-day="${h(p.day)}" data-key="${h(p.key)}" ${p.ok ? "" : "disabled"} title="${h(p.why || p.key)}">
      <img loading="lazy" src="/api/thumb/${encodeURIComponent(p.day)}/${encodeURIComponent(p.key)}" alt="">
      ${n >= 0 ? `<span class="pnum">${n + 1}</span>` : ""}
      <div class="small"><b>${h(p.name || t("Species pending"))}</b><br>${h(fmtDay(p.day))} ${h(p.time)}${p.ok ? "" : `<br><span class="warn">${h(p.why)}</span>`}</div></button>`;
  }).join("");
  return `<div><div class="r">${h(P.picking === "replace" ? t("Change the image") : adding ? t("Add photos") : t("New post"))}</div>
      <h2>${h(t("Choose the photos"))}</h2>
      <p class="lead">${h(t("One photo, or up to {n} for a carousel, in the order you click them.", { n: room }))}</p></div>
    <div class="btns"><button class="b p" type="button" id="ps-make" ${P.picked.length ? "" : "disabled"}>${h(P.picking === "replace" ? t("Use this photo") : adding ? t("Add ({n})", { n: P.picked.length }) : t("Make the post ({n})", { n: P.picked.length }))}</button>
      <button class="b" type="button" id="ps-cancel">${h(t("Cancel"))}</button></div>
    <div class="pgrid">${cards || `<div class="empty">${h(t("No developed 5★ photo yet. Develop and export some photos first."))} <a href="#develop">${h(t("Develop"))}</a></div>`}</div>`;
}

function postEditor(p) {
  const P = S.posts, v = P.view;
  const i = Math.min(P.slide, p.slides.length - 1);
  P.slide = i;
  const s = p.slides[i];
  const [W, H] = p.size;
  const layers = (s.layers || []).map((l, k) => layerRow(l, k, P.layer === k)).join("");
  const tags = ((p.caption || "").match(/(^|[^\w])#\w/g) || []).length;
  const video = isVideo(p, i);
  const strip = p.slides.map((x, k) => `<div class="pslide${k === i ? " on" : ""}">
      <button type="button" class="pthumb" data-slide="${k}" aria-label="${h(t("Photo {n}", { n: k + 1 }))}">${slideThumb(p, k, 160)}<span>${k + 1}</span></button>
      <div class="pmove">${k > 0 ? `<button class="b small" type="button" data-left="${k}" aria-label="${h(t("Move left"))}">‹</button>` : ""}
        ${k < p.slides.length - 1 ? `<button class="b small" type="button" data-right="${k}" aria-label="${h(t("Move right"))}">›</button>` : ""}
        ${p.slides.length > 1 ? `<button class="b small" type="button" data-drop="${k}" aria-label="${h(t("Take out of the post"))}">✕</button>` : ""}</div></div>`).join("");
  const toDate = (p.when || "").slice(0, 16);
  const camps = v.campaigns || [];
  return `<div class="l1"><div><div class="r">${h(t("Post"))} · ${h(STATUS_NAMES()[p.status])}${p.campaign ? " · " + h(campName(p.campaign)) : ""}</div><h2>${h(whenText(p.when))}</h2>
      ${p.note ? `<div class="muted">${h(p.note)}</div>` : ""}</div></div>
    ${p.problems.length ? `<div class="card warnbox">${p.problems.map((x) => `<div>⚠ ${h(x)}</div>`).join("")}</div>` : ""}
    <div class="pstrip">${strip}${p.slides.length < v.max_slides && !video ? `<button class="b" type="button" id="ps-add">${h(t("+ Photo"))}</button>
      <button class="b" type="button" id="ps-addfile">${h(t("+ File"))}</button>` : ""}</div>
    <div class="btns"><button class="b small" type="button" id="ps-swapfile">${h(video ? t("Change the video") : t("Change this image for a file"))}</button>
      ${!video && v.photos.some((x) => x.ok) ? `<button class="b small" type="button" id="ps-swapphoto">${h(t("Change it for a developed photo"))}</button>` : ""}</div>
    <div class="peditor">
      <div class="pcanvas">
        ${video ? `<video id="ps-video" src="${mediaSrc(p, i)}" controls playsinline preload="metadata" style="aspect-ratio:9/16;max-height:70vh" aria-label="${h(t("Video"))}"></video>
        <div class="muted small2">${h(t("A video goes out as a Reel. Texts and framing are made in the video itself."))}</div>` : `
        <img id="ps-img" src="${slideSrc(p, i, 540)}" alt="${h(t("Photo {n}", { n: i + 1 }))}" style="aspect-ratio:${W}/${H}">
        <div class="muted small2">${h(P.layer >= 0 ? t("Click the photo to place the selected text or icon.") : t("Select a text or icon below to place it with a click."))}</div>`}
      </div>
      ${video ? "" : `<div class="pctl">
        <div class="card">
          <div class="r">${h(t("Photo"))}</div>
          <div class="bkopts">
            <span>${h(t("Size:"))}</span>
            <div class="bkchoice">${v.formats.map((f) => `<label><input type="radio" name="ps-fmt" value="${h(f)}" ${p.format === f ? "checked" : ""}> ${h(f === "1:1" ? t("Square (1:1)") : t("Portrait ({f}), best for the feed", { f }))}</label>`).join("")}</div>
            <span>${h(t("Framing:"))}</span>
            <div class="bkchoice"><label><input type="radio" name="ps-fit" value="fill" ${s.fit !== "fit" ? "checked" : ""}> ${h(t("Fill the frame"))}</label>
              <label><input type="radio" name="ps-fit" value="fit" ${s.fit === "fit" ? "checked" : ""}> ${h(t("Whole photo"))}</label></div>
          </div>
          ${s.fit !== "fit" ? `<label class="prange">${h(t("Zoom"))} <input type="range" min="1" max="3" step="0.05" value="${s.zoom}" data-sl="zoom"></label>
          <label class="prange">${h(t("Left · right"))} <input type="range" min="0" max="1" step="0.01" value="${s.ox}" data-sl="ox"></label>
          <label class="prange">${h(t("Up · down"))} <input type="range" min="0" max="1" step="0.01" value="${s.oy}" data-sl="oy"></label>` : ""}
        </div>
        <div class="card">
          <div class="r">${h(t("Texts and icons"))}</div>
          ${layers || `<div class="muted small2">${h(t("None on this photo yet."))}</div>`}
          <div class="btns"><button class="b small" type="button" id="ps-addname">${h(t("+ Species name"))}</button>
            <button class="b small" type="button" id="ps-addtext">${h(t("+ Text"))}</button>
            <select class="i small" id="ps-addicon" aria-label="${h(t("+ Icon"))}"><option value="">${h(t("+ Icon"))}</option>
              ${v.icons.map((k) => `<option value="${k}">${h(ICON_NAMES()[k])}</option>`).join("")}</select></div>
        </div>
      </div>`}
    </div>
    <div class="card">
      <label class="r" for="ps-cap">${h(t("Caption"))}</label>
      <textarea class="i pcap" id="ps-cap" rows="7">${h(p.caption)}</textarea>
      <div class="muted small2" id="ps-capn">${h(t("{n} of {max} characters · {h} of {hmax} hashtags", { n: (p.caption || "").length, max: v.caption_max, h: tags, hmax: v.hashtags_max }))}</div>
      <div class="btns"><button class="b small" type="button" id="ps-copy">${h(t("Copy the caption"))}</button>
        <button class="b small" type="button" id="ps-recap">${h(t("Write it again from the photos"))}</button>
        <label class="small2"><input type="checkbox" id="ps-hide" ${p.hide_place ? "checked" : ""}> ${h(t("Hide the place"))}</label></div>
      <div class="muted small2">${h(t("Threatened species or a nest: show only the municipality, or hide the place."))}</div>
    </div>
    <div class="card">
      <div class="bkopts">
        <label for="ps-when">${h(t("Post on:"))}</label>
        <div><input class="i" type="datetime-local" id="ps-when" value="${h(toDate)}"> ${p.when ? `<button class="b small" type="button" id="ps-nowhen">${h(t("No date"))}</button>` : ""}</div>
        <label for="ps-status">${h(t("Status:"))}</label>
        <select class="i" id="ps-status">${Object.entries(STATUS_NAMES()).map(([k, n]) => `<option value="${k}" ${p.status === k ? "selected" : ""}>${h(n)}</option>`).join("")}</select>
        <label for="ps-note">${h(t("Note:"))}</label>
        <input class="i" id="ps-note" value="${h(p.note || "")}" maxlength="200" placeholder="${h(t("A short label for the agenda"))}">
        <label for="ps-pcamp">${h(t("Campaign:"))}</label>
        <select class="i" id="ps-pcamp"><option value="">${h(t("None"))}</option>
          ${camps.map((c) => `<option value="${h(c.id)}" ${p.campaign === c.id ? "selected" : ""}>${h(c.name)}</option>`).join("")}</select>
      </div>
      ${p.status === "approved" ? `<div class="muted small2">${h(t("Approved: you checked it and it may go out at its date and time. Changing it keeps it approved; choose another status to hold it."))}</div>` : ""}
      ${cloudSend(p)}
      <div class="btns"><button class="b p" type="button" id="ps-save" ${p.problems.length ? "disabled" : ""}>${h(p.saved ? t("Save the images again") : t("Save the images"))}</button>
        ${p.saved ? `<button class="b" type="button" id="ps-open">${h(t("Open the folder"))}</button>` : ""}
        <button class="b small" type="button" id="ps-remove">${h(t("Remove the post"))}</button></div>
      ${p.saved ? `<div class="muted small2">${h(t("Saved on {when}: {folder}", { when: fmtDay(p.saved_at.slice(0, 10)) + " " + p.saved_at.slice(11, 16), folder: p.saved }))}</div>` : ""}
    </div>`;
}

function layerRow(l, k, on) {
  const color = `<select class="i small" data-lk="${k}" data-f="color" aria-label="${h(t("Colour"))}">
      <option value="light" ${l.color === "light" ? "selected" : ""}>${h(t("White"))}</option><option value="dark" ${l.color === "dark" ? "selected" : ""}>${h(t("Black"))}</option></select>`;
  const size = `<label class="prange small2">${h(t("Size"))} <input type="range" min="${l.kind === "text" ? 0.02 : 0.03}" max="${l.kind === "text" ? 0.14 : 0.3}" step="0.005" value="${l.size}" data-lk="${k}" data-f="size"></label>`;
  const head = `<button class="b small${on ? " p" : ""}" type="button" data-sel="${k}">${h(on ? t("Now click the photo") : t("Move"))}</button>`;
  const del = `<button class="b small" type="button" data-del="${k}" aria-label="${h(t("Remove"))}">✕</button>`;
  if (l.kind === "icon") return `<div class="player${on ? " on" : ""}">${head}<b>${h(ICON_NAMES()[l.icon])}</b>${color}${size}${del}</div>`;
  return `<div class="player${on ? " on" : ""}">${head}
      <textarea class="i" rows="2" data-lk="${k}" data-f="text" aria-label="${h(t("Text"))}">${h(l.text)}</textarea>
      <select class="i small" data-lk="${k}" data-f="style" aria-label="${h(t("Letter"))}">${Object.entries(STYLE_NAMES()).map(([s, n]) => `<option value="${s}" ${l.style === s ? "selected" : ""}>${h(n)}</option>`).join("")}</select>
      ${color}<label class="small2"><input type="checkbox" data-lk="${k}" data-f="band" ${l.band ? "checked" : ""}> ${h(t("Band behind"))}</label>${size}${del}</div>`;
}

let postTimer;
async function postSave(change, redraw) {
  const P = S.posts, p = curPost();
  try {
    const r = await api(`/api/posts/${p.id}`, change);
    Object.assign(p, r);
    P.stamp = Date.now();
    if (redraw) drawPosts();
    else {
      const img = $("#ps-img");
      if (img) img.src = slideSrc(p, P.slide, 540);
      const th = document.querySelector(`.pthumb[data-slide="${P.slide}"] img`);
      if (th) th.src = slideSrc(p, P.slide, 160);
      const it = document.querySelector(`.pitem[data-post="${p.id}"] img`);
      if (it && P.slide === 0) it.src = slideSrc(p, 0, 160);
    }
  } catch (e) { fail(e); }
}
const slidesChanged = (redraw) => { clearTimeout(postTimer); postTimer = setTimeout(() => postSave({ slides: curPost().slides }, redraw), 350); };

function bindPosts() {
  const P = S.posts, v = P.view;
  const startPick = (mode) => () => { P.picking = mode; P.picked = []; drawPosts(); };
  bindCloud();
  if ($("#ps-new")) $("#ps-new").onclick = startPick("new");
  const realCamp = () => (P.camp && P.camp !== "-" ? P.camp : "");
  if ($("#ps-camp")) $("#ps-camp").onchange = (e) => { P.camp = e.target.value; P.cur = null; P.picking = null; drawPosts(); };
  if ($("#ps-newcamp")) $("#ps-newcamp").onclick = async () => {
    const name = prompt(t("Name of the campaign"));
    if (!name) return;
    try { const c = await api("/api/posts/campaigns", { name }); P.camp = c.id; P.cur = null; await renderPosts(); } catch (e) { fail(e); }
  };
  if ($("#ps-rencamp")) $("#ps-rencamp").onclick = async () => {
    const name = prompt(t("Name of the campaign"), campName(P.camp));
    if (!name) return;
    try { await api(`/api/posts/campaigns/${P.camp}`, { name }); await renderPosts(); } catch (e) { fail(e); }
  };
  if ($("#ps-sync")) $("#ps-sync").onclick = async (e) => {
    e.target.disabled = true;
    e.target.textContent = t("Sending… (videos take a while)");
    try {
      const r = await api("/api/cloud/sync", { campaign: realCamp() });
      const n = r.sent + r.held + r.removed;
      toast(r.failed.length ? t("{n} sent; {m} failed: {why}", { n, m: r.failed.length, why: r.failed[0].note + ": " + r.failed[0].error }) : t("{n} sent to the cloud.", { n }), !!r.failed.length);
    } catch (err) { fail(err); }
    P.cloud = null;
    await renderPosts();
  };
  if ($("#ps-appcamp")) $("#ps-appcamp").onclick = async () => {
    if (!confirm(t("Approve every post of this campaign that has a date and nothing to fix? They may go out at their time."))) return;
    try {
      const r = await api(`/api/posts/campaigns/${P.camp}/approve`, {});
      toast(r.left.length ? t("{n} approved; {m} need a look first.", { n: r.approved, m: r.left.length }) : t("{n} approved.", { n: r.approved }), !!r.left.length);
      await renderPosts();
    } catch (e) { fail(e); }
  };
  const pickFile = async () => { const r = await api("/api/pick", { kind: "file" }); return r.path; };
  if ($("#ps-newfile")) $("#ps-newfile").onclick = async () => {
    try {
      const f = await pickFile();
      if (!f) return;
      const r = await api("/api/posts/files", { files: [f], campaign: realCamp() });
      P.cur = r.id; P.slide = 0; P.layer = -1; P.picking = null;
      await renderPosts();
    } catch (e) { fail(e); }
  };
  if ($("#ps-new2")) $("#ps-new2").onclick = startPick("new");
  if ($("#ps-ics")) $("#ps-ics").onclick = async () => {
    try { await api("/api/posts/agenda", {}); toast(t("Calendar file made: your calendar asks to add the posts.")); } catch (e) { fail(e); }
  };
  document.querySelectorAll(".pitem").forEach((el) => (el.onclick = () => { P.cur = el.dataset.post; P.picking = null; P.slide = 0; P.layer = -1; drawPosts(); }));
  // choosing photos
  document.querySelectorAll(".th.pick").forEach((el) => (el.onclick = () => {
    const k = [el.dataset.day, el.dataset.key];
    const n = P.picked.findIndex((x) => x[0] === k[0] && x[1] === k[1]);
    const room = P.picking === "replace" ? 1 : v.max_slides - (P.picking === "add" && curPost() ? curPost().slides.length : 0);
    if (n >= 0) P.picked.splice(n, 1);
    else if (P.picked.length < room) P.picked.push(k);
    else { toast(t("A post takes up to {n} photos.", { n: v.max_slides }), true); return; }
    drawPosts();
  }));
  if ($("#ps-cancel")) $("#ps-cancel").onclick = () => { P.picking = null; drawPosts(); };
  if ($("#ps-make")) $("#ps-make").onclick = async () => {
    try {
      if (P.picking === "add") {
        await api(`/api/posts/${P.cur}`, { add: P.picked });
      } else if (P.picking === "replace") {
        await api(`/api/posts/${P.cur}`, { replace: { i: P.slide, photo: P.picked[0] } });
        P.stamp = Date.now();
      } else {
        const r = await api("/api/posts", { photos: P.picked });
        P.cur = r.id; P.slide = 0; P.layer = -1;
      }
      P.picking = null;
      await renderPosts();
    } catch (e) { fail(e); }
  };
  const p = curPost();
  if (!p || P.picking) return;
  const s = p.slides[P.slide];
  if ($("#ps-add")) $("#ps-add").onclick = startPick("add");
  if ($("#ps-swapphoto")) $("#ps-swapphoto").onclick = startPick("replace");
  const withFile = (change) => async () => {
    try {
      const f = await pickFile();
      if (!f) return;
      await postSave(change(f), true);
    } catch (e) { fail(e); }
  };
  if ($("#ps-addfile")) $("#ps-addfile").onclick = withFile((f) => ({ add_files: [f] }));
  $("#ps-swapfile").onclick = withFile((f) => ({ replace: { i: P.slide, file: f } }));
  $("#ps-note").onchange = (e) => postSave({ note: e.target.value }, true);
  $("#ps-pcamp").onchange = (e) => postSave({ campaign: e.target.value }, true);
  const vid = isVideo(p, P.slide);
  if (!vid) {
  document.querySelectorAll(".pthumb").forEach((el) => (el.onclick = () => { P.slide = Number(el.dataset.slide); P.layer = -1; drawPosts(); }));
  const move = (k, d) => async () => {
    const order = p.slides.map((_, j) => j);
    [order[k], order[k + d]] = [order[k + d], order[k]];
    P.slide = k + d;
    await postSave({ order }, true);
  };
  document.querySelectorAll("[data-left]").forEach((el) => (el.onclick = move(Number(el.dataset.left), -1)));
  document.querySelectorAll("[data-right]").forEach((el) => (el.onclick = move(Number(el.dataset.right), 1)));
  document.querySelectorAll("[data-drop]").forEach((el) => (el.onclick = async () => {
    P.slide = 0; P.layer = -1;
    await postSave({ drop: Number(el.dataset.drop) }, true);
  }));
  document.querySelectorAll("[name=ps-fmt]").forEach((el) => (el.onchange = () => postSave({ format: el.value }, true)));
  document.querySelectorAll("[name=ps-fit]").forEach((el) => (el.onchange = () => { s.fit = el.value; slidesChanged(true); }));
  document.querySelectorAll("[data-sl]").forEach((el) => (el.oninput = () => { s[el.dataset.sl] = Number(el.value); slidesChanged(false); }));
  // texts and icons
  const addLayer = (l) => { s.layers.push(l); P.layer = s.layers.length - 1; slidesChanged(true); };
  const ph = v.photos.find((x) => x.day === s.day && x.key === s.key) || {};
  $("#ps-addname").onclick = () => addLayer({ kind: "text", text: ph.sci ? `${ph.name}\n${ph.sci}` : ph.name || "", x: 0.5, y: 0.88, size: 0.05, color: "light", style: "serif_bold", band: true });
  $("#ps-addtext").onclick = () => addLayer({ kind: "text", text: t("Your text"), x: 0.5, y: 0.12, size: 0.055, color: "light", style: "serif_bold", band: false });
  $("#ps-addicon").onchange = (e) => { if (e.target.value) addLayer({ kind: "icon", icon: e.target.value, x: 0.9, y: 0.08, size: 0.1, color: "light" }); };
  document.querySelectorAll("[data-sel]").forEach((el) => (el.onclick = () => { const k = Number(el.dataset.sel); P.layer = P.layer === k ? -1 : k; drawPosts(); }));
  document.querySelectorAll("[data-del]").forEach((el) => (el.onclick = () => { s.layers.splice(Number(el.dataset.del), 1); P.layer = -1; slidesChanged(true); }));
  document.querySelectorAll("[data-lk]").forEach((el) => {
    const l = s.layers[Number(el.dataset.lk)], f = el.dataset.f;
    const take = () => { l[f] = el.type === "checkbox" ? el.checked : el.type === "range" ? Number(el.value) : el.value; slidesChanged(false); };
    if (el.tagName === "TEXTAREA" || el.type === "range") el.oninput = take; else el.onchange = take;
  });
  const img = $("#ps-img");
  img.classList.toggle("placing", P.layer >= 0);
  img.onclick = (e) => {
    if (P.layer < 0) return;
    const r = img.getBoundingClientRect();
    const l = s.layers[P.layer];
    l.x = Math.round(((e.clientX - r.left) / r.width) * 1000) / 1000;
    l.y = Math.round(((e.clientY - r.top) / r.height) * 1000) / 1000;
    slidesChanged(false);
  };
  }
  // caption, date, status
  const cap = $("#ps-cap");
  cap.oninput = () => {
    const n = (cap.value.match(/(^|[^\w])#\w/g) || []).length;
    $("#ps-capn").textContent = t("{n} of {max} characters · {h} of {hmax} hashtags", { n: cap.value.length, max: v.caption_max, h: n, hmax: v.hashtags_max });
  };
  cap.onchange = () => postSave({ caption: cap.value }, false);
  $("#ps-copy").onclick = async () => {
    try { await navigator.clipboard.writeText(cap.value); toast(t("Caption copied.")); }
    catch { cap.select(); toast(t("Selected: press Cmd+C or Ctrl+C")); }
  };
  $("#ps-recap").onclick = () => postSave({ reset_caption: true }, true);
  $("#ps-hide").onchange = (e) => postSave({ hide_place: e.target.checked, reset_caption: true }, true);
  $("#ps-when").onchange = (e) => postSave({ when: e.target.value }, true);
  if ($("#ps-nowhen")) $("#ps-nowhen").onclick = () => postSave({ when: "" }, true);
  $("#ps-status").onchange = (e) => postSave({ status: e.target.value }, true);
  $("#ps-save").onclick = async () => {
    try {
      clearTimeout(postTimer);
      await api(`/api/posts/${p.id}`, { slides: p.slides, caption: cap.value });
      const r = await api(`/api/posts/${p.id}/save`, {});
      toast(t("Images saved: {n}. The caption is in the same folder.", { n: r.files.length }));
      await renderPosts();
    } catch (e) { fail(e); }
  };
  if ($("#ps-open")) $("#ps-open").onclick = async () => { try { await api(`/api/posts/${p.id}/open`, {}); } catch (e) { fail(e); } };
  $("#ps-remove").onclick = async () => {
    if (!confirm(t("Remove this post from the list? Saved images stay in their folder."))) return;
    try { await api(`/api/posts/${p.id}/remove`, {}); P.cur = null; await renderPosts(); } catch (e) { fail(e); }
  };
}

// ---------- Use with AI: Claude and other assistants that speak MCP (studio/mcp_server.py) ----------

const MCPB_URL = "https://github.com/AldreyTC/natviu-studio/releases/latest/download/natviu-studio.mcpb";

async function renderAI() {
  const st = await api("/api/state");
  // The installed program tells its own path; from the source code, the usual Mac place is shown.
  // The installed program runs with --mcp; from the source code, its own Python runs the module.
  const cmd = st.program ? `claude mcp add natviu-studio -- "${st.program}" --mcp`
    : `claude mcp add natviu-studio -e PYTHONPATH="${st.source}" -- "${st.python}" -m studio mcp`;
  const asks = [
    t("How many species did I photograph on the 12th?"),
    t("Show me the best photo of the kingfisher."),
    t("Give 5 stars to DSC01234 and DSC01240."),
    t("Accept all the species suggestions of yesterday."),
    t("Export today's 5-star photos for WikiAves."),
    t("Make the book with 4 photos a page."),
  ];
  const can = [
    [t("Only reads"), t("List expeditions and days, summarise a day, list photos and scenes, look at a photo, compare with your eBird checklists, follow a long task.")],
    [t("Changes files, after your OK"), t("Organise the card (and undo it), identify a day, confirm species, give stars or discard, write the .xmp, export JPEGs, build the eBird import file, make the book, make posts, save their images and send them to your cloud.")],
    [t("Left with you"), t("Publishing on eBird, WikiAves (with the browser extension) and iNaturalist, and anything that deletes.")],
  ];
  // Ready-made requests, by where the assistant runs (the cloud is in cloud/, see its README)
  const ideas = [
    [t("To install your cloud and the Telegram bot"), t("In Claude Code, or another assistant that can use a terminal on your computer."), [
      t("Install my Natviu Studio cloud on my Cloudflare account, following cloud/README.md in github.com/AldreyTC/natviu-studio, one step at a time. Never ask me to paste a key or token in the chat: run the “wrangler secret put” command and let me type it in the terminal."),
      t("Help me create my Telegram bot for the Natviu Studio cloud (part 2 of cloud/README.md) and send a test reminder."),
      t("Guide me screen by screen to give my cloud access to my Instagram and Facebook Page (part 3 of cloud/README.md). Explain each permission before I grant it."),
      t("Connect my Natviu Studio cloud to the Claude app on my phone (part 4 of cloud/README.md)."),
    ]],
    [t("On the computer, with Studio"), t("Claude Desktop or Claude Code with Studio's extension (below)."), [
      t("Make a carousel post with my best 5-star photos of yesterday, one per species, for Saturday at 9 am."),
      t("Look at my posts with no date and suggest a week of posting, one a day at 6 pm. Show me the plan before changing anything."),
      t("Send this week's posts to my cloud as Telegram reminders."),
      t("Save the images of every post that is ready."),
    ]],
    [t("On the phone, with your cloud"), t("The Claude app, after you add your cloud as a connector (part 4 of cloud/README.md)."), [
      t("What do I post this week?"),
      t("Move the kingfisher post to Saturday at 9 am."),
      t("Approve this week's posts to go out by themselves."),
      t("I already posted today's post: mark it as posted."),
    ]],
  ];
  $("#screen").innerHTML = `<div class="layout"><main class="main ai">
    <div><div class="r">${h(t("Use with AI"))}</div><h2>${h(t("Ask in plain words instead of clicking"))}</h2>
      <p class="lead">${h(t("Studio works with Claude and other AI assistants. You ask; the assistant uses Studio for you, the same way these screens do."))}</p></div>

    <div class="card">
      <h3>${h(t("What you can ask"))}</h3>
      <ul class="asks">${asks.map((a) => `<li>“${h(a)}”</li>`).join("")}</ul>
    </div>

    <div class="card">
      <h3>${h(t("Ideas: AI on the computer, in the cloud and on the phone"))}</h3>
      ${ideas.map(([title, where, list]) => `<div class="idea"><b>${h(title)}</b><div class="muted small2">${h(where)}</div>
        <ul class="asks">${list.map((a) => `<li><span>“${h(a)}”</span> <button class="b small" type="button" data-copy="${h(a)}">${h(t("Copy"))}</button></li>`).join("")}</ul></div>`).join("")}
    </div>

    <div class="card support">
      <h3>${h(t("Safe by design"))}</h3>
      <ul class="safe">
        <li>${h(t("Your photos stay on your computer. The assistant gets text, and a small preview with no location only when it looks at one photo."))}</li>
        <li>${h(t("Every change waits for your OK: the assistant first shows the plan (what changes, how many files, where) and asks."))}</li>
        <li>${h(t("Nothing is deleted, every move can be undone, and your own .xmp files are never changed."))}</li>
        <li>${h(t("If Studio is open, the assistant works on the same expedition you see here."))}</li>
      </ul>
    </div>

    <div class="card">
      <h3>${h(t("Claude Desktop: one click"))}</h3>
      <p>${h(t("Download the extension and open it: Claude Desktop asks to install it. Then, in a new chat, ask about your photos."))}</p>
      <div class="btns"><a class="b p" href="${MCPB_URL}" target="_blank" rel="noopener">${h(t("Download the Claude extension"))}</a></div>
      <div class="muted small2">${t("Get Claude Desktop: {link}.", { link: `<a href="https://claude.ai/download" target="_blank" rel="noopener">claude.ai/download</a>` })}</div>
    </div>

    <div class="card">
      <h3>${h(t("Claude Code and other assistants"))}</h3>
      <p>${h(t("Studio connects through MCP (Model Context Protocol), the way AI assistants use programs. Add it with this command:"))}</p>
      <div class="cmdline"><code id="ai-cmd">${h(cmd)}</code><button class="b small" type="button" id="ai-copy">${h(t("Copy"))}</button></div>
      <div class="muted small2">${h(t("From the source code: python -m studio mcp (Python 3.10 or newer)."))}</div>
    </div>

    <div class="card">
      <h3>${h(t("What the assistant can do"))}</h3>
      <table class="credits wrap"><tbody>${can.map(([k, v]) => `<tr><td><b>${h(k)}</b></td><td>${h(v)}</td></tr>`).join("")}</tbody></table>
    </div>
  </main></div>`;
  document.querySelectorAll("[data-copy]").forEach((b) => (b.onclick = async () => {
    try { await navigator.clipboard.writeText(b.dataset.copy); b.textContent = t("Copied"); setTimeout(() => (b.textContent = t("Copy")), 2000); }
    catch { toast(b.dataset.copy); }
  }));
  $("#ai-copy").onclick = async () => {
    try { await navigator.clipboard.writeText(cmd); $("#ai-copy").textContent = t("Copied"); }
    catch {          // no clipboard here (some windows block it): select the text for the user to copy
      const r = document.createRange(); r.selectNodeContents($("#ai-cmd")); getSelection().removeAllRanges(); getSelection().addRange(r);
      $("#ai-copy").textContent = t("Selected: press Cmd+C or Ctrl+C");
    }
  };
}

// ---------- About: licence, credits, the Natviu family, support ----------

const SUPPORT_URL = "https://natviu.org/apoiar";
const LEGAL_URL = "https://natviu.org/studio/";

function renderAbout() {
  const link = (url, text) => `<a href="${url}" target="_blank" rel="noopener">${h(text || url.replace(/^https:\/\//, ""))}</a>`;
  // What Studio uses: the models and lists it downloads first, then the programs it is built on.
  const credits = [
    [t("Find the bird and the person"), "YOLOv8m (Ultralytics)", "AGPL-3.0"],
    [t("Find the faces"), "YuNet (OpenCV Zoo)", "MIT"],
    [t("Eyes open or closed"), "open-closed-eye-0001 (Intel Open Model Zoo)", "Apache-2.0"],
    [t("Suggest the species"), "BioCLIP (Imageomics)", "MIT"],
    [t("Develop the RAW"), "LightCraft", "MIT / Apache-2.0"],
    [t("AI noise reduction"), "RawNIND", "GPL-3.0"],
    [t("Bird names"), t("eBird taxonomy (Cornell Lab of Ornithology), through the Natviu API"), t("eBird terms of use")],
    [t("Other animals"), t("iNaturalist species lists, prepared for the Auvis app"), t("iNaturalist terms of use")],
    [t("Read the RAW"), "rawpy · LibRaw", "MIT · LGPL-2.1 / CDDL-1.0"],
    [t("Images"), "Pillow · OpenCV · NumPy", "MIT-CMU · Apache-2.0 · BSD-3-Clause"],
    [t("Run the models"), "PyTorch · open_clip · Transformers", "BSD-3-Clause · MIT · Apache-2.0"],
    [t("The interface"), "FastAPI · Uvicorn · pywebview", "MIT · BSD-3-Clause · BSD-3-Clause"],
    [t("Photo data"), "ExifRead · PyYAML", "BSD-3-Clause · MIT"],
    [t("Tablet QR code"), "segno", "BSD-3-Clause"],
    [t("AI assistants (MCP)"), "MCP Python SDK", "MIT"],
  ];
  const family = [
    ["Portal Natviu", "https://natviu.org", t("News, equipment, events and videos about birdwatching and nature photography, always with credit and a link to the original source.")],
    ["Auvis", "", t("A free educational app to learn the birds by their calls.")],
    ["Avistur", "https://avistur.com/roteiros", t("Plan a trip by what you want to see: birdwatching itineraries, with the guides and agencies who lead them.")],
    ["Natviu Studio", "https://natviu.org/studio/", t("This program: from the memory card to eBird, WikiAves and the expedition book.")],
  ];
  $("#screen").innerHTML = `<div class="layout"><main class="main about">
    <div><div class="r">${h(t("About"))}</div><h2>Natviu Studio ${h(S.version || "")}</h2>
      <p class="lead">${h(t("A free, open-source photo workflow for birders. Your photos stay on your computer."))}</p></div>

    <div class="card support">
      <h3>${h(t("Help keep it free"))}</h3>
      <p>${h(t("Natviu, Auvis, Avistur and Studio are free, with no ads, and can be used without signing up. If Studio saves you hours after a trip, help us keep the whole Natviu ecosystem going: contributions pay for servers, databases, narrations and app store accounts. They unlock nothing: everything stays free for everyone."))}</p>
      <div class="btns"><a class="b p" href="${SUPPORT_URL}" target="_blank" rel="noopener">${h(t("Support Natviu"))}</a></div>
    </div>

    <div class="card">
      <h3>${h(t("The Natviu ecosystem"))}</h3>
      <p>${h(t("A family of tools made just for birdwatchers: to learn the birds, follow the news, plan the trip and take care of the photos."))}</p>
      <div class="family">${family.map(([name, url, text]) => `<div class="fam"><div class="famname">${url ? link(url, name) : h(name)}</div><div class="muted">${h(text)}</div></div>`).join("")}</div>
      <div class="muted small2">${t("More about birdwatching trips: {link}.", { link: link("https://natviu.org/aviturismo") })}</div>
    </div>

    <div class="card">
      <h3>${h(t("Licence"))}</h3>
      <p>${h(t("Natviu Studio is free software under the GNU General Public License, version 3 (GPL-3.0). You may use it, study it, share it and change it; if you share a changed version, share its code under the same licence. It comes with no warranty."))}</p>
      <div class="muted small2">${t("Source code: {code} · Licence text: {lic}", { code: link("https://github.com/AldreyTC/natviu-studio"), lic: link("https://github.com/AldreyTC/natviu-studio/blob/main/LICENSE", "LICENSE") })}</div>
    </div>

    <div class="card">
      <h3>${h(t("Credits"))}</h3>
      <p class="muted">${h(t("Studio stands on the work of many people. The models and lists are downloaded the first time they are needed; none comes inside the program."))}</p>
      <table class="credits"><thead><tr><th>${h(t("Job"))}</th><th>${h(t("Component"))}</th><th>${h(t("Licence"))}</th></tr></thead>
        <tbody>${credits.map(([job, what, lic]) => `<tr><td>${h(job)}</td><td>${h(what)}</td><td>${h(lic)}</td></tr>`).join("")}</tbody></table>
      <div class="muted small2">${h(t("The book uses a font already on your computer (Georgia, Arial or DejaVu)."))}</div>
    </div>

    <div class="muted small2">${t("Made by {natviu} · {mail}", { natviu: link("https://natviu.org", "Natviu"), mail: `<a href="mailto:contato@natviu.org">contato@natviu.org</a>` })}
      · ${link(LEGAL_URL + (S.lang === "pt" ? "pt/termos.html" : "terms.html"), t("Terms of use"))}
      · ${link(LEGAL_URL + (S.lang === "pt" ? "pt/privacidade.html" : "privacy.html"), t("Privacy policy"))}</div>
  </main></div>`;
  $("#foot").innerHTML = `<span>${h(t("Photos stay on your computer. Nothing is deleted: rejects go to the _to_delete folder."))}</span>`;
}

// ---------- start ----------

async function render() {
  frame();
  $("#foot").innerHTML = `<span>${h(t("Photos stay on your computer. Nothing is deleted: rejects go to the _to_delete folder."))}</span>`;
  if (screen() === "inat") { await renderInatFolder(); return; }
  if (S.sheet && !shownTabs().some(([id]) => id === screen())) { location.hash = "#library"; return; }
  if (screen() === "folders") await renderFolders();
  else if (screen() === "library") await renderLibrary();
  else if (screen() === "identify") await renderIdentify();
  else if (screen() === "develop") await renderDevelop();
  else if (screen() === "checklists") await renderChecklists();
  else if (screen() === "publish") await renderPublish();
  else if (screen() === "book") await renderBook();
  else if (screen() === "posts") await renderPosts();
  else if (screen() === "ai") await renderAI();
  else if (screen() === "about") renderAbout();
  else await renderOrganize();
}

window.addEventListener("hashchange", render);
(async () => {
  try {
    const st = await api("/api/state");
    S.version = st.version || "";
    apply(st);
    S.tab.on = (await api("/api/tablet")).on;
  } catch (e) { fail(e); return; }
  tabletWatch();
  await render();
  if (S.job && S.job.running) watchJob(() => render());
})();
