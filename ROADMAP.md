# Roadmap

Each phase ends with something a birder can try. Dates are not promised: this is a volunteer
project.

| Phase | What | Status |
|---|---|---|
| 0 | Foundation and risk tests | **Done** (2026-12-04) |
| 1 | Engine, Organise and Library | **Done** (2026-12-04) |
| 2 | Identify and rate | **Built, in test** (2026-12-05) |
| 3 | Develop and export JPEGs | **Built, in test** (2026-12-05) |
| 3b | Review from a tablet or phone | **Built, in test** (2026-12-05) |
| 4 | eBird checklists | **Built, in test** (2026-12-05) |
| 5 | Publish to eBird, WikiAves and iNaturalist | **Built, in test** (2026-12-06; iNaturalist 2026-12-08) |
| 6 | Installers and launch | **In progress**: Mac and Windows 0.6.0 published (2026-12-07) |
| 7 | Improvements and the expedition book | **In progress**: 11 of 13 items and the book's first version (2026-12-07) |
| 8 | Posts for Instagram and Facebook | **Stages 1 and 2 built, in test** (2026-12-08) |
| 9 | Start from any folder; steps that do not depend on Organise | **Stage 1 built, in test** (2026-12-08) |

## Phase 0 · Foundation and risk tests — done

- New repository with licence and README, carrying only reusable code from the personal pilot.
- Test 1: LightCraft and RawNIND on Windows (desk research).
- Test 2: new detector vs YOLOv8 on photos with checked boxes.
- Test 3: time per photo without a GPU.
- Results: [docs/phase0-tests.md](docs/phase0-tests.md). Decisions: [docs/decisions.md](docs/decisions.md).

## Phase 1 · Engine, Organise and Library — done

- [x] Accept Sony, Canon and Nikon RAW files. Canon (`.CR2`, `.CR3`) and Nikon (`.NEF`) checked on
      2026-12-05 with one sample file each from raw.pixls.us: date, camera and preview are read.
- [x] Build the itinerary from the eBird export between a start and an end date.
- [x] Engine that opens the interface in the browser (dark theme), in English and Portuguese.
- [x] Organise: choose the card folder, type or import the itinerary, show the source → destination
      plan, run it, undo it.
- [x] Library: days, places, thumbnails, large view, metadata, filters, stars from the keyboard.
- [x] Code in English; messages in English and Portuguese.
- **Done when:** a card folder becomes an organised expedition, and undo puts everything back.
  Checked on 2026-12-04 with 20 Sony test photos: organised through the interface, rated in the
  Library, then put back with Undo.
- Still open: anything on Windows (including the folder chooser); the Nikon lens name: read since phase 7.

## Phase 2 · Identify and rate — built, in test

- [x] Find the birds (YOLOv8m), group them into scenes and bursts (a gap over 10 s starts a new scene).
- [x] Suggest the species with BioCLIP among all the species of the country. The species on the
      user's eBird checklists of that day weigh more (any checklist of the day, at any time). The
      checklists are a reference, not a filter. With no checklist: the name stays "species pending"
      until the user confirms. A candidate of the model on the checklists with at least 30% (model
      alone) is chosen and named (rule of 2026-12-06; on the real trip 461 of 520 named photos right).
- [x] Local copy of the species names (Natviu API, eBird taxonomy), so it works offline after the
      first download. Names follow the interface language.
- [x] Photos that are not of a bird (`rules/groups.yaml`): the same crops are compared with the
      reptiles, butterflies, mammals and amphibians of the country (lists of Natviu's Auvis app, from
      iNaturalist). A scene that looks like another group shows "looks like: reptile" and that group's
      species. The user can also pick a group (landscape, fungus, plant, other…) or type any name. These
      photos get a file name and stars, but stay out of the eBird checklists. On the real 21-day trip:
      1 of 760 bird photos taken for another group; 23 of 31 photos of other animals found.
- [x] Review details asked by the photographer on 2026-12-05: stars and "discard" in the large scene
      view (keys 1–5, 0, X); a species search like the one in Natviu's Auvis app (no accents, words in
      any order: "rolinha p", "choca d agua"); "only this photo" to name two species inside one scene;
      a "Not a bird?" group list on every scene card.
- [x] Batch stars from four measures: sharpest spot on the bird (stands in for "eye in focus"),
      sharpness, bird size and whole bird. Each scene is rated as a whole (rule of 2026-12-06): every
      photo 1★ to 4★, then some 4★ become 5★. A scene with only poor photos gets exactly one 5★ (the
      species is recorded; it may be a lifer). A scene with good photos gets one 5★ per pose, up to
      5; poses are told apart by the BioCLIP vectors of the crops. On the real park day: 93 five-star
      photos instead of 35, every scene with at least one, 16 scenes with 2 or 3 different poses.
- [x] Identify screen: confirm, pick another option, type another species, accept all suggestions,
      see the name the edited photo will get, write stars and species to the `.xmp`.
- **Done when:** a full day comes out named and rated, and the user only fixes the exceptions.
  Checked on 2026-12-05 with the 20 Sony test photos and a test checklist: the checklist moved one
  suggestion to the right species (a teal), confirm and change worked, the `.xmp` files were written,
  and a `.xmp` made by the user stayed unchanged.
- Real day, 2026-12-05: 225 Sony photos of one park day with 2 eBird checklists (a copy, compared
  with the photographer's reviewed choices). It took 2 min 14 s on a Mac. A scene (photos less than
  10 s apart) is now split when the bird changes: one held macaws and then a cormorant, and the
  average had named the macaws "cormorant". After the split, every species Studio put in a file
  name was right (18 of 18). Of the 52 photos the photographer chose, the first suggestion was right
  for 34 and in the top 5 for 39. Right suggestions for captive birds in the park stayed "pending"
  because they were not on the checklists. Misses include an iguana, butterflies and a turtle.
  Stars: the same in 120 of 225 photos, at most one star apart in 188. Of the photographer's 52
  five-star photos, Studio gave 5★ to 21 and 4★ to 14.
