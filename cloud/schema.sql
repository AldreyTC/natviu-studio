-- Natviu Studio · Cloud: the post agenda (D1). Nothing is deleted: "removed" is a status.
CREATE TABLE IF NOT EXISTS posts (
  id TEXT PRIMARY KEY,            -- random, 32 hex: also the images' address in KV (/m/<id>/<n>.jpg)
  studio_id TEXT,                 -- the post's id in Studio
  title TEXT NOT NULL DEFAULT '',
  caption TEXT NOT NULL DEFAULT '',
  when_utc TEXT,                  -- ISO date and time in UTC, or NULL (no date yet)
  status TEXT NOT NULL,           -- ready, approved, posting, posted, failed, removed
  mode TEXT NOT NULL,             -- remind (Telegram) or auto (Instagram/Facebook, once approved)
  targets TEXT NOT NULL,          -- JSON list: instagram, facebook
  slides INTEGER NOT NULL,        -- number of images (0 for a video)
  video_parts INTEGER NOT NULL DEFAULT 0,   -- a video's parts in KV (p/<id>/v1, v2…); 0: images
  video_size INTEGER NOT NULL DEFAULT 0,
  reminded INTEGER NOT NULL DEFAULT 0,
  result TEXT NOT NULL DEFAULT '{}',   -- JSON: {instagram: {id, link}, facebook: {...}}
  error TEXT NOT NULL DEFAULT '',
  created TEXT NOT NULL,
  updated TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS posts_when ON posts (status, when_utc);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);

-- Upgrading a cloud made before version 0.2.0 (videos): run once, then deploy.
--   npx wrangler d1 execute natviu-studio-cloud --remote --command "ALTER TABLE posts ADD COLUMN video_parts INTEGER NOT NULL DEFAULT 0; ALTER TABLE posts ADD COLUMN video_size INTEGER NOT NULL DEFAULT 0;"
