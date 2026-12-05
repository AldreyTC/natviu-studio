# Roadmap

Each phase ends with something a birder can try. Dates are not promised: this is a volunteer
project.

| Phase | What | Status |
|---|---|---|
| 0 | Foundation and risk tests | **Done** (2026-12-04) |
| 1 | Engine, Organise and Library | **Done** (2026-12-04) |
| 2 | Identify and rate | **Built, in test** (2026-12-05) |
| 3 | Develop and export JPEGs | Planned |
| 3b | Review from a tablet or phone | Planned |
| 4 | eBird checklists | Planned |
| 5 | Publish to eBird and WikiAves | Planned |
| 6 | Installers and launch | Planned |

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
- Still open: anything on Windows (including the folder chooser); the Nikon lens name is not read.

## Phase 2 · Identify and rate — built, in test

- [x] Find the birds (YOLOv8m), group them into scenes and bursts (a gap over 10 s starts a new scene).
- [x] Suggest the species with BioCLIP among all the species of the country. The species on the
      user's eBird checklists of that day weigh more (any checklist of the day, at any time). The
      checklists are a reference, not a filter. With no checklist: the name stays "species pending"
      until the user confirms.
- [x] Local copy of the species names (Natviu API, eBird taxonomy), so it works offline after the
      first download. Names follow the interface language.
- [x] Batch stars from four measures: sharpest spot on the bird (stands in for "eye in focus"),
      sharpness, bird size and whole bird. 4★ for the best of each burst, 5★ for the best of each
      species at each place of the day.
- [x] Identify screen: confirm, pick another option, type another species, accept all suggestions,
      see the name the edited photo will get, write stars and species to the `.xmp`.
- **Done when:** a full day comes out named and rated, and the user only fixes the exceptions.
  Checked on 2026-12-05 with the 20 Sony test photos and a test checklist: the checklist moved one
  suggestion to the right species (a teal), confirm and change worked, the `.xmp` files were written,
  and a `.xmp` made by the user stayed unchanged.
- Still open: a real full day (hundreds of photos); measuring the automatic stars against the
  photographer's own picks; an eye detector.
- Known limit: without visual AI, stars are less accurate. In the pilot, sharpness alone matched 64%
  of the photographer's picks.
- The RAW files keep their names. "Rename" means the name the edited JPEG gets in phase 3, shown here.

## Phase 3 · Develop and export JPEGs

- Automatic adjustment (light measured on the bird), a crop that never cuts the bird, noise
  reduction from ISO 1600.
- Manual controls beside the photo, before/after, copy settings, apply to the burst.
- JPEGs for WikiAves (up to 8 MB), for eBird and custom.
- **Done when:** a day's batch comes out edited, and a hand-adjusted photo keeps its settings when
  exported again.
- Known limit: the preview after moving a slider is not instant (1.3 s measured on a Mac).

## Phase 3b · Review from a tablet or phone

- The tablet or phone opens Studio over the same Wi-Fi as the computer.
- For review only: stars, confirm or change the species, approve the batch.
- Access protected by a code shown on the computer screen.
- **Done when:** a full day can be reviewed from a tablet and the ratings show up on the computer.

## Phase 4 · eBird checklists

- Group photos by place and time, compare with the user's existing checklists.
- Build the eBird import file for new checklists.
- **Done when:** eBird accepts the file of a test checklist.

## Phase 5 · Publish

- Extension for Chrome and Edge. eBird first, then WikiAves.
- The user approves each batch. Every upload is logged and never repeated.
- Read both sites' terms first. If either forbids automation, the extension becomes an assistant that
  prepares everything and the user clicks.
- **Done when:** a batch of 10 photos goes into each site without errors or duplicates.

## Phase 6 · Installers and launch

- Installers for Mac and Windows, downloading models on first use.
- Project page and help.
- Test with 3 to 5 invited birders.
- **Done when:** someone without help installs it, organises a day and exports the JPEGs.

## Not planned for now

- Video, books and social media content.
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