- Still open: more days to tune the stars (the eye detector was measured in phase 7 and the weights changed). Telling birds from other
  animals: built (see above).
- Known limit: without visual AI, stars are less accurate. In the pilot, sharpness alone matched 64%
  of the photographer's picks.
- The RAW files keep their names. "Rename" means the name the edited JPEG gets in phase 3, shown here.

## Phase 3 · Develop and export JPEGs — built, in test

- [x] Automatic adjustment with LightCraft: light measured on the bird (up to three test renders),
      a crop that keeps the camera's shape and never cuts the bird (nearby birds are kept in), AI
      noise reduction from ISO 1600. A photo with the user's own `.xmp` keeps the user's light and crop.
- [x] Develop screen: exposure, highlights, shadows and whites beside the photo, before/after (key B),
      no-crop option, reset, copy and paste settings, apply to the burst.
- [x] JPEGs: full size in `Edited/`, plus copies for WikiAves (up to 8 MB), eBird (2400 px) and a
      custom size. A JPEG that is replaced goes to `_to_delete/`.
- [x] Settings kept per photo in `_studio/<day>/develop.json`: the automatic part is measured once,
      so a hand-adjusted photo comes out the same when exported again.
- **Done when:** a day's batch comes out edited, and a hand-adjusted photo keeps its settings when
  exported again. Checked on 2026-12-05: the 41 five-star photos of the real day were exported in 9 min 38 s (about 14 s each, none failed), with WikiAves copies of at most 7.7 MB and every bird whole in its crop. A photo adjusted by hand (shadows −40) was
  exported twice with the same settings.
- Preview after moving a slider: about 2.8 s on a Mac (1.4 s for LightCraft, plus a short wait so
  that it does not render on every step of the slider).
- Still open: Windows. Hand-drawn crop, contrast and colour: done in phase 7.

## Phase 3b · Review from a tablet or phone

- [x] Off until the user turns it on (Tablet button, top of the screen). Then a second, small server
      starts on the computer's Wi-Fi address (port 8766) and the screen shows its address, a QR code
      and a 6-digit code.
- [x] For review only: stars, reject, confirm or change the species of each scene, approve the day
      (accepts the remaining suggestions and marks the day as reviewed). Nothing is moved, exported or
      written to an `.xmp` from there.
- [x] Access protected by the code. After 8 wrong codes no code works until the computer gives a new
      one. Turning it off forgets every device. Plain HTTP: home Wi-Fi only.
- [x] What the tablet marks shows up on the computer within 3 seconds.
- **Done when:** a full day can be reviewed from a tablet and the ratings show up on the computer.
  Checked on 2026-12-05 with the real day (225 photos), at tablet and phone sizes in a browser:
  code, stars, reject, confirm, approve, and the computer's Library and Identify updated by
  themselves. Not yet tried on a real tablet or with the QR code scanned by a camera.
- Still open: Windows firewall (→ phase 7). The "not a bird" buttons: done in phase 7 (2026-12-07).

## Phase 4 · eBird checklists

- [x] Compare the day's photos with the user's checklists (from the "My eBird Data" export): a photo
      is inside a checklist when it was taken between its start and end, 20 minutes either side.
- [x] For each checklist: the species photographed but missing from it, with a link to open it on
      eBird and add them.
- [x] Photos with no checklist are grouped into outings (gap of 60 minutes or a new place).
- [x] eBird import file (eBird Record Format, no header row, no accents) for the outings the user
      ticks: protocol Incidental, "all observations reported" N, count = most birds in one photo.
      Studio never sends it: the user uploads it on eBird, which asks to confirm place and species.
- [x] eBird checklists screen; `studio checklists <sheet> --day … [--build]` on the command line.
- **Done when:** eBird accepts the file of a test checklist. Built and checked on 2026-12-05 with
  the real day: every photo fell inside the user's two checklists. With the evening checklist hidden,
  its 17 photos became one outing and the file came out right; with a species taken off the morning
  checklist, it was listed as missing. **Still to do:** upload one test file on eBird.
- Species with "species pending" are left out, never guessed.
- Checked on 2026-12-05 against a real 21-day trip (an eBird export of 807 checklists, 66 of them on
  the trip, and 760 photos whose species the photographer had confirmed):
  - itinerary: the 19 days with checklists came out with their times and hotspots; place names now
    keep the specific part of a hotspot ('Park--Trail A' → 'Trail-A') and drop coordinates, postal
    codes and region codes, so different trails of one park no longer get the same name;
  - 83% of the photographed species were on that day's checklists (with one day in a park with
    captive birds); 80% of the photos fell inside a checklist's time, the rest are outings;
  - Studio's first suggestion was right for 69% of the photos with the checklists, 52% without them;
    top 5: 87%. Names written without confirmation: 86% right at confidence 0.3, 90% at 0.5, 93% at
    0.7 (fewer photos named). Set to 0.5 (`name_min_confidence` in `rules/identify.yaml`).
- Species names typed in file-name form ('Choca-d-agua') are now recognised (hyphens and apostrophes
  are ignored when searching).

## Phase 5 · Publish — built, in test

- [x] Terms read on 2026-12-06. eBird (Cornell Lab terms of use, 2024; eBird API terms, 2021): no
      rule against using the site in your own logged-in browser; the API only reads, so photos can only
      be added on the checklist's media page. WikiAves (Termo de Uso v02, item 13.3) forbids bots and
      "operações massificadas", and photos of captive birds can get an account expelled. So the
      extension attaches photos on eBird, and on WikiAves it only fills in: the user ticks the terms
      and clicks every send and save button.
- [x] Publish screen (`publish.py`, `rules/publish.yaml`): only 5★ photos, developed, with the species
      confirmed by the user. eBird: each photo goes to the checklist whose time covers it (2 min
      margin) if its species is on it, at most 2 per species. WikiAves (Brazil): the best 2 of each
      species of the day. Places with captive birds are marked once and never published.
- [x] The user approves each batch. Every photo sent is logged (`_studio/publish_log.csv`) and never
      offered again; photos already sent by hand can be marked too.
