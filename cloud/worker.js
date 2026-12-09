/**
 * Natviu Studio · Cloud (phase 8, stage 2): the user's own scheduling service, on their own
 * Cloudflare account (free plan). Studio stays on the computer (organise, develop, eBird, WikiAves,
 * iNaturalist, make the posts); only the finished posts come here.
 *
 *   Studio  ── "Send to the cloud" ─▶  this Worker  ── at the post's time ─▶  Telegram reminder
 *                                         │                                  or Instagram + Facebook
 *                                         └── phone page (/) and Claude connector (/mcp/<secret>)
 *
 * Storage: D1 (table posts, settings) and KV (the images, p/<post id>/<n>.jpg, and a video in parts
 * of up to 20 MB, p/<post id>/v<n>, because KV takes 25 MB a value; KV needs no card on the free
 * plan, R2 does). A post is images (a photo or a carousel) or one video (a Reel). Post ids are random,
 * so the image addresses cannot be guessed: Meta and Telegram download the images from /m/....
 * Nothing is deleted: "remove" only changes the status.
 *
 * Secrets (wrangler secret put …), never in this file:
 *   STUDIO_KEY       the key Studio, the phone page and the API use (Authorization: Bearer …)
 *   MCP_SECRET       the secret part of the Claude connector address (/mcp/<MCP_SECRET>); optional
 *   TELEGRAM_TOKEN   the bot's token from @BotFather; TELEGRAM_CHAT the user's chat id; optional
 *   META_TOKEN       a Page token with instagram_content_publish and pages_manage_posts; optional
 * Vars (wrangler.toml): IG_USER_ID, FB_PAGE_ID, GRAPH_VERSION; TELEGRAM_API_BASE and META_GRAPH_BASE
 * only for tests against fake servers.
 */
import PAGE from "./phone.html";

const STATUSES = ["ready", "approved", "posting", "posted", "failed", "removed"];
const MODES = ["remind", "auto"];
const TARGETS = ["instagram", "facebook"];

// ---------- small helpers ----------

const json = (data, status = 200, extra = {}) =>
  new Response(JSON.stringify(data), { status, headers: { "content-type": "application/json; charset=utf-8", ...extra } });
const now = () => new Date().toISOString();
const esc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

async function sha(s) {
  const b = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s));
  return [...new Uint8Array(b)].map((x) => x.toString(16).padStart(2, "0")).join("");
}

/** Constant-time comparison of two strings (through their hashes). */
async function same(a, b) {
  if (!a || !b) return false;
  const [x, y] = [await sha(a), await sha(b)];
  let d = 0;
  for (let i = 0; i < x.length; i++) d |= x.charCodeAt(i) ^ y.charCodeAt(i);
  return d === 0;
}

async function authorised(req, env) {
  const h = req.headers.get("authorization") || "";
  return !!env.STUDIO_KEY && (await same(h.replace(/^Bearer\s+/i, ""), env.STUDIO_KEY));
}

async function setting(env, key, value) {
  if (value === undefined) {
    const r = await env.DB.prepare("SELECT value FROM settings WHERE key = ?").bind(key).first();
    return r ? r.value : null;
  }
  await env.DB.prepare("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value")
    .bind(key, value).run();
}

/** Where Meta and Telegram download the images: this Worker's own address (saved on each visit). */
async function base(env) {
  return env.PUBLIC_URL || (await setting(env, "origin")) || "";
}

const row = (r) => r && {
  id: r.id, title: r.title, caption: r.caption, when: r.when_utc, status: r.status, mode: r.mode,
  targets: JSON.parse(r.targets || "[]"), slides: r.slides, video: !!r.video_parts, reminded: !!r.reminded,
  result: JSON.parse(r.result || "{}"), error: r.error || "", created: r.created, updated: r.updated,
};

async function getPost(env, id) {
  return row(await env.DB.prepare("SELECT * FROM posts WHERE id = ?").bind(id).first());
}

async function listPosts(env, all = false) {
  const q = all ? "SELECT * FROM posts ORDER BY when_utc IS NULL, when_utc, created"
    : "SELECT * FROM posts WHERE status NOT IN ('removed', 'posted') ORDER BY when_utc IS NULL, when_utc, created";
  return (await env.DB.prepare(q).all()).results.map(row);
}

