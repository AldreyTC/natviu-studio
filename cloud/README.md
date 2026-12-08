# Natviu Studio · Cloud

Your own small service for posts, on your own Cloudflare account. The free plan is enough for one
person.

Studio stays on your computer. It organises, develops, sends to eBird, WikiAves and iNaturalist, and
makes the posts. Only the finished posts come here: the images, the caption, and the date and time.
From then on:

- **On the phone:** the cloud's own page shows your agenda. You can change the date, time or
  caption, approve a post, or mark it as posted.
- **On Telegram:** at the time of a post, your bot sends you the images and the caption, ready to
  copy, with the buttons "Já postei" and "+1 hora". Send `/agenda` to see the next posts.
- **Instagram and Facebook (optional):** once you approve a post on the phone, the cloud posts it at
  the time, then tells you on Telegram.
- **Claude (optional):** add the cloud as a connector in the Claude app on your phone. Then you can
  ask "what do I post this week?" or "move the toucan post to Saturday at 9".

Nothing is deleted. A post taken off the agenda only changes its status, and its images stay
stored.

> Easiest way: ask an AI assistant with a terminal, such as Claude Code, to do these steps with you.
> Studio's "Use with AI" screen has ready-made requests. Never paste a key or token into a chat:
> type them only where a step says so.

## 1. Install (once, about 15 minutes)

You need a free Cloudflare account, and Node.js on the computer (nodejs.org, the LTS version).
Open a terminal in this `cloud` folder:

```bash
npx wrangler login
```

Create the agenda's database and the images' storage. Each command prints an `id`: put each one
in `wrangler.toml`, in place of the matching `PUT-THE-ID-…` text.

```bash
npx wrangler d1 create natviu-studio-cloud
```

```bash
npx wrangler kv namespace create IMAGES
```

Create the tables:

```bash
npx wrangler d1 execute natviu-studio-cloud --remote --file schema.sql
```

Make your key. It is like a password, used by Studio and by the phone page. The first command
shows a new random key; the second asks you to paste it, and nothing shows while you paste.

```bash
openssl rand -hex 24
```

```bash
npx wrangler secret put STUDIO_KEY
```

Publish:

```bash
npx wrangler deploy
```

It prints the cloud's address, `https://natviu-studio-cloud.<your-name>.workers.dev`.

**In Studio:** open Posts › Cloud, paste the address and the key, then click "Connect" ("Conectar"). On the
phone, open the same address, enter the key once, and add the page to your home screen.

## 2. Telegram reminders (optional, 5 minutes)

1. In Telegram, talk to **@BotFather**: `/newbot`, pick a name. It gives you the bot's **token**.
2. Talk to **@userinfobot**: it tells you your **id**, which is a number.
3. Send any message to your new bot, so it is allowed to write to you.
4. Save both in the cloud:

```bash
npx wrangler secret put TELEGRAM_TOKEN
```

```bash
npx wrangler secret put TELEGRAM_CHAT
```

5. On the phone page, tap "Test Telegram" ("Testar o Telegram"), then "Turn on the Telegram buttons"
   ("Ligar os botões do Telegram").

## 3. Posting by itself on Instagram and Facebook (optional, the longest part)

Meta only lets apps post to a **professional Instagram account linked to a Facebook Page**. You
also need your own app on developers.facebook.com, for your own accounts only, so no Meta review is
needed.

This part is the most technical. In Studio, "Use with AI" has a ready request to have the assistant
guide you screen by screen.

1. developers.facebook.com › My Apps › Create app. Add the use cases for Instagram (content
   publishing) and Pages.
2. In the Graph API Explorer, get a token with these permissions: `instagram_basic`,
   `instagram_content_publish`, `pages_show_list`, `pages_read_engagement` and `pages_manage_posts`.
   Exchange it for a long-lived token, then read your Page's token from `me/accounts`. A Page token
   made from a long-lived token does not expire.
3. Find the ids:
   - the Page's `id` comes from `me/accounts`;
   - the Instagram account's id comes from `<page id>?fields=instagram_business_account`.
4. Put both ids in `wrangler.toml` (`FB_PAGE_ID`, `IG_USER_ID`). Then:

```bash
npx wrangler secret put META_TOKEN
```

```bash
npx wrangler deploy
```

From then on, "Post by itself" ("Postar sozinho") can be chosen in Studio and on the phone. A post only goes out by
itself after you tap "Approve" ("Aprovar") on the phone. "Post now" ("Postar agora") posts at once, after you confirm.

Meta's limits: JPEG only, up to 10 images per carousel, caption up to 2,200 characters with up to
30 hashtags, and 50 posts a day on Instagram.

## 4. Claude on the phone (optional)

Make a second secret, different from the key:

```bash
openssl rand -hex 24
```

```bash
npx wrangler secret put MCP_SECRET
```

In the Claude app, go to Settings › Connectors › Add custom connector and use the address
`https://natviu-studio-cloud.<your-name>.workers.dev/mcp/<MCP_SECRET>`. Anyone with this address
can see and change your agenda, so keep it to yourself. To revoke it, put a new `MCP_SECRET`.

The connector has three tools: `list_posts`, `update_post` and `post_now`. Claude is told to ask
you before changing or posting anything.

## Test on the computer

Make a `.dev.vars` file with test values; it is never committed. It can point `TELEGRAM_API_BASE`
and `META_GRAPH_BASE` at a fake server. Then:

```bash
npx wrangler d1 execute natviu-studio-cloud --local --file schema.sql
```

```bash
npx wrangler dev --test-scheduled
```

Open `http://127.0.0.1:8787/__scheduled` to run the clock once.