- [x] Extension for Chrome and Edge (`extension/`). eBird: on the checklist's media page, "Attach"
      puts each photo in its species' field, one at a time, and logs it only after its file name shows
      on the page. WikiAves: puts up to 13 files in the upload field and fills in the species.
- Checked on 2026-12-06: on the real park day, with the park marked as captive, only the one wild
      photo taken during the hotel checklist was offered for eBird, as the photographer had done by
      hand. Approve, queue, file and log worked through Studio. The extension was tested on practice
      pages with the same structure as the two sites: each photo went to its species, a species
      missing from the page was skipped and not logged, and on WikiAves nothing was sent or ticked.
- **Done when:** a batch of 10 photos goes into each site without errors or duplicates. **Still to
  do:** the first real batch on eBird and on WikiAves, with the photographer watching.
- Not yet: the place on WikiAves (map or municipality) is still chosen by the user.
- [x] iNaturalist (`inaturalist.py`, 2026-12-08). iNaturalist has an official API that creates
      observations, so Studio sends directly, without the extension. The user pastes their own key from
      inaturalist.org/users/api_token (it lasts 24 hours; Studio keeps it in memory only). The same
      photos as eBird (5★, confirmed, never captive, never twice). One observation per bird: per
      species on each eBird checklist, the best photo plus others of the same scene. Place: the photo's
      GPS, else the checklist's place (1 km accuracy). Taxon by exact scientific name. An observation
      created whose photos failed is reused on the next send. Checked against a fake server (log,
      retry, nothing twice) and the real one (taxon lookup; a wrong key is refused). **Still to do:**
      the first real send, with the photographer watching. The recommended-practices page could not
      be read from here: check it before the first real send. Later: an OAuth app, so other users
      sign in instead of pasting a key.

## Phase 6 · Installers and launch

- Installers for Mac and Windows, downloading models on first use.
  - **Mac (in test):** `packaging/mac/build.sh` builds `Natviu Studio.app` and a 190 MB `.dmg`
    (Apple silicon only: torch no longer ships for Intel Macs). The program opens in a window of
    its own (`studio/desktop.py`, pywebview), downloads LightCraft (130 MB) on first launch and the
    detector and BioCLIP models on first use, into the data folder. `--selftest <photo.ARW>` checks
    RAW reading, detector, species model and LightCraft inside the built program. Still to do:
    a build on GitHub Actions. Version 0.6.0 is signed with the Developer ID, notarised by Apple and
    published as a GitHub release (`NatviuStudio-mac.dmg`), with a "Download for Mac" button on the page.
  - **Windows (in test):** built on GitHub Actions (`.github/workflows/installers.yml`):
    PyInstaller plus an Inno Setup installer (per user, desktop shortcut), self-test on the runner.
    Not signed yet, so SmartScreen warns ("More info › Run anyway"). Attached to release 0.6.0 as
    `NatviuStudio-windows.exe`, with a "Download for Windows" button on the page. The same workflow
    can build and notarise the Mac `.dmg` once the signing secrets are saved.
- Project page and help. The page lives at natviu.org/studio/ (built from `docs/` on each
  Natviu.org deploy, so a push here shows up there within a day; GitHub Pages stays as a mirror).
- Light mode and a "Send feedback" button (e-mail to contato@natviu.org) in the header: done.
- Test with 3 to 5 invited birders.
- **Done when:** someone without help installs it, organises a day and exports the JPEGs.

## Phase 7 · Improvements and the expedition book

The open items of the earlier phases, plus one new thing to make: a book of the expedition. Order:
most use for the birder for the least work first. Each item is committed on its own.

1. **"Not a bird" on the tablet and the computer.** An iguana scene must not stay "species
   pending". The group list ("Not a bird?") is already on every scene card and in the large view
   (phase 2, 2026-12-06), but on the tablet the "To check" filter hides scenes where the detector
   found no bird, so an iguana missed by the detector cannot be named from there.
   **Done when:** from the tablet and from Identify, a scene with no bird or a pending one can be
   marked "reptile" (or another group) in one tap, leaves "To check", and stays out of eBird.
   **Done** (2026-12-07): the tablet has a "No bird" filter (and a line under "To check" saying how
   many scenes are there); a scene with no bird shows one button per group and a field to type any
   name ("Iguana-verde"), on the tablet and in Identify; the name shows on the card, with "Undo
   confirmation". Checked in the browser at tablet and computer sizes with a test day: one tap on
   "Landscape" and "Reptile", a typed name, a pending scene changed to "Reptile"; the photos went to
   `groups.json`, which keeps them out of eBird. Found on the way: since light mode, the tablet page
   stayed blank (the tablet server refused `theme.js`); fixed.
2. **WikiAves' daily limit across days.** Count the photos sent to WikiAves per calendar day
   (the date the user sent them, from `publish_log.csv`), whatever expedition day they came from.
   **Done when:** after 60 photos sent today (60 = the limit set in Publish), Publish says "limit
   reached today, come back tomorrow" and approves no more WikiAves photos until the next day.
   **Done** (2026-12-07): Publish shows "Today: 3 sent, 0 waiting, 57 left" and a field for the
   user's own limit (kept in `settings.json`). Counted: photos the extension sent today from every
   expedition's log, plus the ones approved and still waiting. Not counted: photos marked "already
   sent by hand" (they may be from another day) and eBird. Approve never queues more than what is
   left. Checked with a test log (3 sent today, 5 yesterday, 1 by hand) and in the browser.
3. **Nikon lens name.** Nikon `.NEF` files keep the lens in a maker note, not in `LensModel`.
   **Done when:** the sample `.NEF` from raw.pixls.us shows its lens in the Library details, and
   Sony and Canon still show theirs.
   **Done** (2026-12-07): Nikon writes no lens name, only the focal range, the widest aperture and a
   type code, so Studio builds one from them: the D500 sample shows "300mm f/4E VR" in the Library
   (the lens there is the AF-S 300mm f/4E PF ED VR). Canon (CR2, CR3) and Sony (ARW) unchanged.
