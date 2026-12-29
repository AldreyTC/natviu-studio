# Natviu Studio

**Free, open-source photo workflow for birders.** From the memory card to eBird and WikiAves:
organise folders, suggest the species, rate, batch-edit, export JPEGs, build checklists and help
you publish. For Mac and Windows, with the interface in your web browser. Your photos never leave
your computer.

> **Status: under construction (phases 1 to 5 built, in test). Not ready for everyday use yet.**
> The browser interface starts at Folders: find your photos and choose what to do with them
> (organise, give stars, identify, develop). Organising is optional (`python -m studio serve`). The engine accepts Sony (`.ARW`), Canon (`.CR2`, `.CR3`) and Nikon
> (`.NEF`) RAW files; Sony was tested with real photos, Canon and Nikon with sample files. Nothing
> has been tested on Windows. See the [roadmap](ROADMAP.md).

Project page: <https://aldreytc.github.io/natviu-studio/> (English) · <https://aldreytc.github.io/natviu-studio/pt/> (Português)

## What it will do

| Step | What happens |
|---|---|
| **Folders** | Looks around your computer like a file browser and opens any folder as it is. Nothing is moved; each step runs on its own |
| **Organise** | Optional. Reads the card, proposes a folder plan by country › state › place › date (from your itinerary or your eBird checklists), moves only after your OK, and can undo everything |
| **Identify** | Finds the bird in each frame, groups bursts, and suggests the species. The species on your eBird checklists of that day weigh more |
| **Rate** | Stars by sharpness, eye in focus, whole bird and bird size. You fix only the exceptions. Travel and event photos: 1 to 4 stars from sharp faces, open eyes, light and the best of each burst; the 5 stars are yours |
| **Develop** | Automatic exposure measured on the bird, a crop that never cuts the bird, AI noise reduction from ISO 1600 |
| **Export** | JPEGs sized for WikiAves (up to 8 MB), eBird or your own use |
| **Checklists** | Groups photos by place and time and builds the eBird import file for new checklists |
| **Publish** | A browser extension fills eBird and WikiAves in your own account, batch by batch, after your approval |
| **Publish a folder** | Any folder of finished JPEGs, with nothing needed before: one observation per animal, date and place read from each file. iNaturalist (species optional, sent by Studio), eBird and WikiAves (species named by you, never captive, through the browser extension). "Make a post" starts an Instagram post from the same folder |
| **Review on a tablet** | Rate and confirm species from a tablet on the same Wi-Fi |

## Ground rules

- **Nothing is ever deleted.** Rejects go to `_to_delete/`.
- **Nothing is moved or renamed without your OK.** The full plan (source → destination) comes
  first, every move is logged, and every move can be undone.
- **Each `.xmp` stays with its RAW.** An `.xmp` the program did not create is never changed.
- **The original RAW keeps its name.**
- **Dates come from inside the file** (EXIF), never from folder or file names.
- **The species is a suggestion.** You confirm it.
- **Your photos stay on your computer.** No cloud service, no account, no paid AI required.
- **Rules live in plain-text YAML** (`rules/`), so advanced users can tune them.

## Use with Claude

Ask in plain words instead of clicking: *"how many species did I photograph on the 12th?"*,
*"show me the best photo of the kingfisher"*, *"give 5 stars to these three"*, *"export today's
5★ for WikiAves"*, *"make the book with 4 photos a page"*. Studio includes an MCP server (Model
Context Protocol), so Claude and other AI tools that speak MCP can use it.

- **Your photos stay on your computer.** The AI gets text, and a small preview (400 px, no
  location or other metadata) only when it asks to look at one frame.
- **Every change waits for your OK.** Claude first shows the plan (what changes, how many files,
  where) and asks; only then is anything done. Nothing is deleted, moves keep their undo log, and
  your own `.xmp` files are never changed: the same rules as the screens.
- **Left out on purpose:** publishing on eBird and WikiAves (you do it, with the browser
  extension), and anything that deletes.

