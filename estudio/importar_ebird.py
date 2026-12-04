from __future__ import annotations
"""`estudio importar-ebird <MyEBirdData.csv>`: separa a exportação do "Meus dados do eBird" por dia da expedição.

Grava <dados>/ebird_listas/<AAAA-MM-DD>.json (listas do dia, com hora, local, coordenadas e espécies) e
<dados>/ebird_locais.json (coordenadas de cada local, para achar o local de fotos com GPS). Só lê o CSV.
"""
import csv
import json
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import yaml

from .caminhos import DADOS


def hora24(t: str) -> str:
    try:
        return datetime.strptime(t.strip(), "%I:%M %p").strftime("%H:%M")
    except ValueError:
        return t


def rodar(ficha_path: str, csv_path: str) -> int:
    ficha = yaml.safe_load(open(ficha_path))
    ini, fim = str(ficha["inicio"]), str(ficha["fim"])
    uf = ficha["regiao_ebird"]
    listas = defaultdict(dict)
    locais = {}
    for r in csv.DictReader(open(csv_path, encoding="utf-8-sig")):
        if not (ini <= r["Date"] <= fim) or r["State/Province"] != uf:
            continue
        L = listas[r["Date"]].setdefault(r["Submission ID"], dict(
            subId=r["Submission ID"], hora=hora24(r["Time"]), locId=r["Location ID"], local=r["Location"],
            lat=float(r["Latitude"]), lon=float(r["Longitude"]), protocolo=r["Protocol"],
            duracao_min=r["Duration (Min)"], especies=[]))
        L["especies"].append(dict(sci=r["Scientific Name"], pt=r["Common Name"], n=r["Count"],
                                  fotos_som=bool(r["ML Catalog Numbers"])))
        locais[r["Location ID"]] = dict(nome=r["Location"], lat=float(r["Latitude"]), lon=float(r["Longitude"]))
    out = DADOS / "ebird_listas"
    out.mkdir(parents=True, exist_ok=True)
    for dia, ls in sorted(listas.items()):
        ls = sorted(ls.values(), key=lambda x: x["hora"])
        (out / f"{dia}.json").write_text(json.dumps(dict(
            fonte="MyEBirdData.csv (exportação do próprio usuário)", dia=dia, listas=ls), ensure_ascii=False, indent=1), encoding="utf-8")
        print(dia, len(ls), "lista(s),", len({e['sci'] for l in ls for e in l['especies']}), "espécies")
    (DADOS / "ebird_locais.json").write_text(json.dumps(locais, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{sum(len(v) for v in listas.values())} listas em {len(listas)} dias; {len(locais)} locais")
    return 0