4. **The expedition book, first version** (see below).
5. **Develop: hand-drawn crop, contrast and colour.** Draw the crop on the photo (the camera's shape
   is kept unless the user frees it), plus contrast, saturation and white balance (temperature)
   sliders, saved in `develop.json` like the others.
   **Done when:** a photo cropped and coloured by hand comes out the same when exported again, and
   "Reset" brings back the automatic crop and light.
   **Done** (2026-12-07): new sliders Contrast, and under "Colour" Temperature, Tint, Vibrance and
   Saturation (LightCraft's `light.contrast`, `wb.temp`, `wb.tint`, `color.vibrance`,
   `color.saturation`). Temperature and tint are a change from the camera's own white balance,
   read once per photo ("6126 K (camera 4626, yours +1500)"). "Draw the crop" shows the whole frame
   with the current crop: drag to draw, drag inside to move, drag a corner to resize; "Keep the
   camera's shape" is on by default. The crop is kept in `develop.json` (`user_crop`); copying
   settings to the burst copies light and colour, not the crop. Checked in the browser with a Sony
   RAW and LightCraft 0.22: warmer and more saturated preview, a crop drawn around a duck, two full
   exports pixel-identical (3486 × 2617, 56% of the 6224 × 4672 frame, the camera's 4:3), and
   "Reset" back to the automatic light, colour and crop.
   Later the same day: Blacks under "Light", and a "Detail" section with Sharpening, Clarity and
   Noise reduction (LightCraft's `light.blacks`, `detail.sharpenAmount`, `effects.clarity`,
   `detail.nrLuminance`; the export's AI noise reduction by ISO still runs). Each section of the
   panel opens and closes, and stays as the user left it.
6. **Windows firewall for the tablet.** Windows asks before letting the phone reach port 8766, and
   a "Cancel" there blocks the tablet with no message. Studio tells the user what to do, and the
   installer adds the rule for private networks only.
   **Done when:** on a Windows PC, a phone on the same Wi-Fi opens the review page after one "Allow"
   (or none), and if it is blocked the Tablet panel says why.
   **Studio side built** (2026-12-07, `studio/app/firewall.py`): when the tablet is turned on, Studio
   reads the program's inbound rules and the network type with PowerShell (English enum names, so a
   Windows in Portuguese reads the same). A Block rule (someone chose Cancel) shows "Windows Firewall
   is blocking the tablet" with a "Let the tablet in" button: Windows' own administrator prompt,
   then the program's Block rules are removed and one Allow rule is added for private networks and
   the tablet ports only. A Wi-Fi Windows calls "Public" shows how to make it private. Checked on a
   Mac with `STUDIO_FAKE_FIREWALL=blocked`. The installer (2026-12-08) has a checked option "Let the
   tablet review in on my home Wi-Fi": one Windows administrator prompt, then the same Allow rule
   (Private networks, ports 8766-8775); a "No" there skips it, and uninstalling removes the rule.
   **Still to do:** a real Windows PC.
7. **Eye detector for the stars.** A small model that finds the bird's eye inside the crop; a sharp
   eye weighs more in the stars than the sharpest spot on the bird does now.
   **Done when:** on the real park day the 5★ photos match the photographer's choice better than
   today (21 of 52 five-star photos), and the time per photo grows by less than 20%.
   **Measured, eye model not adopted** (2026-12-07): an open eye model (YOLO11n-pose fine-tuned on
   CUB-200, AGPL-3.0; CUB's images are for non-commercial use) found the eye in most crops in
   0.05 s per photo. On the real park day the code of that day already gave 5★ to 34 of the 52 (the
   21 above was before the pose rule), and 93 photos got 5★. Within a scene, the whole bird's
   sharpness put the photographer's pick on top in 75% of the pairs, the head's sharpness in 69%,
   the sharpest spot in 61%, the eye alone in 60-63%. So the star weights changed instead
   (`rules/stars.yaml`: sharpness 0.55, bird size 0.30, whole bird 0.15, sharpest spot 0): 40 of the
   52, the same stars as the photographer in 128 of 225 photos (117 before). The eye model added
   nothing on top. Still open: fewer 5★ (93 against the photographer's 52; the pose rule promotes
   too many), and more days to check these weights.
8. **Two marks besides the stars: "Develop" and "Only record".** Stars say only how good a photo is.
   "Develop" says which photos go on to Develop, eBird, WikiAves and the book; it starts on the 5★
   (and landscapes with 4★) and the user turns it on or off on any photo. "Only record" is put by
   Studio on the best photo of a scene with no good photo (until now that photo got 5★ to be
   registered); it stays at its real stars and is marked to develop. Both go to the `.xmp` Studio
   writes (a green label for "Develop"), never to the user's own `.xmp`.
   **Done when:** on the real park day a poor-but-only photo keeps 3★ or less and is still listed
   in Develop; a mark changed on the tablet or the computer shows on the other, and Develop,
   publishing and the book follow it.
   **Done** (2026-12-07): "✓ Develop" button in the Library (key D) and in the tablet's large view,
   a ✓ on the thumbnails, a "To develop" filter on both, and "Only record" as a tag. Automatic until
   the user changes it ("back to automatic"); kept in `review.json`. Develop, publishing and the
   book use `develop.marks()`. In the `.xmp` Studio writes: `xmp:Label="Green"` and the keyword
   "Only record". On the real park day 7 photos became "only record", all at 3★ (4 of them were the
   photographer's 5★); 6 more poor scenes lost their 5★ because the species had a 5★ that day.
   Checked in the browser: marks changed on the computer showed on the tablet and back, and the
   Develop list followed.
9. **Fewer 5★.** On the real park day Studio gives 5★ to 93 photos and the photographer to 52.
   **Done when:** about as many 5★ as the photographer, still at least 40 of the photographer's 52
   among Studio's 5★ or "Only record".
   **Partly done** (2026-12-07): the "Only record" mark took 13 poor scenes out of the 5★, and a new
   rule keeps at most 4 five-stars per species and day (the photographer gave no 5★ in 27 of the 75
   scenes, most of them a species with a 5★ in another scene). Park day: 70 photos at 5★ (93 before)
   and 77 marked to develop (5★ + only record), with 36 of the photographer's 52 among them (40 of
   93 before). Every setting tried trades one for the other: 2 per species gives 57 to develop with
   29 of the 52; a higher "good" score, 58 with 32. The "done when" is not reached: the measures
   still rank the photos of a scene unlike the photographer. Next: more reviewed days to tune on.
10. **"About" in the menu.** The licence (GPL-3.0) and the credits of everything Studio uses (models,
   data and programs, with their licences), the Natviu family for birders (the portal, the Auvis
   app and Avistur), a line asking for help and a link to Natviu's support page.
   **Done when:** the page opens from the menu in Portuguese and English and every model and list
   Studio downloads is credited with its licence.
   **Done** (2026-12-07): "About" is the last item of the menu: the version, a "Help keep it free"
   box with a button to natviu.org/apoiar, the Natviu ecosystem (Portal Natviu, Auvis, Avistur and
   Studio, with links), the GPL-3.0 in plain words with links to the code and the licence, and the
   credits table (the models and lists Studio downloads, then the programs it is built on). Checked
   in the browser in Portuguese; the English texts are the code's own.
11. **Book: order by species, and a text on the cover.** Besides "by day", the photos can follow the
   species from A to Z (the other animals at the end), each caption then with its date; and a line of
   the user's own on the cover ("A family trip to Pará").
   **Done when:** the preview and the PDF show the same pages in both orders, the page count on the
   screen is right for both, and the cover text shows under the title.
   **Done** (2026-12-07): the Book screen has "Order of the photos: by day / by species, A to Z" and
   "Text on the cover" (up to two lines, in italics under the title). By species, the birds come
   from A to Z, then the other animals by group, then the photos with no species yet; each caption
   shows its date and time. On the test expedition the screen, the preview and the PDF agree: 7 and
   5 pages by day, 6 and 4 by species; on the copy of the real park day, 20 and 11 in both orders.

12. **Book: the user's own captions.** Under any photo of the book, a short text of the user's
   ("The first one we saw, right by the hotel"). Written in a list of the book's photos on the Book
   screen; kept per day in `_studio/<day>/captions.json`, never in the user's `.xmp`.
   **Done when:** a caption written on the screen shows in the preview and the PDF under its photo
   (up to two lines, the photo a little smaller to make room), is still there after a restart, and
   an empty caption removes it.
   **Done** (2026-12-07): "Your captions" on the Book screen opens a list of the book's photos (a
   thumbnail, the species, day, time and file) with one field each; leaving the field keeps the
   text (up to 160 characters) and an empty field removes it. In the book the caption is the last
   line under the photo, in italics, up to two lines; on a page with a caption the photos are a
   little smaller, so the page count does not change. Checked in the browser on the test
   expedition: two captions (one long, on two lines) showed in the preview, the file kept them
   across a restart, and clearing one removed it.
13. **Book: a square size.** Besides A4, a square page (21 × 21 cm, the size of many photo books),
   and "1 photo a page" for both sizes, so a single photo can fill a square page.
   **Done when:** the screen's page count is right for each size, order and photos per page, the
   preview and the PDF agree, and on the square page nothing (cover, captions, species list)
   overflows.
   **Done** (2026-12-07): "Page size: A4 / Square (21 × 21 cm), like a photo book" and "1, the whole
   page" on the Book screen. On a square page two photos stand side by side; the cover photo gets
   the room the title and the cover text leave (both up to two lines, a longer one ends in "…").
   Captions may now use the whole width of their column. On the test expedition all 12 choices
   (2 sizes × 2 orders × 1, 2 or 4 a page) gave the page count the screen announced; on the real
   park day too (A4: 37, 20 and 11 pages; square: 38, 21 and 12). The square PDF made from the
   screen has 4 pages of 21 × 21 cm. Also fixed: the book summary keeps `pages` as before (A4, by
   day) for the AI assistant; the other choices are in `pages_by`.

### The expedition book

A printable PDF made from one expedition, to keep, give or print at a photo shop. Studio already
has what it needs: the itinerary (days and places), the Library (date, time and place of each
photo, stars, discarded), the confirmed species (`species.json`, with the scientific name from the
eBird taxonomy), other groups (`groups.json`), the developed JPEGs (`Edited/`, listed in
`develop.json`), the user's checklists of each day and the places marked as captive.

- **First version (A4, one file, no new program to install):**
  - cover: the expedition's name, dates, number of days, of species and of photos, and one photo
    chosen by the user (default: the best 5★ of the trip);
  - one section per day: date, places of the day, then the edited photos of that day (5★ and
    developed only), two or four per page, each with species (common and scientific name), place
    and time;
  - at the end, the species list of the trip: common and scientific name, first day seen, and the
    page of its photo; other animals in a short list apart; photos from captive places marked;
  - a Book screen: choose the expedition, see the page count, "Make the PDF", open the folder. The
    PDF goes to `<expedition>/Book/`; an older one goes to `_to_delete/`.
  - Made with Pillow, which Studio already uses (it writes PDF pages): no new download.
- **Done when:** the real 21-day trip comes out as one PDF that opens on Mac and Windows, every
  photo with the right species, place and date, and it prints well on A4 (photos at least 200 dpi).
- **Built** (2026-12-07, `studio/book.py`, Book tab): as above, 2 or 4 photos a page, cover photo
  chosen in a list (default: the best-scored 5★). Days with no developed 5★ photo are left out and
  named on the screen. Pages are drawn at 200 dpi and written one JPEG per page by a small PDF
  writer of Studio's own (Pillow's PDF append rewrote every earlier page each time). Text uses a font
  already on the computer (Georgia or Arial; DejaVu on Linux), because Pillow's own font has no
  accents. Checked with a 2-day test expedition, in Portuguese, at 2 and 4 photos a page: macOS reads
  the PDF as A4 pages; an older PDF went to `_to_delete/`. 40 photos of 24 MP: 2.6 s, 163 MB.
  "Show a preview" draws the same pages, 900 px wide, into `_studio/book_preview/` and shows them on
  the Book tab before any PDF is made (a click shows a page larger; changing the options hides an
  old preview). Checked in the browser: 7 pages at 2 a page, 5 at 4 a page, as announced.
  Checked on 2026-12-07 with the real park day (35 developed photos, 29 species, 4 other animals):
  20 pages in 4.2 s, 239 MB. Fixed on the way: the page count on the screen missed the "other animals"
  lines (said 20, made 21); the default cover was an iguana (now the best-scored bird); "1 dias";
  underscores in the title; the species list is now cut by the height of its lines, so a short
  remainder no longer takes a page of its own.
  **Still to do:** the real 21-day trip (only one day of it is processed so far), opening on
  Windows, and a printed page.
