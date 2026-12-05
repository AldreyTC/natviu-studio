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
develop and export JPEGs. Give its location on the Develop screen, or set `STUDIO_LIGHTCRAFT`. The
RawNIND noise model is optional (`LIGHTCRAFT_DENOISE_MODELS`, or the field on the same screen).

## 2. Open the interface

```bash
.venv/bin/python -m studio serve
```

The browser opens at `http://127.0.0.1:8765/`. The server only listens on this computer.

To review from a tablet or phone on the same Wi-Fi, click **Tablet** at the top of the screen and
then **Turn on**. Scan the QR code with the tablet, or type the address shown and the 6-digit code.
The first time, the Mac may ask whether Python may accept incoming connections: choose Allow. Turn it
off when you are done. Use it on your home Wi-Fi, not on a public one.

- **Organise:** the trip (country, state, first and last day), the photo folder, where to keep the
  expedition and the itinerary (typed, or imported from your eBird export). "Save and simulate the
  plan" reads the files and shows where each one goes; nothing moves until "Approve and organise".
  "Moves done" lists every run with an Undo button.
- **Library:** days, places of the day, thumbnails, large view, metadata and filters. Keys `1`–`5`
  give stars, `0` clears, `X` rejects, arrows move between photos. Stars, rejects, species and
  "landscape" are saved in the day's work folder (`review.json`, `species.json`, `subject.json`);
  RAW files and `.xmp` files are never touched.
- **Identify:** pick a day and press "Identify and rate this day". Studio finds the birds, groups the
  bursts, suggests the species and gives stars. The first run downloads the models and the species
  names of the country. Each scene shows the suggestion, whether it is on your eBird checklists of
  that day, other options and the name the edited photo will get. Confirm, pick another option or
  type a species. "Write stars and species to the .xmp" writes only new `.xmp` files or ones Studio
  wrote before; yours are never changed.
- **Develop:** the day's 5★ photos (or 4★ and 5★). Studio measures the light on the bird and crops
  around it; move exposure, highlights, shadows or whites and the photo is rendered again in a few
  seconds. `B` shows the camera's own image. Copy and paste settings, or apply them to the whole
  burst. "Export the day" writes the full-size JPEG in `Edited/` and the copies you tick (WikiAves up
  to 8 MB, eBird 2400 px, custom). About 15 s per photo on a Mac.
- **eBird checklists:** compares the day's photos with your eBird checklists ("My eBird Data"
  export; "Read again" after you download it again). For each checklist it lists the species you
  photographed but did not report, with a link to open it on eBird. Photos outside every checklist
  are grouped into outings: tick them and "Build the eBird file". Upload the file yourself on eBird
  (Submit › Import data › eBird Record Format); eBird asks you to confirm the place and the species.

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

## 5. Process a day (command line)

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
.venv/bin/python -m studio rate my-trip.yaml --day 2030-01-10 --write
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

Identification needs the country: Studio takes it from your eBird checklists or from the country
name. If it does not know the name, type the two-letter code (for example `BR`) as the country, or
add `country_code: BR` to the sheet.
