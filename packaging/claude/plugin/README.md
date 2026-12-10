# Natviu Studio for Claude

Ask Claude about your bird photos in [Natviu Studio](https://natviu.org/studio/), a free,
open-source photo workflow for birders: *"how many species did I photograph on the 12th?"*,
*"show me the best photo of the kingfisher"*, *"give 5 stars to these three"*, *"export today's 5★
for WikiAves"*, *"make the book with 4 photos a page"*.

## Before you install

This plugin is a small connector. **It needs Natviu Studio installed on the same computer**
(free download at <https://natviu.org/studio/>, Mac with Apple silicon or Windows). Without it,
Claude gets a single tool that explains how to install Studio.

## What the plugin runs

- `launcher.js` (in this folder, plain Node.js, no dependencies) is the only thing Claude starts.
- The launcher looks for Natviu Studio and starts its MCP server over stdio, in this order:
  1. the program in `NATVIU_STUDIO_PROGRAM`, if set;
  2. Studio's source code in `NATVIU_STUDIO_SOURCE` (with `NATVIU_STUDIO_PYTHON` or the folder's
     `.venv`), for developers;
  3. the installed program: on Mac `/Applications/Natviu Studio.app` or `~/Applications/Natviu Studio.app`;
     on Windows `%LOCALAPPDATA%\Programs\Natviu Studio` or `%ProgramFiles%\Natviu Studio`.
- The installed program is signed (Mac: Developer ID, notarised by Apple). Its source code is in
  [`studio/`](https://github.com/AldreyTC/natviu-studio/tree/main/studio), and the MCP server is
  [`studio/mcp_server.py`](https://github.com/AldreyTC/natviu-studio/blob/main/studio/mcp_server.py).
- The MCP server talks only to Studio on your own computer (`127.0.0.1`, port 8765), or runs
  Studio's engine inside itself when Studio is not open.

## What Claude can do

| Tools | Changes files? |
|---|---|
| List expeditions and days, summarise a day, list photos and scenes, look at one photo, compare with your eBird checklists, follow a long task, list social posts | No |
| Organise the memory card (with undo), identify a day's birds, confirm species, give stars or discard, write `.xmp` files, export JPEGs, build the eBird import file, make the book, prepare social posts | Yes, only after your OK |
| Send a post or campaign to **your own** cloud | Yes, only after your OK |

Every tool that changes something works in two steps. Claude first shows the plan (what changes,
how many files, where) and asks you. Only after your yes is anything done. Nothing is deleted:
discarded photos are only marked, older files go to a `_to_delete` folder, and moves keep an undo
log. Publishing on eBird or WikiAves is left to you, with Studio's browser extension.

## What leaves your computer

- **Your photos stay on your computer.** Claude receives text, and a small preview (400 px or
  1024 px, without location or other metadata) only when it asks to look at one photo.
- **First identification:** Studio downloads its models and species lists once (from Natviu's
  servers, GitHub, Hugging Face and Intel's OpenVINO storage). Only the files are fetched; nothing
  about you or your photos is sent.
- **Your own cloud (optional):** `send_post_to_cloud` and `send_campaign_to_cloud` send a post's
  images, caption, date and time to the cloud *you* set up in Studio's Posts tab. From there it
  reminds you on Telegram or, once you approve it on your phone, posts on Instagram and Facebook.
  Nothing is sent unless you set up that cloud and say yes to the plan.
- Natviu receives no data about you through this plugin.

## Privacy

Full privacy policy: <https://natviu.org/studio/privacy.html> (Portuguese:
<https://natviu.org/studio/pt/privacidade.html>). Terms of use: <https://natviu.org/studio/terms.html>.

## Support

Questions and problems: <https://github.com/AldreyTC/natviu-studio/issues> or
<contato@natviu.org>.

## License

GPL-3.0, like Natviu Studio.