- **Later:** a page with the map of the places ("per species" order, a cover text, the user's own
  captions and a square size: phase 7, items 11 to 13).

## Phase 8 · Posts for Instagram and Facebook

The owner's request (2026-12-08): choose photos, get a post in Instagram's format, add captions,
texts and icons, post to Instagram and Facebook, and plan many posts in an agenda with date and time.

What Meta allows (read in its developer pages, 2026-12-08): publishing needs an Instagram
professional account; an app used by anyone but its own developers needs Meta's App Review and
Business Verification; Meta fetches each image from a public web address (no direct upload of a
photo); Facebook Pages can schedule 10 minutes to 30 days ahead, Instagram cannot (the app must be
running at the time). So the work is split:

- **Stage 1 (built, 2026-12-08, `studio/posts.py`, Posts tab, `rules/posts.yaml`):** nothing leaves
  the computer.
  - "New post": choose 1 to 10 developed photos, in order. Photos whose species is still pending, or
    from a place marked as captive, cannot be chosen (they show why).
  - Each photo becomes a 1080 × 1350 (or 1080 × 1080) image: fill the frame (zoom, left/right,
    up/down) or the whole photo on a blurred background; texts (four letter styles, white or black,
    an optional band behind) and icons (Natviu mark, place pin, star, heart, camera), placed with a
    click on the photo. "+ Species name" adds the common and scientific name.
  - Caption written by Studio (species, place, month, hashtags), changed freely; characters and
    hashtags counted against Instagram's limits; "Hide the place" (threatened species, nests).
  - Date and time, and a status (draft, ready, posted): the agenda on the left, dated first.
    "Add to my calendar" writes `Posts/agenda.ics` with a reminder 30 minutes before each post.
  - "Save the images" writes `Posts/<date>_<species>_<id>/01.jpg…` and the caption file; a folder
    saved before goes to `_to_delete/`. Kept in `_studio/posts.json`; a removed post stays there.
  - For AI assistants: `list_posts`, `post_preview`, `make_post` ✏️ and `save_post_images` ✏️, so
    an assistant with a scheduler connector can plan and post the saved images.
  - Checked on a test expedition in the browser (Portuguese): a carousel of 2 and a single photo,
    texts and icons placed by click, captive and pending photos refused, caption remade and place
    hidden, images saved and saved again; and through the MCP tools.
