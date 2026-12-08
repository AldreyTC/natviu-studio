# Architecture

Natviu Studio has three parts.

**1. Engine (installed on the computer).** Does the heavy work: reads folders and RAW files, runs
the models, calls LightCraft, writes files. Python, in `studio/`. Models download on first use.

**2. Interface (in the browser).** Talks only to the engine on the same computer, which serves it.
Photos never leave the machine.
`python -m studio serve` starts it (`studio/app/`: a FastAPI server plus plain HTML, CSS and
JavaScript, no build step). It listens only on `127.0.0.1`, refuses other host names, and accepts
changes only with the `X-Studio` header, which other web sites cannot send.
*Status: Folders, Organise, Library, Identify, Develop, eBird checklists and Publish built.*

**Works.** Everything after choosing the photos runs on a *work*: a sheet in `<data>/expeditions/`
pointing at a folder. Two layouts (`studio/library.py`): an organised expedition (day folders
`…_YYYY-MM-DD` with `RAW` and `JPG`, what Organise builds) and a folder opened as it is
(`layout: folder`: photos at any depth, days from the date inside each file, kept in
`_studio/index.json`). `subject` says what the photos are of (`birds`, `travel`, `event`); steps
made for nature are hidden in the others. The Folders screen (`/api/browse`) only reads; its
thumbnails are cached in `<data>/cache/browse`.

**2b. Review from a tablet (`studio/app/tablet.py`, `static/review.*`).** Off until the user turns it
on. Then a second server listens on the computer's Wi-Fi address only (port 8766) and offers only the
review: days, thumbnails, stars, reject, species of the scenes, approve the day. Entry needs the
6-digit code shown on the computer (also in a QR code); a correct code gives the device a random
token in an HttpOnly, SameSite=Strict cookie. After 8 wrong codes no code works until the computer
gives a new one. Host must be the IP address and port; changes need the `X-Studio` header. Both
servers write `review.json` and `species.json` under one lock. Turning it off stops the server and
forgets every device.

**3. Browser extension (publishing only, `extension/`).** Chrome and Edge, Manifest V3. Reads the
batch the user approved from Studio (`GET /api/publish/queue`, only on `127.0.0.1:8765`) and works in
the user's own logged-in browser: on eBird it attaches each photo to its species on the checklist's
media page; on WikiAves it only fills in files and species, because the site's terms forbid bots, and
the user clicks every send and save button. It reports each photo sent (`POST /api/publish/done`).
Studio never sees a password or a cookie of the sites.

## Languages

The program speaks English and Portuguese. Messages are written in English in the code, inside
`_("…")` (`studio/i18n.py`), and the Portuguese text lives in `studio/locales/pt.json`, keyed by the
English text. The language comes from `--lang`, the `STUDIO_LANG` variable, `language` in
`<data>/settings.json`, or the computer's language, in that order. Names that end up in the user's
archive and depend on the language (for example the `Edited`/`Editadas` folder) are in `rules/names.yaml`
as `{en: …, pt: …}`.

The browser interface uses the same catalogue: its texts are written in English inside `t("…")` in
`studio/app/static/app.js`, and the server sends the Portuguese catalogue to the page.

`python tests/check_translations.py` (Python and JavaScript) fails if a message has no Portuguese translation or its
placeholders differ.

## Pipeline