function checkWhen(w) {
  if (w === null || w === "") return null;
  if (!/(Z|[+-]\d\d:?\d\d)$/i.test(String(w))) throw new Error("the date needs a time zone, e.g. 2026-12-20T09:00:00-03:00");
  const d = new Date(w);
  if (isNaN(d)) throw new Error("bad date");
  return d.toISOString();
}

/** Changes the user (phone, Claude, Studio) may make to a post. */
async function updatePost(env, id, ch) {
  const p = await getPost(env, id);
  if (!p) throw new Error("not found");
  if (p.status === "posting") throw new Error("this post is being posted right now");
  if (p.status === "posted" && "status" in ch && ch.status !== "removed") throw new Error("this post was already posted");
  const set = [], val = [];
  if ("caption" in ch) {
    if (String(ch.caption).length > 2200) throw new Error("caption over 2200 characters");
    set.push("caption = ?"); val.push(String(ch.caption));
  }
  if ("when" in ch) {
    const w = checkWhen(ch.when);
    if (w !== p.when) { set.push("when_utc = ?", "reminded = 0"); val.push(w); }   // same time: no second reminder
  }
  if ("status" in ch) {
    if (!["ready", "approved", "posted", "removed"].includes(ch.status)) throw new Error("bad status");
    set.push("status = ?"); val.push(ch.status);
  }
  if ("mode" in ch) {
    if (!MODES.includes(ch.mode)) throw new Error("bad mode");
    set.push("mode = ?"); val.push(ch.mode);
  }
  if ("targets" in ch) {
    const t = (ch.targets || []).filter((x) => TARGETS.includes(x));
    set.push("targets = ?"); val.push(JSON.stringify(t));
  }
  if (!set.length) return p;
  set.push("updated = ?"); val.push(now());
  await env.DB.prepare(`UPDATE posts SET ${set.join(", ")} WHERE id = ?`).bind(...val, id).run();
  return getPost(env, id);
}

const imageUrls = async (env, p) => {
  const b = await base(env);
  return Array.from({ length: p.slides }, (_, i) => `${b}/m/${p.id}/${i + 1}.jpg`);
};
const videoUrl = async (env, p) => `${await base(env)}/m/${p.id}/video.mp4`;
const PART = 20 * 1024 * 1024;   // a video is kept in parts: KV takes up to 25 MB a value

/** The video of a post, served from its parts (with Range, which Meta's downloader may ask for). */
async function serveVideo(req, env, id) {
  const r = await env.DB.prepare("SELECT video_parts, video_size FROM posts WHERE id = ?").bind(id).first();
  if (!r || !r.video_parts) return new Response("", { status: 404 });
  const size = r.video_size;
  let start = 0, end = size - 1, status = 200;
  const m = (req.headers.get("range") || "").match(/^bytes=(\d*)-(\d*)$/);
  if (m && (m[1] || m[2])) {
    if (m[1]) { start = +m[1]; if (m[2]) end = Math.min(+m[2], size - 1); }
    else { start = Math.max(0, size - +m[2]); }
    if (start > end || start >= size) return new Response("", { status: 416, headers: { "content-range": `bytes */${size}` } });
    status = 206;
  }
  const first = Math.floor(start / PART), last = Math.floor(end / PART);
  const { readable, writable } = new FixedLengthStream(end - start + 1);
  (async () => {
    const w = writable.getWriter();
    try {
      for (let k = first; k <= last; k++) {
        const buf = new Uint8Array(await env.IMAGES.get(`p/${id}/v${k + 1}`, { type: "arrayBuffer" }));
        const a = k === first ? start - k * PART : 0, b = k === last ? end - k * PART + 1 : buf.length;
        await w.write(buf.subarray(a, b));
      }
      await w.close();
    } catch (e) { await w.abort(e); }
  })();
  const h = { "content-type": "video/mp4", "accept-ranges": "bytes", "cache-control": "public, max-age=300" };
  if (status === 206) h["content-range"] = `bytes ${start}-${end}/${size}`;
  return new Response(readable, { status, headers: h });
}

// ---------- Telegram ----------

const tgReady = (env) => !!(env.TELEGRAM_TOKEN && env.TELEGRAM_CHAT);

