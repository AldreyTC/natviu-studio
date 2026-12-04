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

### Notes

- **Species names.** The Natviu API already returns a country's species list with local names
  (`GET /api/ebird/species/BR?locale=pt_BR`, 3 s, tested 2026-12-04). A state list
  (`/api/ebird/species/BR-PA`) timed out the same day because it depends on the live eBird API.
  In phase 2, Studio keeps a local copy so it works offline. Check the terms of use of the eBird
  taxonomy and of the Wikidata names before release.
