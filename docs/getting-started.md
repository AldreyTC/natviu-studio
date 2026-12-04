# Getting started (developers)

There is no installer yet. Today Studio runs from the command line. **Work on copies of your
photos.**

## 1. Install

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install -r requisitos.txt
```

Install the [LightCraft](https://github.com/storytold/lightcraft) command-line tool (0.22.0) to
export JPEGs. If it is not on your `PATH`, set `ESTUDIO_LIGHTCRAFT` to its location.

## 2. Describe the expedition

Copy `exemplos/expedicao.yaml` and fill in the name, region, dates, destination folder and card
folders. To build the itinerary from your eBird data, download "My eBird Data" from eBird and run:

```bash
.venv/bin/python -m estudio roteiro MyEBirdData.csv --inicio 2030-01-10 --fim 2030-01-11
```

Paste the output into the sheet.

## 3. Organise

```bash
.venv/bin/python -m estudio inventario my-trip.yaml
```

```bash
.venv/bin/python -m estudio organizar my-trip.yaml
```

Read the plan (`plano_pastas.csv` in the working folder). Only when it is right:

```bash
.venv/bin/python -m estudio organizar my-trip.yaml --executar
```

To put everything back, pass the log that was written:

```bash
.venv/bin/python -m estudio desfazer ~/NatviuEstudio/registro_organizar_<date-time>.csv
```

## 4. Process a day

```bash
.venv/bin/python -m estudio importar-ebird my-trip.yaml MyEBirdData.csv
```

```bash
.venv/bin/python -m estudio triagem my-trip.yaml --dia 2030-01-10
```

```bash
.venv/bin/python -m estudio identificar my-trip.yaml --dia 2030-01-10
```

```bash
.venv/bin/python -m estudio avaliar my-trip.yaml --dia 2030-01-10
```

```bash
.venv/bin/python -m estudio revisar my-trip.yaml
```

The review screen opens at <http://127.0.0.1:8790>. Then:

```bash
.venv/bin/python -m estudio editar my-trip.yaml --dia 2030-01-10
```

```bash
.venv/bin/python -m estudio exportar my-trip.yaml --dia 2030-01-10
```

The species list for identification (`lista_especies` in the sheet) is not bundled yet; see
[decisions](decisions.md).