async function tg(env, method, body) {
  const r = await fetch(`${env.TELEGRAM_API_BASE || "https://api.telegram.org"}/bot${env.TELEGRAM_TOKEN}/${method}`, {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body),
  });
  const j = await r.json().catch(() => ({}));
  if (!j.ok) throw new Error(`Telegram ${method}: ${j.description || `HTTP ${r.status}`}`);   // never the URL: it has the token
  return j.result;
}

const tgSay = (env, text, keyboard) => tg(env, "sendMessage", {
  chat_id: env.TELEGRAM_CHAT, text, parse_mode: "HTML",
  link_preview_options: { is_disabled: true }, ...(keyboard && { reply_markup: { inline_keyboard: keyboard } }),
});

const when = (iso, tz) => iso ? new Date(iso).toLocaleString("pt-BR", { timeZone: tz || "America/Sao_Paulo", dateStyle: "short", timeStyle: "short" }) : "sem data";

/** The reminder: the images, then the caption alone (easy to copy), with the buttons. */
async function remind(env, p) {
  const urls = p.video ? [] : await imageUrls(env, p);
  if (p.video) await tg(env, "sendVideo", { chat_id: env.TELEGRAM_CHAT, video: await videoUrl(env, p) });
  else if (urls.length === 1) await tg(env, "sendPhoto", { chat_id: env.TELEGRAM_CHAT, photo: urls[0] });
  else await tg(env, "sendMediaGroup", { chat_id: env.TELEGRAM_CHAT, media: urls.slice(0, 10).map((u) => ({ type: "photo", media: u })) });
  await tgSay(env, `🕊 <b>Hora de postar:</b> ${esc(p.title)} (${esc(when(p.when, env.TIME_ZONE))})\nA legenda vem na próxima mensagem: toque nela para copiar.`);
  await tgSay(env, `<code>${esc(String(p.caption).slice(0, 4000))}</code>`, [[
    { text: "✅ Já postei", callback_data: `posted:${p.id}` },
    { text: "⏰ +1 hora", callback_data: `later:${p.id}` },
  ]]);
}

async function telegramWebhook(req, env) {
  if (!env.STUDIO_KEY || !(await same(req.headers.get("x-telegram-bot-api-secret-token") || "", await sha(`telegram:${env.STUDIO_KEY}`)))) {
    return new Response("no", { status: 403 });
  }
  const u = await req.json().catch(() => ({}));
  const chat = String(u.callback_query?.message?.chat?.id ?? u.message?.chat?.id ?? "");
  if (chat !== String(env.TELEGRAM_CHAT)) return json({ ok: true });    // only the user's own chat
  if (u.callback_query) {
    const [what, id] = String(u.callback_query.data || "").split(":");
    let answer = "";
    try {
      const p = await getPost(env, id);
      if (!p) answer = "Este post não está mais na agenda.";
      else if (what === "posted") { await updatePost(env, id, { status: "posted" }); answer = "Marcado como postado."; }
      else if (what === "later") {
        await updatePost(env, id, { when: new Date(Math.max(Date.now(), new Date(p.when || Date.now()).getTime()) + 3600e3).toISOString() });
        answer = "Lembro de novo daqui a 1 hora.";
      }
    } catch (e) { answer = `Não deu: ${e.message}`.slice(0, 190); }
    await tg(env, "answerCallbackQuery", { callback_query_id: u.callback_query.id, text: answer }).catch(() => {});
    return json({ ok: true });
  }
  const text = String(u.message?.text || "");
  if (text.startsWith("/agenda") || text.startsWith("/start")) {
    const ps = (await listPosts(env)).filter((p) => !["posted", "removed"].includes(p.status)).slice(0, 15);
    await tgSay(env, ps.length
      ? "<b>Próximos posts</b>\n" + ps.map((p) => `• ${esc(when(p.when, env.TIME_ZONE))} · ${esc(p.title)} · ${p.mode === "auto" ? (p.status === "approved" ? "posta sozinho" : "falta aprovar") : "lembrete"}`).join("\n")
      : "Nenhum post na agenda.");
  }
  return json({ ok: true });
}

// ---------- Meta (Instagram and the Facebook Page) ----------

const metaReady = (env) => !!(env.META_TOKEN && (env.IG_USER_ID || env.FB_PAGE_ID));