| Step | Command | Module | Reads | Writes |
|---|---|---|---|---|
| Interface | `serve` | `app/server.py` | everything below | `<data>/expeditions/*.yaml`, `settings.json`; in the Library and Identify `review.json`, `species.json`, `subject.json` |
| Itinerary from eBird | `itinerary` | `itinerary.py` | `MyEBirdData.csv` | itinerary (YAML) for the expedition sheet |
| Inventory | `inventory` | `inventory.py` | the card folders (read-only) | `inventory.csv` |
| Organise | `organize` | `organize.py` | inventory + itinerary | `folder_plan.csv`; with `--run`, moves files and logs `organize_log_*.csv` |
| Undo | `undo` | `organize.py` | an `organize_log_*.csv` | moves everything back |
| eBird checklists | `ebird-import` | `ebird_import.py` | `MyEBirdData.csv` | `ebird_checklists/<date>.json` |
| Triage | `triage` | `triage.py`, `detector.py`, `library.py` | the day folders (RAW previews) | `triage.csv`, crops, scenes, sharpness, sharpest spot, bird size, whole bird |
| Triage and Rate, travel and event works | `triage`, `rate` | `people.py`, `faces.py`, `detector.py` | the day folders (previews, upright) | `triage.csv` (face, person or scene; sharpness, eyes, light, scenes), `ratings.json` with stars 1 to 4 (`rules/stars_people.yaml`) |
| Identify | `identify` | `identify.py`, `species.py` | crops + country species + the day's checklists | `ids.json` (top 5 per scene) |
| Rate | `rate` | `rate.py` | triage + `ids.json` + `species.json` | `ratings.json`, `rating.csv`; with `--write`, `.xmp` (new or Studio's own only) |
| Brighten previews | `brighten` | `brighten.py` | previews | brighter previews for review |
| Edit | `edit` | `edit.py` | ratings + `review.json` | Camera Raw settings in `.xmp` written by Studio |
| Publish | (interface) | `publish.py`, `extension/` | 5★ exported JPEGs + `species.json` + the day's checklists + `captive_places` | `<data>/publish_queue.json` (approved batch), `_studio/publish_log.csv` (every photo sent, never repeated) |
| Develop and export | `export` | `develop.py`, `export.py` | RAW + `develop.json` + stars + species | full-size JPEG in `Edited/`, copies in `Exported/WikiAves`, `Exported/eBird`, `Exported/Custom`, via LightCraft; replaced JPEGs go to `_to_delete/` |

## Files and folders

- **Expedition sheet** (YAML, see `examples/expedition.yaml`): name, country, state, eBird region,
  start and end dates, destination folder, source folders and itinerary.
- **Working data**: `~/NatviuStudio`, or the folder in `STUDIO_DATA`.
- **Per-day work**: `<destination>/_studio/<date>/` (in a folder opened as it is, `<folder>/_studio/<date>/`;
  photos with no date inside the file go under `1900-01-01`).
- **Rules**: `rules/*.yaml` (names, stars, identify, editing, export, detector).
- **Species names**: `<data>/species/<CC>_<locale>.json`, downloaded once from the Natviu API, plus
  `<CC>_bioclip.npz` (the BioCLIP text vectors, so later runs are faster). Other groups (reptiles,
  butterflies, mammals, amphibians): `<data>/species/groups/<CC>-<group>.json`, `.vet` (BioCLIP
  vectors) and names, downloaded once from Natviu's Auvis lists. The user's group per photo:
  `<destination>/_studio/<date>/groups.json` (a photo not in it is a bird).
- **Accepted formats**: `studio/formats.py` (`.ARW`, `.CR2`, `.CR3`, `.NEF`, `.dng`, plus JPEG, HEIC,
  PNG and MP4/MOV video).
- **Codes, not sentences, in data files.** CSV and JSON files store codes (`move`, `review`,
  `no_date`, `likely`…); the interface translates them.

## Naming (from `rules/names.yaml`)

Hierarchy **country › state › place › date**: people remember the place when they search.

| Item | Pattern | Example |
|---|---|---|
| Expedition | `Country_State_YYYY-MM` | `Brasil_Exemplo_2030-01` |
| Day folder | `State_DayPlace_YYYY-MM-DD` | `Exemplo_Lagoa-Azul_2030-01-11` |
| Edited photo | `Species_Place_OriginalFile_ddmmyy.jpg` | `Species-name_Lagoa-Azul_IMG_0001_110130.jpg` |
| Original RAW | unchanged | keeps the link with its `.xmp` |

## Environment variables

| Variable | Use |
|---|---|
| `STUDIO_DATA` | Working data folder |
| `STUDIO_LANG` | `en` or `pt` |
| `STUDIO_DEVICE` | Force `cpu`, `mps` or `cuda` for the models |
| `STUDIO_LIGHTCRAFT` | Path to the LightCraft command-line tool |
