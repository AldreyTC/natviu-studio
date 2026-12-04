# Getting started (developers)

There is no installer yet. Today Studio runs from the command line. **Work on copies of your
photos.** Messages come in English or Portuguese: add `--lang en` or `--lang pt` before the step,
or set `STUDIO_LANG`.

## 1. Install

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install -r requirements.txt
```

Install the [LightCraft](https://github.com/storytold/lightcraft) command-line tool (0.22.0) to
export JPEGs. If it is not on your `PATH`, set `STUDIO_LIGHTCRAFT` to its location.

## 2. Describe the expedition

Copy `examples/expedition.yaml` and fill in the name, region, dates, destination folder and card
folders. To build the itinerary from your eBird data, download "My eBird Data" from eBird and run:

```bash
.venv/bin/python -m studio itinerary MyEBirdData.csv --start 2030-01-10 --end 2030-01-11
```

Paste the output into the sheet.

## 3. Organise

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

## 4. Process a day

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
The new Library interface will write them; for now they are written by hand.

The species list for identification (`species_list` in the sheet) is not bundled yet; see
[decisions](decisions.md).