async function graph(env, path, params, method = "POST") {
  const G = `${env.META_GRAPH_BASE || "https://graph.facebook.com"}/${env.GRAPH_VERSION || "v27.0"}`;
  const body = new URLSearchParams(params || {});
  const url = method === "GET" ? `${G}/${path}?${body}` : `${G}/${path}`;
  const r = await fetch(url, {
    method, body: method === "POST" ? body : undefined,
    headers: { authorization: `Bearer ${env.META_TOKEN}`, ...(method === "POST" && { "content-type": "application/x-www-form-urlencoded" }) },
  });
  const j = await r.json().catch(() => ({}));
  if (!r.ok || j.error) throw new Error(`Meta: ${j.error?.error_user_msg || j.error?.message || `HTTP ${r.status}`}`);
  return j;
}

async function ready(env, id, video = false) {
  // an image is ready in seconds; Instagram takes a minute or more to process a video
  for (let i = 0; i < (video ? 40 : 15); i++) {
    const { status_code, status } = await graph(env, id, { fields: "status_code,status" }, "GET");
    if (status_code === "FINISHED" || status_code === "PUBLISHED") return;
    if (status_code === "ERROR" || status_code === "EXPIRED") throw new Error(`Instagram refused the ${video ? "video" : "image"}: ${status || status_code}`);
    await new Promise((ok) => setTimeout(ok, video && status_code === "IN_PROGRESS" ? 8000 : 3000));
  }
  throw new Error("Instagram took too long");
}

async function reelToInstagram(env, url, caption) {
  const box = (await graph(env, `${env.IG_USER_ID}/media`, { media_type: "REELS", video_url: url, caption, share_to_feed: "true" })).id;
  await ready(env, box, true);
  const { id } = await graph(env, `${env.IG_USER_ID}/media_publish`, { creation_id: box });
  const { permalink } = await graph(env, id, { fields: "permalink" }, "GET").catch(() => ({}));
  return { id, link: permalink || null };
}

async function videoToFacebook(env, url, caption) {
  const { id } = await graph(env, `${env.FB_PAGE_ID}/videos`, { file_url: url, description: caption });
  return { id, link: `https://www.facebook.com/${env.FB_PAGE_ID}/videos/${id}` };
}

async function toInstagram(env, urls, caption) {
  const ig = env.IG_USER_ID;
  let box;
  if (urls.length === 1) box = (await graph(env, `${ig}/media`, { image_url: urls[0], caption })).id;
  else {
    const kids = [];
    for (const u of urls) {
      const { id } = await graph(env, `${ig}/media`, { image_url: u, is_carousel_item: "true" });
      await ready(env, id);
      kids.push(id);
    }
    box = (await graph(env, `${ig}/media`, { media_type: "CAROUSEL", children: kids.join(","), caption })).id;
  }
  await ready(env, box);
  const { id } = await graph(env, `${ig}/media_publish`, { creation_id: box });
  const { permalink } = await graph(env, id, { fields: "permalink" }, "GET").catch(() => ({}));
  return { id, link: permalink || null };
}

async function toFacebook(env, urls, caption) {
  const page = env.FB_PAGE_ID;
  let post;
  if (urls.length === 1) {
    const r = await graph(env, `${page}/photos`, { url: urls[0], message: caption });
    post = r.post_id || r.id;
  } else {
    const ids = [];
    for (const u of urls) ids.push((await graph(env, `${page}/photos`, { url: u, published: "false" })).id);
    const params = { message: caption };
    ids.forEach((id, i) => { params[`attached_media[${i}]`] = JSON.stringify({ media_fbid: id }); });
    post = (await graph(env, `${page}/feed`, params)).id;
  }
  const { permalink_url } = await graph(env, post, { fields: "permalink_url" }, "GET").catch(() => ({}));
  return { id: post, link: permalink_url || null };
}