- **Stage 2 (built, 2026-12-08, `cloud/`, `studio/cloud.py`): each user's own cloud.** The owner chose
  a hybrid: organising, developing, publishing on eBird, WikiAves and iNaturalist, and making the
  posts stay on the computer; the agenda, the reminders and the posting go to the cloud, reached
  from the phone. Each user installs it once on their own Cloudflare account (free plan: a Worker,
  D1 for the agenda and KV for the images; R2 was left out because it asks for a card). This keeps
  Meta's rules simple: each user's own Meta app, for their own accounts, needs no review.
  - Studio: Posts › Cloud (address and key, kept in `<data>/cloud.json` readable only by the user),
    "Send to the cloud" on each post (Telegram reminder, or post by itself), "Update from the
    cloud" (posted, and dates changed on the phone, come back). For AI: `send_post_to_cloud` ✏️.
  - The cloud (`cloud/worker.js`, steps in `cloud/README.md`): every 5 minutes it looks for posts
    due. A reminder sends the images and the caption (ready to copy) to the user's Telegram bot, with
    "Já postei" and "+1 hora"; `/agenda` lists the next posts. Posting by itself happens only for a
    post the user approved on the phone; it uses the Graph API calls of the Natviu Central (single
    photo or carousel; Page photo or multi-photo post), saves each target's result at once so nothing
    is posted twice, and reports on Telegram.
  - The phone page (`cloud/phone.html`): the agenda with the images; change date, time, mode and
    caption; approve, post now (after a confirmation), "I posted it", take off the agenda. It is in
    Portuguese or English, following the phone's language.
  - Claude on the phone: the cloud is also a connector (`/mcp/<secret>`), with `list_posts`,
    `update_post` and `post_now`, told to ask the user before changing or posting.
  - "Use with AI" has ready-made requests for installing the cloud and the bot, on the computer, and
    on the phone.
  - Checked on the computer (`wrangler dev` with fake Telegram and Meta servers): a post from
    Studio's screen and from the Claude tool, the reminder (only once), the bot buttons and `/agenda`,
    a carousel posted by itself on both targets and refused a second time, the connector's tools, a
    wrong key and a wrong secret refused, changes brought back to Studio. **Not yet:** a real
    Cloudflare account, a real bot, and a real Instagram/Facebook post.

