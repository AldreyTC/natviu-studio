# Decisions

Project decisions taken by the maintainer (Aldrey Cruz, Natviu). A newer decision overrides an
older one.

## 2026-12-04

| # | Topic | Decision |
|---|---|---|
| D1 | Licence | GPL-3.0 |
| D2 | Bird detector | **YOLOv8m** (AGPL-3.0, compatible with GPL-3.0) with the new main-bird rule. It scored 90.4% in the [phase 0 test](phase0-tests.md). RT-DETR (Apache-2.0) stays available as an alternative in `rules/detector.yaml` |
| D3 | Where the interface runs | On the user's computer: the installed engine serves the interface to the browser |
| D4 | Repository | New and public, `AldreyTC/natviu-studio`, separate from the other Natviu products |
| D5 | Dark theme | Yes |
| D6 | Installer signing | Decide in phase 6 |
| — | Language | The program in English and Portuguese, like natviu.org. Code, Git documentation and commits in English |
| — | Cameras | Sony, Canon and Nikon (`.ARW`, `.CR2`, `.CR3`, `.NEF`) |
| — | Itinerary | The user types it in the interface or imports the eBird export (`MyEBirdData.csv`) with a start and an end date |
| — | Species names | The same base as Natviu's Auvis app (eBird taxonomy with names in 9 languages). If something is missing, add an endpoint for Studio to the Natviu API |
| — | Commit e-mail | `contato@natviu.org` |

## 2026-12-05

| # | Topic | Decision |
|---|---|---|
| D7 | Species suggestion | The model looks at all the species of the country first; then the species on the user's eBird checklists of that day weigh more, at any time of the day (the checklist is often created later). The checklists are a reference, not a filter. With no checklist on the day, the name stays "species pending" until the user confirms |
| D8 | "Rename" in phase 2 | The RAW never changes name. Studio shows the name the edited JPEG will get; the file is named in phase 3 |
| D9 | Tablet review | A second server, off by default, with only the review, on the Wi-Fi address, behind a 6-digit code. The main server stays on `127.0.0.1`. Plain HTTP: home Wi-Fi only (a certificate would make every tablet show a warning) |
| D10 | Checklists from photos | Protocol Incidental and "all observations reported" N: a list of photographed species is not a complete count. Studio writes the eBird import file and the user uploads it; nothing is sent to eBird automatically. Species pending stay out |
| D11 | Photos that are not of a bird | BioCLIP suggests the group (reptile, butterfly, mammal, amphibian) with the Auvis lists; the user can also pick landscape, fungus, plant or other, or type any name. Never named as a bird; never on eBird. Snakes: the group, never the species |

### Notes

- **Species names.** The Natviu API already returns a country's species list with local names
  (`GET /api/ebird/species/BR?locale=pt_BR`, 3 s, tested 2026-12-04). A state list
  (`/api/ebird/species/BR-PA`) timed out the same day because it depends on the live eBird API.
  In phase 2, Studio keeps a local copy so it works offline. Check the terms of use of the eBird
  taxonomy and of the Wikidata names before release.

## 2026-12-06

| # | Topic | Decision |
|---|---|---|
| D12 | Stars per scene | Rate the whole scene 1 to 4, then promote some 4 to 5. A scene with only poor photos gets exactly one 5 (the species may be a lifer). A scene with good photos can have up to 5 five-star photos, chosen by different poses; many good photos in one pose give only one. Never leave stars only on the first photos of a scene. A scene where every photo was rejected is ignored |
| D13 | Checklist re-ranks candidates | When the model returns several species, check each against the checklists of that place and day. A listed candidate with probability of 30% or more gets the boost and can beat a first choice that is not listed |
| D14 | Publishing | eBird: the extension attaches photos on the checklist's media page in the user's own browser (the eBird API only reads). WikiAves: its terms forbid bots and mass operations, so the extension only fills in and the user clicks every send and save. Only 5★ photos with the species confirmed by the user; never places with captive birds; at most 2 per species per checklist (eBird) or per day (WikiAves); every photo sent is logged and never offered again |

## 2026-12-08