/** Posts now on each target not done yet. A target already posted is never posted again. */
async function publish(env, id) {
  // "posting" for over 30 minutes: the last try died halfway; the targets already done are skipped below
  const stale = new Date(Date.now() - 30 * 60e3).toISOString();
  const claim = await env.DB.prepare(`UPDATE posts SET status = 'posting', updated = ? WHERE id = ?
      AND (status IN ('ready', 'approved', 'failed') OR (status = 'posting' AND updated < ?))`)
    .bind(now(), id, stale).run();
  if (!claim.meta.changes) throw new Error("this post is not waiting to be posted");
  const p = await getPost(env, id);
  if (!metaReady(env)) {
    await env.DB.prepare("UPDATE posts SET status = 'failed', error = ? WHERE id = ?").bind("Instagram/Facebook not set up in the cloud", id).run();
    if (tgReady(env)) await tgSay(env, `⚠️ <b>${esc(p.title)}</b> não foi postado: o Instagram e o Facebook não estão configurados na nuvem.`).catch(() => {});
    throw new Error("Instagram/Facebook not set up in the cloud");
  }
  const urls = p.video ? [await videoUrl(env, p)] : await imageUrls(env, p);
  const result = { ...p.result };
  const errors = p.targets.length ? [] : ["no Instagram or Facebook chosen for this post"];
  for (const t of p.targets) {
    if (result[t]?.id) continue;
    if (t === "instagram" && !env.IG_USER_ID) { errors.push("instagram: IG_USER_ID not set in the cloud"); continue; }
    if (t === "facebook" && !env.FB_PAGE_ID) { errors.push("facebook: FB_PAGE_ID not set in the cloud"); continue; }
    try {
      result[t] = p.video
        ? await (t === "instagram" ? reelToInstagram : videoToFacebook)(env, urls[0], p.caption)
        : await (t === "instagram" ? toInstagram : toFacebook)(env, urls, p.caption);
      // saved at once: if the Worker stops before the next target, this one is never posted twice
      await env.DB.prepare("UPDATE posts SET result = ?, updated = ? WHERE id = ?").bind(JSON.stringify(result), now(), id).run();
    }
    catch (e) { errors.push(`${t}: ${e.message}`); }
    await env.DB.prepare("UPDATE posts SET updated = ? WHERE id = ? AND status = 'posting'").bind(now(), id).run();
  }
  const status = errors.length ? "failed" : "posted";
  await env.DB.prepare("UPDATE posts SET status = ?, result = ?, error = ?, updated = ? WHERE id = ?")
    .bind(status, JSON.stringify(result), errors.join("; "), now(), id).run();
  if (tgReady(env)) {
    const links = Object.entries(result).map(([t, r]) => r.link ? `<a href="${esc(r.link)}">${t}</a>` : t).join(" · ");
    await tgSay(env, errors.length ? `⚠️ <b>${esc(p.title)}</b> não foi postado em tudo: ${esc(errors.join("; ").slice(0, 3000))}` : `✅ <b>${esc(p.title)}</b> postado: ${links}`).catch(() => {});
  }
  return getPost(env, id);
}

// ---------- the clock (cron, every 5 minutes) ----------

async function tick(env) {
  const t = now();
  const due = (await env.DB.prepare("SELECT * FROM posts WHERE when_utc IS NOT NULL AND when_utc <= ? AND status IN ('ready', 'approved')")
    .bind(t).all()).results.map(row);
  for (const p of due) {
    try {
      if (p.mode === "auto" && p.status === "approved") await publish(env, p.id);
      else if (!p.reminded && tgReady(env)) {
        const c = await env.DB.prepare("UPDATE posts SET reminded = 1 WHERE id = ? AND reminded = 0 AND status IN ('ready', 'approved')").bind(p.id).run();
        if (c.meta.changes === 1) await remind(env, p);
      }
    } catch (e) { console.log(`post ${p.id}: ${e.message}`); }
  }
}

// ---------- Studio sends a post (multipart: meta + images 1..n) ----------

