# Architecture

Natviu Studio has three parts.

**1. Engine (installed on the computer).** Does the heavy work: reads folders and RAW files, runs
the models, calls LightCraft, writes files. Python, in `estudio/`. Models download on first use.

**2. Interface (in the browser).** Talks only to the engine on the same computer, which serves it.
Photos never leave the machine. A tablet on the same Wi-Fi can open it for review, with an access code.
*Status: the new interface does not exist yet; `estudio/revisao/` holds the pilot's review screen.*

**3. Browser extension (publishing only).** Fills eBird and WikiAves in the user's own logged-in
account. Studio never sees the password. *Status: phase 5.*

## Pipeline

| Step | Module | Reads | Writes |
|---|---|---|---|
| Itinerary from eBird | `roteiro.py` | `MyEBirdData.csv` | itinerary (YAML) for the expedition sheet |
| Inventory | `inventario.py` | the card folders (read-only) | `inventario.csv` |
| Organise | `organizar.py` | inventory + itinerary | `plano_pastas.csv`; with `--executar`, moves files and logs `registro_organizar_*.csv` |
| Undo | `organizar.py` | a `registro_organizar_*.csv` | moves everything back |
| eBird checklists | `importar_ebird.py` | `MyEBirdData.csv` | `ebird_listas/<date>.json` |
| Triage | `triagem.py`, `detector.py` | RAW previews | `triagem.csv`, crops, sharpness, scenes |
| Identify | `identificar.py` | crops + the day's checklists | species suggestions |
| Rate | `avaliar.py` | triage + manual ratings | `avaliacao.csv`, new `.xmp` only where none exists |
| Brighten previews | `edbasica.py` | previews | brighter previews for review |
| Review screen | `revisao/` | everything above | `revisao.json` |
| Edit | `editar.py` | ratings | Camera Raw settings in `.xmp` written by Studio |
| Export | `exportar.py` | RAW + settings | JPEGs in `Editadas/` via LightCraft |

## Files and folders

- **Expedition sheet** (YAML, see `exemplos/expedicao.yaml`): name, country, state, eBird region,
  start and end dates, destination folder, source folders and itinerary.
- **Working data**: `~/NatviuEstudio`, or the folder in `ESTUDIO_DADOS`.
- **Per-day work**: `<destination>/_estudio/<date>/`.
- **Rules**: `regras/*.yaml` (names, stars, editing, export, detector).
- **Accepted formats**: `estudio/formatos.py` (`.ARW`, `.CR2`, `.CR3`, `.NEF`, `.dng`, plus JPEG, HEIC,
  PNG and MP4/MOV video).

## Naming (from `regras/nomes.yaml`)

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
| `ESTUDIO_DADOS` | Working data folder |
| `ESTUDIO_APARELHO` | Force `cpu`, `mps` or `cuda` for the models |
| `ESTUDIO_LIGHTCRAFT` | Path to the LightCraft command-line tool |