**Claude Desktop (one click).** Install Natviu Studio, download `natviu-studio.mcpb` from the
[latest release](https://github.com/AldreyTC/natviu-studio/releases/latest) and double-click it;
Claude Desktop asks to install the extension. If Studio is open, Claude works with the same
expedition you see on the screen.

**Claude Code.** The plugin is in [`packaging/claude/plugin`](packaging/claude/plugin) (try it with
`claude --plugin-dir packaging/claude/plugin`; it needs Node). Or add the server yourself:

```bash
claude mcp add natviu-studio -- "/Applications/Natviu Studio.app/Contents/MacOS/Natviu Studio" --mcp
```

From the source code (Python 3.10 or newer, with `requirements.txt` installed):

```bash
claude mcp add natviu-studio -- /path/to/natviu-studio/.venv/bin/python -m studio mcp
```

| What Claude can do | Changes files? |
|---|---|
| List expeditions and days; summarise a day; list photos and scenes; look at a photo; compare with your eBird checklists; follow a long task | No |
| Organise the card (and undo); identify a day; confirm species; give stars or discard; write the `.xmp`; export JPEGs; build the eBird import file; make the book | Yes, after your OK |

Developers: the server is [`studio/mcp_server.py`](studio/mcp_server.py) (official MCP Python SDK,
stdio). It talks to the open Studio on `127.0.0.1:8765` (`STUDIO_PORT`) or, when none is open,
runs the same API inside itself. Build the Desktop extension with `sh packaging/claude/build.sh`.

## Repository layout

| Folder | What it is |
|---|---|
| `studio/` | The engine, in Python |
| `studio/locales/` | Interface text in other languages (Portuguese) |
| `rules/` | Rules as YAML: names, stars, editing, export, detector |
| `examples/` | A fictitious expedition sheet |
| `tests/` | Risk tests and the translation check |
| `docs/` | [Architecture](docs/architecture.md), [getting started](docs/getting-started.md), [decisions](docs/decisions.md), [phase 0 tests](docs/phase0-tests.md) and the project page |

**Languages.** The program speaks English and Portuguese (`--lang`, `STUDIO_LANG` or the computer's
language). The code and this documentation are in English.

## For developers

You need Python 3.9 or newer and the [LightCraft](https://github.com/storytold/lightcraft)
command-line tool to export JPEGs. See [getting started](docs/getting-started.md).

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install -r requirements.txt
```

```bash
.venv/bin/python -m studio serve
```

This opens the interface in your browser. `python -m studio --help` lists the command-line steps.

Working files (inventory, folder plan, logs, eBird checklists) go to `~/NatviuStudio`. Set the
`STUDIO_DATA` environment variable to use another folder.

## Components and licences

| Job | Component | Licence |
|---|---|---|
| Find the bird (and the person, in travel and event photos) | YOLOv8m via `ultralytics` (default); RT-DETR via `transformers` (alternative) | AGPL-3.0; Apache-2.0 |
| Find the faces (stars of travel and event photos) | YuNet, from the OpenCV Zoo, run by OpenCV | MIT |
| Eyes open or closed (same stars) | open-closed-eye-0001, from Intel's Open Model Zoo, run by OpenCV | Apache-2.0 |
| Suggest the species | BioCLIP | MIT (to be confirmed before release) |
| Develop the RAW | LightCraft | MIT or Apache-2.0 |
| Noise reduction (optional) | RawNIND model | GPL-3.0 |
| Species names | eBird taxonomy with names in 9 languages, served by the Natviu API | Terms to be checked before release |
| Other groups (reptiles, butterflies…) | iNaturalist species lists and names, prepared for Natviu's Auvis app | Terms to be checked before release |

Models are downloaded on first use. None is stored in this repository.

## Contributing

Ideas, bug reports and pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first.
Never attach real photos, checklists or file paths that reveal where you live.

## Licence

[GPL-3.0](LICENSE). Made by [Natviu](https://natviu.org) · contato@natviu.org
