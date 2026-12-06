// Natviu Studio extension · talks to Studio on this computer (127.0.0.1:8765) for the pages.
// Studio only answers this computer; the extension never sees a password or a cookie of the sites.
"use strict";
const STUDIO = "http://127.0.0.1:8765";

async function call(path, body) {
  const opt = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json", "X-Studio": "1" }, body: JSON.stringify(body),
  };
  const r = await fetch(STUDIO + path, opt);
  if (!r.ok) throw new Error(`Studio: ${r.status}`);
  return r;
}

function base64(buf) {
  const bytes = new Uint8Array(buf);
  let s = "";
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(s);
}

chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  (async () => {
    try {
      if (msg.type === "queue") {
        reply({ ok: true, data: await (await call(`/api/publish/queue?site=${encodeURIComponent(msg.site)}`)).json() });
      } else if (msg.type === "file") {
        const r = await call(`/api/publish/file/${encodeURIComponent(msg.id)}`);
        const cd = r.headers.get("content-disposition") || "";
        const name = (cd.match(/filename="?([^";]+)"?/) || [])[1] || `${msg.id.split(":").pop()}.jpg`;
        reply({ ok: true, name, data: base64(await r.arrayBuffer()) });
      } else if (msg.type === "done") {
        await call("/api/publish/done", { id: msg.id, target: msg.target || "" });
        reply({ ok: true });
      } else reply({ ok: false, error: "unknown" });
    } catch (e) {
      reply({ ok: false, error: String(e.message || e) });
    }
  })();
  return true;   // the reply comes later
});
