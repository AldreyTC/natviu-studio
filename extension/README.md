# Natviu Studio · browser extension (Chrome and Edge)

Publishes the photos you approved in Natviu Studio's **Publish** screen, or in **Publish this folder**
(any folder of finished JPEGs). It talks only to Studio on
your own computer (`127.0.0.1:8765`), works in your own browser where you are already logged in, and
never sees a password.

- **eBird.** Open the media page of a checklist (`ebird.org/checklist/S…/media`). A "Natviu Studio"
  box lists the approved photos of that checklist. Click **Attach**: each photo goes to its species,
  one at a time. A photo is marked as sent only after its file name shows on the page. A species
  that is not on the checklist is skipped (add it on eBird first). Nothing else of the checklist is
  changed.
- **WikiAves.** Its terms forbid bots and mass operations, so the extension only fills in. On the
  upload page it puts up to 13 approved files in the file field; you tick the terms and click
  "Enviar Arquivos" yourself, then "I clicked Enviar" in the box. On each photo's edit page it can
  fill in the species name; you pick it in WikiAves' list and save.

## Install (once)

1. Chrome: `chrome://extensions` (Edge: `edge://extensions`).
2. Turn on **Developer mode**.
3. **Load unpacked** › choose this `extension` folder.
4. Keep Studio open while publishing.

Tested on 2026-12-06 with practice pages that copy the structure of both sites (species headings
with a file field each; a multi-file upload field), not yet on the real sites.