async function receive(req, env) {
  const form = await req.formData();
  const meta = JSON.parse(form.get("meta") || "{}");
  const files = [];
  for (let i = 1; i <= 10; i++) { const f = form.get(`image${i}`); if (f) files.push(f); }
  const video = form.get("video");
  if (!files.length && !video) return json({ error: "no images" }, 400);
  if (video && files.length) return json({ error: "a video goes alone in its post" }, 400);
  if (video && video.size > 100 * 1024 * 1024) return json({ error: "video over 100 MB" }, 400);
  if (String(meta.caption || "").length > 2200) return json({ error: "caption over 2200 characters" }, 400);
  let id = String(meta.id || "");
  if (!id && meta.studio_id) {   // Studio never got the answer last time: the same post, not a second one
    const same = await env.DB.prepare("SELECT id FROM posts WHERE studio_id = ? AND status NOT IN ('removed') ORDER BY created DESC LIMIT 1")
      .bind(String(meta.studio_id)).first();
    if (same) id = same.id;
  }
  const old = id ? await getPost(env, id) : null;
  if (old && ["posting", "posted"].includes(old.status)) return json({ error: "already posted" }, 409);
  if (!old) id = crypto.randomUUID().replace(/-/g, "");
  if (files.some((f) => f.size > 8 * 1024 * 1024)) return json({ error: "image over 8 MB" }, 400);
  const targets = JSON.stringify((meta.targets || TARGETS).filter((x) => TARGETS.includes(x)));
  const mode = MODES.includes(meta.mode) ? meta.mode : "remind";
  const w = checkWhen(meta.when ?? null);
  if (old) {   // keeps it from being posted while the new images go in
    const hold = await env.DB.prepare("UPDATE posts SET status = 'ready', updated = ? WHERE id = ? AND status NOT IN ('posting', 'posted')").bind(now(), id).run();
    if (hold.meta.changes !== 1) return json({ error: "already posted" }, 409);
  }
  for (let i = 0; i < files.length; i++) await env.IMAGES.put(`p/${id}/${i + 1}.jpg`, await files[i].arrayBuffer());
  let parts = 0, size = 0;
  if (video) {
    const all = new Uint8Array(await video.arrayBuffer());
    size = all.length;
    for (let k = 0; k * PART < size; k++) { await env.IMAGES.put(`p/${id}/v${k + 1}`, all.subarray(k * PART, (k + 1) * PART)); parts++; }
  }
  // approved in Studio: it posts by itself at its time (no second approval on the phone)
  const status = mode === "auto" && meta.approved === true ? "approved" : "ready";
  if (old) {
    await env.DB.prepare(`UPDATE posts SET title = ?, caption = ?, when_utc = ?, slides = ?, video_parts = ?, video_size = ?, targets = ?, mode = ?,
        status = ?, reminded = 0, error = '', updated = ? WHERE id = ? AND status = 'ready'`)
      .bind(String(meta.title || ""), String(meta.caption || ""), w, files.length, parts, size, targets, mode, status, now(), id).run();
  } else {
    await env.DB.prepare(`INSERT INTO posts (id, studio_id, title, caption, when_utc, status, mode, targets, slides, video_parts, video_size, reminded, result, error, created, updated)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, '{}', '', ?, ?)`)
      .bind(id, String(meta.studio_id || ""), String(meta.title || ""), String(meta.caption || ""), w, status, mode, targets, files.length, parts, size, now(), now()).run();
  }
  return json(await getPost(env, id));
}

// ---------- Claude connector (MCP over HTTP, without sessions) ----------

const TOOLS = [
  { name: "list_posts", description: "The posts in the cloud agenda: date (UTC), status (ready, approved, posted, failed), mode (remind = Telegram reminder, auto = posted by itself once approved), title and caption.",
    inputSchema: { type: "object", properties: { all: { type: "boolean", description: "Include posted and removed ones." } } } },
  { name: "update_post", description: "Changes a post: when (ISO date and time with offset, e.g. 2026-12-20T09:00:00-03:00), caption, mode (remind or auto), status (ready, approved = may post by itself, posted = the user already posted it, removed). Always show the user the change and get their OK first.",
    inputSchema: { type: "object", required: ["id"], properties: { id: { type: "string" }, when: { type: "string" }, caption: { type: "string" }, mode: { type: "string", enum: MODES }, status: { type: "string", enum: ["ready", "approved", "posted", "removed"] } } } },
  { name: "post_now", description: "Posts it now on Instagram and Facebook, in the user's name and in public. Only after the user explicitly says yes to this post.",
    inputSchema: { type: "object", required: ["id"], properties: { id: { type: "string" } } } },
];

