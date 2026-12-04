# Getting started (developers)

There is no installer yet. **Work on copies of your photos.** Messages come in English or
Portuguese: add `--lang en` or `--lang pt` before the step, or set `STUDIO_LANG`. In the browser
interface, the button at the top right switches the language.

## 1. Install

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install -r requirements.txt
```

Install the [LightCraft](https://github.com/storytold/lightcraft) command-line tool (0.22.0) to
export JPEGs. If it is not on your `PATH`, set `STUDIO_LIGHTCRAFT` to its location.

## 2. Open the interface

```bash
.venv/bin/python -m studio serve
```

The browser opens at `http://127.0.0.1:8765/`. The server only listens on this computer.

- **Organise:** the trip (country, state, first and last day), the photo folder, where to keep the
  expedition and the itinerary (typed, or imported from your eBird export). "Save and simulate the
  plan" reads the files and shows where each one goes; nothing moves until "Approve and organise".
  "Moves done" lists every run with an Undo button.
- **Library:** days, places of the day, thumbnails, large view, metadata and filters. Keys `1`–`5`
  give stars, `0` clears, `X` rejects, arrows move between photos. Stars, rejects, species and
  "landscape" are saved in the day's work folder (`review.json`, `species.json`, `subject.json`);
  RAW files and `.xmp` files are never touched.

The interface saves the expedition sheet in `<data>/expeditions/`. The steps below do the same from
the command line.

## 3. Describe the expedition (command line)

Copy `examples/expedition.yaml` and fill in the name, region, dates, destination folder and card
folders. To build the itinerary from your eBird data, download "My eBird Data" from eBird and run:

```bash
.venv/bin/python -m studio itinerary MyEBirdData.csv --start 2030-01-10 --end 2030-01-11
```

Paste the output into the sheet.

## 4. Organise (command line)

```bash
.venv/bin/python -m studio inventory my-trip.yaml
```

```bash
.venv/bin/python -m studio organize my-trip.yaml
```

Read the plan (`folder_plan.csv` in the working folder). Only when it is right:

```bash
.venv/bin/python -m studio organize my-trip.yaml --run
```

To put everything back, pass the log that was written:

```bash
.venv/bin/python -m studio undo ~/NatviuStudio/organize_log_<date-time>.csv
```

## 5. Process a day (command line, phase 2 and later)

```bash
.venv/bin/python -m studio ebird-import my-trip.yaml MyEBirdData.csv
```

```bash
.venv/bin/python -m studio triage my-trip.yaml --day 2030-01-10
```

```bash
.venv/bin/python -m studio identify my-trip.yaml --day 2030-01-10
```

```bash
.venv/bin/python -m studio rate my-trip.yaml --day 2030-01-10
```

```bash
.venv/bin/python -m studio edit my-trip.yaml --day 2030-01-10
```

```bash
.venv/bin/python -m studio export my-trip.yaml --day 2030-01-10
```

Export needs `subject.json` and `species.json` in the day's work folder (see `studio/export.py`).
The Library writes `species.json` and marks landscapes in `subject.json`; the bird boxes come from
triage.

The species list for identification (`species_list` in the sheet) is not bundled yet; see
[decisions](decisions.md).