| # | Topic | Decision |
|---|---|---|
| D15 | Organising is optional | The first screen is Folders: the user finds the photos as in a file browser and chooses what to do. Any folder can be opened as a work without moving a file (`layout: folder`); the days come from the date inside each file. Studio writes only its `_studio` folder inside it |
| D16 | Independent steps | Organise, stars, species and Develop do not depend on one another. What a step needs first either runs by itself (finding the bird before stars or species) or is asked for on the spot (the country before species). Develop needs no stars. Notes given before organising follow the photos |
| D17 | Itinerary | Two ways, side by side: choose the eBird spreadsheet (imported at once, with help on how to download it) or type it. The fields open on the right side of Organise. Overrides the 2026-12-04 wording |
| D18 | Other photographers | A work says what its photos are of: birds and nature (default), travel, event or wedding. Steps that only make sense for nature are hidden in the others. Automatic stars for the others: D19 |
| D19 | Stars for people and travel | Travel and event works get automatic stars from their own measure and rules (`rules/stars_people.yaml`): sharpness of the main faces and of the eyes (else of the person, else of the sharpest part of the frame), lost light, a face cut by the edge, and the best of each burst. They go from 1 to 4: the 5 stars stay with the photographer, because the moment and the expression are not measured. Each camera is compared with its own best of the day. Faces are found by YuNet (OpenCV Zoo, MIT), run by OpenCV on the computer; no face is recognised or stored. Closed eyes (open-closed-eye-0001, Intel Open Model Zoo, Apache-2.0, also run by OpenCV) hold a photo at 3 stars and put it after the open-eyed frames of its burst; it is a hint, since a laugh or a kiss close the eyes on purpose. The Library says why each photo got its automatic stars. With no automatic 5 stars, the RAW photos with 4 stars are the ones marked for Develop in these works; a photo that is only a JPEG gets stars but is not developed. Bird works rate exactly as before |

## 2026-12-10

| # | Topic | Decision |
|---|---|---|
| D20 | The checklist of the photo's time is the reference | Overrides D7's "at any time of the day" and extends D13. The model identifies first. Studio takes the eBird checklists covering the time of the photo (20-minute margin; none: all the day's lists). If the model's first choice is not on them, it looks there for the same genus, then the same popular name (the same family alone is not enough), and suggests the one found, however low its probability; with more than one, the most likely for the model, marked as a doubt. The review screen shows both: "Model: X 90% · On your checklist: Y (or Z)". A species taken from the list is never written in a file name before the user confirms it. The decision is always the user's |

## 2026-12-29

| # | Topic | Decision |
|---|---|---|
| D21 | Publishing depends on nothing | Asked by the photographer: every step, publishing included, must work on photos that were organised, chosen and edited elsewhere. First destination: iNaturalist, which has an official API. "Send this folder to iNaturalist" opens no work and needs no stars, no Develop, no confirmed species and no eBird checklist: date and GPS come from inside each JPEG, the place of photos with no GPS is asked once for the folder, the species is optional (the iNaturalist community identifies) and one observation is one animal (photos close in time, grouped by `rules/publish.yaml › inaturalist › folder`; the user separates or joins). What was typed and what was sent live in the data folder, never beside the photos. The day-by-day Publish screen keeps its stricter rules (5★, developed, confirmed, never captive), because there Studio chooses the photos; here the user chose them. |
| D22 | A place stands in for a missing checklist | Identify never required a checklist, but with none it looked at the whole country. Now a day with no checklist asks for the state (eBird region, per day, kept in `_studio/<day>/where.json`) and the species ever recorded there weigh more (`region_weight`, 5; a checklist weighs 20). A reference, not a filter, and it never names a file by itself. The screen says that a checklist or the itinerary is better. The weight is a first guess: to be measured on the real 21-day trip. |
| D23 | eBird and WikiAves from any folder keep the two rules | A folder the user picked has no stars and was not developed here, so those two conditions are dropped. The other two stay, by the owner's decision: the species is named by the user for each observation (never a suggestion) and a captive animal is not published. eBird has no public upload API and WikiAves forbids bots, so both still go through the browser extension and the same queue (`publish_queue.json`); the folder's items carry `folder` and are served with no work open. What was sent is kept in Studio's own data folder, never beside the photos. |
| D24 | Organise and stars beyond the bird trip | Organise was hidden for events because it asked for country, state and itinerary. It now reuses the same sheet with other labels: kind of event or client (`country`), name of the event (`state`), and the parts of the day as time segments, each with its own folder (`folder` on the segment, which the library already reads). Stars: the bird rules stay as they are; a work may set `animals: any`, and the detector then also accepts the mammal classes it has (COCO). It is honest about the gap: no class for reptiles, amphibians, insects or monkeys. The stars thresholds were tuned on birds and are not re-measured for mammals. |

### Notes

- **Measured on a real 21-day trip** (1047 photos with the photographer's species). The first
  suggestion is right in 632 photos (618 before D20), and the right species is among the names on
  screen in 686 (625 before). A third step, the same family, was tried and removed: it brought more
  wrong look-alikes than right ones (608 and 696). Names written without confirmation are 92% right
  (91% before), but there are fewer of them (400 against 510), so more photos wait for a tap.