- **Stage 3 (built, 2026-12-09, versions 0.9.2 and 0.9.3): campaigns.** Asked by the owner to review a
  ready-made campaign of 39 posts (the Pará expedition) before it goes out: change photos and text,
  move dates, approve. Available to every user.
  - A campaign groups posts; the Posts tab filters the agenda by campaign, shows how many are
    approved, renames it and approves all its dated posts at once ("Approve all"), listing what is
    left and why.
  - A post can now be made of ready images (a card designed elsewhere, JPEG, PNG or WebP) or of one
    video (MP4 or MOV, a Reel), besides the developed photos. They are copied into
    `_studio/media/`, so the post never depends on the folder they came from. Any image can be
    changed for a file or for a developed photo; the video plays in the editor.
  - New status "approved" (needs a date and nothing to fix); each post has a short note for the
    agenda.
  - For AI: `make_campaign` ✏️ (a whole campaign from files, captions, dates and notes, optionally
    approved), `change_post` ✏️ (caption, date, note, status) and `approve_campaign` ✏️.
  - The cloud (version 0.2.0) takes videos and posts them as Reels on Instagram and as a video on
    the Page; a video is kept in KV in parts of 20 MB (KV takes 25 MB a value). A post approved in
    Studio goes to the cloud already approved: no second approval on the phone.
  - "Send to the cloud (N)" in the Posts tab (and `send_campaign_to_cloud` ✏️ for AI) brings the
    cloud in line with a campaign: approved posts go, changed ones go again (Studio keeps a hash of
    what it sent), posts no longer approved are held there and removed ones are removed there.
  - Upgrading a cloud made before 0.2.0: the two `ALTER TABLE` lines at the end of
    `cloud/schema.sql`, then `wrangler deploy`.

**Done when (stage 1):** a birder makes a carousel with texts, gets the images in Instagram's size
and the caption, and posts it by hand without fixing anything. **(stage 2):** the owner installs the
cloud with an AI assistant's help, gets a Telegram reminder at the right time, and one approved
carousel posts by itself on Instagram and Facebook.

## Phase 9 · Start from any folder; steps that do not depend on Organise

Asked by the photographer after the first test of the installed program (2026-12-08): not everyone
wants Studio to organise folders, and a photographer whose archive is already organised could not
get in. The steps are now independent; what a step needs first runs by itself or is asked for on the
spot. Decisions D15 to D18 in [decisions](docs/decisions.md).

Stage 1 (built, in test):

- [x] **Folders screen**, the first tab: disks, usual folders and saved works on the left; folders
      and thumbnails in the middle; large view and metadata on the right, as in a file browser.
      Read-only: thumbnails are cached in the data folder, nothing is written beside the photos.
- [x] **Open any folder as a work**, with no organising (`layout: folder` in its sheet). The days
      come from the date inside each file. Opening the RAW folder of a day, a day folder or the
      expedition folder opens the same organised expedition, on that day; its sheet is rebuilt from
      the folder names when there is none.
- [x] **Choose the step from the folder**: Organise, See and choose, Give stars, Identify species,
      Develop. Each card says what it needs first.
- [x] **Stars without species** (`POST /api/steps`), for one day or all days; Identify still does
      both. **Develop without stars**: a day with no stars shows all its photos.
- [x] **Organising later keeps the work**: stars, rejects, species and develop settings given in the
      folder follow each photo into the expedition; Studio's own folders are never read as photos.
- [x] **Itinerary in Organise**: two buttons, "Choose the eBird spreadsheet" (it imports at once)
      and "Type the itinerary"; the fields open on the right side; a "?" explains how to download
      the spreadsheet from eBird.
- [x] **What the photos are of**: birds and nature, travel, event or wedding. Travel and event works
      hide Identify, eBird checklists and Publish, the species in the Library and the file names,
      and the WikiAves and eBird copies.

Next:

- [x] Automatic stars for people and travel photos (`people.py`, `faces.py`, rules in
      `rules/stars_people.yaml`): sharpness of the main faces and of the eyes, else of the person,
      else of the sharpest part of the frame; lost light; a main face cut by the edge; bursts split
      by pause and by framing. Stars 1 to 4; the 5 stars stay with the photographer. Checked on
      2026-12-08 on a small made-up folder (12 photos) and on the bird test days (stars unchanged);
      not yet on a real wedding or trip.
- [x] Eyes open or closed (a blink): a small model reads each eye of the main faces; a photo with
      somebody's eyes closed stays at 3★ and, in a burst, comes after the frames with all eyes open.
      Checked on 2026-12-08 on 14 faces (Wikimedia Commons): 6 of 7 closed found, no open one
      marked. Glasses raise the doubt; sunglasses are not reliable. The Library says why a photo
      got its automatic stars.
- [x] **Send any folder to iNaturalist** (`studio/inat_folder.py`, 2026-12-29, decision D21): a card
      on the Folders screen, for photos already chosen and edited elsewhere. No work is opened and
      nothing is needed before: no stars, no Develop, no confirmed species, no eBird checklist.
      Studio reads the date and the GPS inside each JPEG, groups the photos taken close in time into
      observations (the user separates or joins them), offers species names from iNaturalist as the
      user types (the name is optional) and asks for the place of the photos with no GPS (a place
      by name, or coordinates) and the day of the ones with no date. Checked on a made-up folder
      against a fake iNaturalist; not yet sent to the real site.
- [x] **Organise for events** (2026-12-29, decision D24): weddings, parties, jobs. Organise now
      accepts works marked "Event or wedding": it asks for the kind of event (or the client) and
      its name in place of country and state, and for the parts of each day (Getting ready,
      Ceremony, Party…) in place of the itinerary. Each part gets its own folder; a day with no
      part named gets one folder. Checked: the sheet, the folder plan (tests/organize_event.py)
      and the screen up to the simulation. No real card was organised.
- [x] **Stars for other animals** (2026-12-29, decision D24): a work of nature photos can say
      "Birds and mammals"; the detector then also looks for the mammals it knows
      (rules/detector.yaml › animal_classes) and the stars measure the main animal. Reptiles,
      amphibians, butterflies and monkeys are not found: stars by hand. **Not run with the model,
      nor measured on real photos.**
- [x] **Publish any folder on eBird and WikiAves, and start a post from it** (2026-12-29, decision
      D23). The folder screen "Publish this folder" has three destinations. eBird and WikiAves use
      the same queue and browser extension as the Publish tab, with no work open: each photo needs
      the species named by the user and is never a captive animal (the same rule as the Publish
      tab); stars and Develop are not needed. eBird asks for the checklist (link or code), for the
      folder or per observation. WikiAves counts in the same daily limit. "Make a post" on the
      Folders screen opens Posts with the selected image. Checked: engine, routes and screen with
      made-up photos. **Not run against eBird or WikiAves themselves, nor with the extension.**