async function mcp(req, env) {
  if (req.method === "GET") return new Response("", { status: 405 });
  const m = await req.json().catch(() => null);
  if (!m) return json({ jsonrpc: "2.0", id: null, error: { code: -32700, message: "parse error" } }, 400);
  if (m.id === undefined) return new Response(null, { status: 202 });          // a notification
  const ok = (result) => json({ jsonrpc: "2.0", id: m.id, result });
  const text = (x) => ok({ content: [{ type: "text", text: typeof x === "string" ? x : JSON.stringify(x, null, 1) }] });
  try {
    if (m.method === "initialize") {
      return ok({ protocolVersion: m.params?.protocolVersion || "2025-06-18", capabilities: { tools: {} },
        serverInfo: { name: "natviu-studio-cloud", version: "0.1.0" },
        instructions: "The user's own post agenda (Natviu Studio · Cloud). Read freely; change, approve or post only after the user's OK." });
    }
    if (m.method === "ping") return ok({});
    if (m.method === "tools/list") return ok({ tools: TOOLS });
    if (m.method === "tools/call") {
      const a = m.params?.arguments || {};
      if (m.params?.name === "list_posts") return text((await listPosts(env, !!a.all)).map(({ result, ...p }) => p));
      if (m.params?.name === "update_post") { const { id, ...ch } = a; return text(await updatePost(env, id, ch)); }
      if (m.params?.name === "post_now") return text(await publish(env, a.id));
      return json({ jsonrpc: "2.0", id: m.id, error: { code: -32602, message: "unknown tool" } });
    }
    return json({ jsonrpc: "2.0", id: m.id, error: { code: -32601, message: "unknown method" } });
  } catch (e) {
    return ok({ isError: true, content: [{ type: "text", text: e.message }] });
  }
}

// ---------- routes ----------

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    const p = url.pathname;
    if (p === "/" || p === "/index.html") {
      return new Response(PAGE, { headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store",
        "content-security-policy": "default-src 'self'; img-src 'self' data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'" } });
    }
    const vid = p.match(/^\/m\/([0-9a-f]{32})\/video\.mp4$/);
    if (vid) return serveVideo(req, env, vid[1]);
    const img = p.match(/^\/m\/([0-9a-f]{32})\/(\d{1,2})\.jpg$/);
    if (img) {
      const o = await env.IMAGES.get(`p/${img[1]}/${img[2]}.jpg`, { type: "stream" });
      return o ? new Response(o, { headers: { "content-type": "image/jpeg", "cache-control": "public, max-age=300" } }) : new Response("", { status: 404 });
    }
    if (p === "/telegram" && req.method === "POST") return telegramWebhook(req, env);
    if (p.startsWith("/mcp/")) {
      if (!env.MCP_SECRET || !(await same(p.slice(5), env.MCP_SECRET))) return new Response("", { status: 404 });
      return mcp(req, env);
    }
    if (!p.startsWith("/api/")) return new Response("", { status: 404 });
    if (!(await authorised(req, env))) return json({ error: "wrong key" }, 401);
    if (!(await setting(env, "origin"))) await setting(env, "origin", url.origin);
    try {
      if (p === "/api/status") {
        return json({ telegram: tgReady(env), meta: metaReady(env), instagram: !!env.IG_USER_ID, facebook: !!env.FB_PAGE_ID,
          connector: !!env.MCP_SECRET, time: now(), version: "0.2.0", video: true });
      }
      if (p === "/api/posts" && req.method === "GET") return json({ posts: await listPosts(env, url.searchParams.has("all")) });
      if (p === "/api/posts" && req.method === "POST") return await receive(req, env);
      const one = p.match(/^\/api\/posts\/([0-9a-f]{32})(\/(publish))?$/);
      if (one && req.method === "POST" && one[3] === "publish") return json(await publish(env, one[1]));
      if (one && req.method === "PATCH") return json(await updatePost(env, one[1], await req.json()));
      if (p === "/api/telegram/test" && req.method === "POST") {
        if (!tgReady(env)) return json({ error: "Telegram not set up" }, 400);
        await tgSay(env, "🕊 Natviu Studio · Nuvem: o Telegram está ligado. Mande /agenda para ver os próximos posts.");
        return json({ ok: true });
      }
      if (p === "/api/telegram/connect" && req.method === "POST") {
        if (!tgReady(env)) return json({ error: "Telegram not set up" }, 400);
        await tg(env, "setWebhook", { url: `${url.origin}/telegram`, secret_token: await sha(`telegram:${env.STUDIO_KEY}`),
          allowed_updates: ["message", "callback_query"] });
        await tg(env, "setMyCommands", { commands: [{ command: "agenda", description: "Próximos posts" }] });
        return json({ ok: true });
      }
      return json({ error: "not found" }, 404);
    } catch (e) {
      return json({ error: e.message }, /not found/.test(e.message) ? 404 : 400);
    }
  },
  async scheduled(_ev, env, ctx) {
    ctx.waitUntil(tick(env));
  },
};
