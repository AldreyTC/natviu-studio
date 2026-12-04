"""Monta o roteiro da expedição a partir do arquivo do eBird (`MyEBirdData.csv`). Só lê o arquivo.

Decisão do Aldrey (04/12/2026): o usuário digita o roteiro na tela ou importa o arquivo do eBird,
informando a data de início e de fim. Cada lista do eBird vira um trecho do dia, a partir da hora em
que começou. A pasta do dia leva o local com mais tempo de lista.

    python -m estudio roteiro MyEBirdData.csv --inicio 2026-09-03 --fim 2026-09-12
"""
import csv
import re
from collections import Counter, defaultdict
from datetime import datetime

from .organizar import limpa


def hora24(t: str) -> str:
    for formato in ("%I:%M %p", "%H:%M"):
        try:
            return datetime.strptime(t.strip(), formato).strftime("%H:%M")
        except ValueError:
            pass
    return ""


def nome_curto(local: str, palavras: int = 4) -> str:
    """'Parque X--Trilha Y (-6,1, -50,1)' vira 'Parque-X-Trilha-Y'. Serve para pasta e arquivo."""
    s = re.sub(r"\(.*?\)|-?\d+[.,]\d+", " ", local)       # tira coordenadas e parênteses
    s = re.sub(r"--+|[,;/]", " ", s)
    return limpa("-".join(s.split()[:palavras])) or "Local"


def ler_listas(csv_path: str, inicio: str, fim: str) -> dict:
    """Listas do usuário entre as datas: {data: [lista, ...]}, cada uma com hora, local e duração."""
    listas = defaultdict(dict)
    for r in csv.DictReader(open(csv_path, encoding="utf-8-sig")):
        if not (inicio <= r["Date"] <= fim):
            continue
        listas[r["Date"]].setdefault(r["Submission ID"], dict(
            hora=hora24(r["Time"]) or "00:00", locId=r["Location ID"], local=r["Location"],
            regiao=r["State/Province"], duracao=int(float(r["Duration (Min)"] or 0))))
    return {d: sorted(v.values(), key=lambda x: x["hora"]) for d, v in sorted(listas.items())}


def montar(csv_path: str, inicio: str, fim: str) -> dict:
    """Roteiro no formato da ficha, mais a região do eBird mais comum (ex.: BR-PA)."""
    listas = ler_listas(csv_path, str(inicio), str(fim))
    regioes = Counter(l["regiao"] for ls in listas.values() for l in ls)
    roteiro = []
    for data, ls in listas.items():
        tempo = Counter()
        for l in ls:
            tempo[l["local"]] += max(l["duracao"], 1)
        trechos = []
        for l in ls:
            local = nome_curto(l["local"])
            if not trechos or trechos[-1]["local"] != local:
                trechos.append(dict(desde=l["hora"], local=local, hotspot=l["locId"]))
        trechos[0]["desde"] = "00:00"     # foto antes da primeira lista fica no primeiro local
        roteiro.append(dict(data=data, tipo="campo", pasta=nome_curto(tempo.most_common(1)[0][0], 3),
                            trechos=trechos))
    return dict(regiao_ebird=regioes.most_common(1)[0][0] if regioes else "", inicio=str(inicio),
                fim=str(fim), roteiro=roteiro)


def rodar(csv_path: str, inicio: str, fim: str) -> int:
    import yaml
    r = montar(csv_path, inicio, fim)
    if not r["roteiro"]:
        print(f"Nenhuma lista do eBird entre {inicio} e {fim}.")
        return 1
    print(yaml.safe_dump(r, allow_unicode=True, sort_keys=False, width=200), end="")
    return 0