- [x] **Identify with no eBird checklist** (2026-12-29, decision D22): a day with no checklist says
      that a checklist or the itinerary gives better suggestions and asks, day by day, in which
      state the photos were taken (one button applies it to every day with no checklist). The
      species recorded in that state weigh more (`rules/identify.yaml › region_weight`); names
      still stay "species pending". Checked: the lists, the weights and the screen. **Not yet run
      with the model, nor measured on the real trip.**
- [x] **Develop one photo, a few or the whole day** (2026-12-29). "Export this photo" and "Export
      the day" were already there; now each photo of the film strip has a tick and "Export the
      chosen (n)" sends only those. On the Folders screen, clicking a photo and then Develop opens
      Develop on that photo, with every photo of its day listed (no stars needed). Checked on the
      screen with made-up files; the export itself was not run (no LightCraft in the test).
- [ ] iNaturalist: log in from Studio instead of pasting a key (needs an application registered
      with iNaturalist).
- [ ] Tune `rules/stars_people.yaml` on a real wedding and a real trip rated by the photographer,
      as was done for birds.
- [ ] Organise for events: folders by moment (getting ready, ceremony, party) instead of by place.
- [ ] Develop JPEG-only photos (phones). Today Develop needs a RAW.
- [ ] Phone photos (HEIC) in a folder opened as it is.
- [ ] Remove a work from the list; days with no date on the tablet review.
- **Done when:** a wedding photographer and a traveller each go from a folder to exported JPEGs
  without reading any help.

## AI assistants (MCP)

Use Studio by asking in plain words, from Claude or another AI tool that speaks MCP (Model Context
Protocol): "how many species did I photograph on the 12th?", "give 5 stars to these three",
"export the 5★ of today for WikiAves". Studio stays the same program; a small MCP server
(`studio/mcp_server.py`, `python -m studio mcp`) turns each question into the calls the screens
already make. It talks to the Studio that is open (local API on port 8765, `STUDIO_PORT`); when
none is open, it runs the same code inside itself. Photos never leave the computer: the AI gets
text, and a small JPEG only when it asks to look at one frame.

Tools. ✏️ = changes files. Every ✏️ tool works in two calls: the first only returns the plan
(what will change, how many files, where) and a plan code; the AI shows it to the user and asks;
the second call, with that code, does it. Nothing is deleted (old files go to `_to_delete/`),
a `.xmp` made by the user is never changed, and moves keep their undo log.

| Tool | What | Changes |
|---|---|---|
| `list_expeditions` | expeditions, the open one, its days and places | — |
| `day_summary` | one day: photos, stars, species confirmed and suggested, scenes to check | — |
| `list_photos` | a day's photos: time, place, stars, species (filters: stars, species) | — |
| `day_scenes` | a day's scenes with the model's top suggestions | — |
| `photo_preview` | a small JPEG of one photo, so the AI can look at it | — |
| `checklists_view` | the day's eBird checklists against the photos | — |
| `job_status` | progress of the long task running (reading the card, identify, export, book) | — |
| `organise_card` | ✏️ folder plan from the card; moves the files after the OK | moves photos, writes undo log |
| `undo_organise` | ✏️ puts back what one organise moved | moves photos back |
| `identify_day` | ✏️ finds the birds, suggests species, batch stars | `_studio/<day>/` only |
| `set_species` | ✏️ confirms or changes a scene's species (or accepts all suggestions) | `_studio/<day>/` only |
| `set_rating` | ✏️ stars or "discard" for some photos | `_studio/<day>/` only |
| `write_xmp` | ✏️ stars and species into the `.xmp` (never one the user made) | `.xmp` files |
| `develop_and_export` | ✏️ JPEGs of the 5★ photos (WikiAves, eBird, custom) | `Edited/` |
| `build_checklist_file` | ✏️ the eBird import file for outings with no checklist | `_studio/<day>/` |
| `make_book` | ✏️ the expedition book (PDF) | `Book/` |

Left out on purpose: publishing on eBird and WikiAves (the user does it, with the browser
extension), creating an expedition (needs the folder chooser) and anything that deletes.

Packaging, so a non-programmer installs it with one click:
- a Claude Desktop extension (`.mcpb`) that runs the installed Natviu Studio (`--mcp`), or the
  module when Studio runs from the source code;
- a Claude Code plugin with a `.mcp.json`;
- a "Use with Claude" section in the README and on the site.
- a "Use with AI" tab in Studio itself (2026-12-07): what to ask, the safety rules, the
  extension download and the Claude Code command with this computer's program path.
- The installers workflow builds `natviu-studio.mcpb` and attaches it to the next release with the
  installers (owner's OK, 2026-12-07); each built program is checked to answer Claude
  (`packaging/claude/check_mcp.py`). Test run on GitHub, 2026-12-07: Mac and Windows both answer
  with the 17 tools.

**Done when:** from Claude Code, on a test expedition, the read-only tools answer and one ✏️ tool
(stars or species) changes the day after the user's OK. Publishing the extension or the plugin
anywhere (release, directory, marketplace) waits for the owner's OK.

## Not planned for now

- Video and social media content.
- A catalogue searchable across expeditions.
- Full work on phone or tablet (they only review, see phase 3b).
- Other animals (butterflies, reptiles). After birds.

## Risks

| Risk | Plan |
|---|---|
| LightCraft not working on Windows | Test early. Plan B: another open RAW developer |
| Slow on ordinary computers | Queue with pause and resume |
| eBird or WikiAves changing their pages | Keep the assistant mode as a fallback |
| Site rules against automation | Read before phase 5. Limit the upload pace |
| Weak automatic stars | Easy review in the Library. Paid AI only as an option, with the user's own key |
| Large model downloads | Download only what the user switches on |
| Personal data leaking into the repository | Check before every publication |
