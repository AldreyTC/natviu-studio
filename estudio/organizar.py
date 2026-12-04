from __future__ import annotations
"""Etapa 2: plano de pastas (`organizar`) e `desfazer`.

--simular (padrão): só lê o inventário e grava <dados>/plano_pastas.csv + resumo. Não toca nas fotos.
--executar: move (os.rename no mesmo volume) exatamente o que está no plano_pastas.csv aprovado
            e grava <dados>/registro_organizar_<data>.csv. `desfazer <registro>` volta tudo.
"""
import csv
import os
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import yaml

from .caminhos import DADOS

PLANO_CAMPOS = ["origem", "destino", "dia", "pasta", "local", "tipo", "camera", "data_hora",
                "acao", "motivo"]


def limpa(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9._-]+", "-", s.strip()).strip("-")


def trecho_do_horario(dia: dict, hhmm: str) -> dict:
    atual = dia["trechos"][0]
    for t in dia["trechos"]:
        if t["desde"] <= hhmm:
            atual = t
    return atual


def construir(ficha: dict, linhas: list[dict]):
    uf = limpa(ficha["estado"])
    destino = Path(ficha["destino"])
    ajuste = timedelta(seconds=ficha.get("ajuste_relogio", {}).get("sony_segundos", 0))
    dias = {str(d["data"]): d for d in ficha["roteiro"]}
    plano, vistos = [], defaultdict(list)

    def add(origem, dest, dia, pasta, local, r, acao, motivo=""):
        row = dict(origem=origem, destino=str(dest) if dest else "", dia=dia, pasta=pasta,
                   local=local, tipo=r["tipo"], camera=r["camera"], data_hora=r["data_hora"],
                   acao=acao, motivo=motivo)
        plano.append(row)
        if dest:
            vistos[str(dest).lower()].append(row)

    for r in linhas:
        p = Path(r["caminho"])
        if r["duplicata_de"]:
            add(r["caminho"], None, "", "", "", r, "revisar", f"duplicata de {r['duplicata_de']}")
            continue
        if not r["data_hora"]:
            add(r["caminho"], None, "", "", "", r, "revisar", "sem data")
            continue
        dt = datetime.fromisoformat(r["data_hora"])
        if r["camera"] == "Sony" and r["data_fonte"] != "xml":
            dt += ajuste
        dia = dt.strftime("%Y-%m-%d")
        if dia not in dias:
            add(r["caminho"], None, dia, "", "", r, "revisar", "fora dos dias do roteiro")
            continue
        d = dias[dia]
        t = trecho_do_horario(d, dt.strftime("%H:%M"))
        pasta_dia = f"{uf}_{limpa(t.get('pasta') or d['pasta'])}_{dia}"
        local = limpa(t["local"])
        ddmmaa = dt.strftime("%d%m%y")
        base = destino / pasta_dia
        if r["tipo"] == "video":
            nome = f"{uf}_{local}_{ddmmaa}_{p.name}"
            add(r["caminho"], base / "Videos" / nome, dia, pasta_dia, local, r, "mover")
            xml = next((c for c in list(p.parent.glob(p.stem + "M01.[Xx][Mm][Ll]")) + [p.with_suffix(".XML"), p.with_suffix(".xml")]
                        if c.exists()), None)
            if xml:
                add(str(xml), base / "Videos" / f"{uf}_{local}_{ddmmaa}_{xml.name}", dia,
                    pasta_dia, local, r, "mover", "sidecar do vídeo")
        else:
            sub = "RAW" if r["tipo"] in ("raw", "dng") else "JPG"
            add(r["caminho"], base / sub / p.name, dia, pasta_dia, local, r, "mover")
            if r["xmp"] == "sim":
                for ext in (".xmp", ".XMP"):
                    x = p.with_suffix(ext)
                    if x.exists():
                        add(str(x), base / sub / x.name, dia, pasta_dia, local, r, "mover",
                            f"xmp de {r['xmp_dono']}")
                        break
    # Mesmo nome de destino. 1) cópia vinda do celular do mesmo instante: fica para revisar.
    # 2) arquivos diferentes com o mesmo nome (o contador da câmera reinicia): o 2º, 3º… vão para
    #    RAW-2, RAW-3 (o nome ATCxxxxx e o par RAW+xmp não mudam).
    por_dest = defaultdict(list)
    for r in plano:
        if r["acao"] == "mover" and r["tipo"] != "video" and not r["origem"].lower().endswith((".xmp", ".xml")):
            por_dest[r["destino"].lower()].append(r)
    do_celular = {r["caminho"] for r in linhas if r["origem"] == "celular"}
    xmp_de = {r["origem"][:-4]: r for r in plano if r["origem"].lower().endswith(".xmp")}
    for rs in por_dest.values():
        if len(rs) < 2:
            continue
        rs.sort(key=lambda x: (x["origem"] in do_celular, x["data_hora"], x["origem"]))
        ficam = []
        for r in rs:
            igual = next((k for k in ficam if k["data_hora"] == r["data_hora"]), None)
            if igual and r["origem"] in do_celular:
                r["acao"], r["motivo"], r["destino"] = "revisar", f"cópia do celular de {igual['origem']}", ""
            else:
                ficam.append(r)
        for n, r in enumerate(ficam[1:], 2):
            d = Path(r["destino"])
            novo = d.parent.with_name(f"{d.parent.name}-{n}") / d.name
            r["destino"] = str(novo)
            r["motivo"] = f"mesmo nome de {ficam[0]['origem']} (outro arquivo): vai para {novo.parent.name}"
            x = xmp_de.get(r["origem"][:-4])
            if x:
                x["destino"] = str(novo.parent / Path(x["destino"]).name)
    vistos = defaultdict(list)
    for r in plano:
        if r["acao"] == "mover":
            vistos[r["destino"].lower()].append(r)
    for rs in vistos.values():
        if len(rs) > 1:
            for r in rs:
                r["acao"] = "revisar"
                r["motivo"] = "nome de destino repetido: " + " | ".join(x["origem"] for x in rs)
    return plano


def resumo(plano, linhas) -> str:
    out = ["PLANO DE PASTAS (simulação: nada foi movido)", ""]
    por = defaultdict(Counter)
    for r in plano:
        if r["acao"] == "mover" and r["pasta"]:
            por[r["pasta"]][(r["tipo"] if r["tipo"] == "video" else r["camera"] or "outra") + ("/xmp" if "xmp" in r["motivo"] else "")] += 1
    out.append(f"{'pasta de destino':<44}{'dia':<12}arquivos")
    dia_de = {r["pasta"]: r["dia"] for r in plano if r["pasta"]}
    for pasta in sorted(por, key=lambda x: (dia_de[x], x)):
        out.append(f"{pasta:<44}{dia_de[pasta]:<12}" + ", ".join(f"{k} {v}" for k, v in sorted(por[pasta].items())))
    mov = sum(1 for r in plano if r["acao"] == "mover")
    out += ["", f"A mover: {mov} (inclui .xmp e .XML ao lado do arquivo). Fica para revisar: "
            f"{sum(1 for r in plano if r['acao'] == 'revisar')}", ""]
    motivos = Counter(r["motivo"].split(":")[0] for r in plano if r["acao"] == "revisar")
    for m, n in motivos.items():
        out.append(f"  {m}: {n}")
    out.append("")
    # xmp separado do RAW?
    sep = [r for r in plano if "xmp" in r["motivo"] and r["acao"] == "mover" and
           not any(x["origem"][:-4] == r["origem"][:-4] and x["tipo"] != "sidecar" and x["acao"] == "mover"
                   and not x["origem"].lower().endswith(".xmp") for x in plano)]
    out.append(f"xmp que ficariam separados do RAW: {len(sep)}")
    # xmp e RAW no mesmo destino?
    dest = {r["origem"]: r["destino"] for r in plano if r["acao"] == "mover"}
    bad = [o for o in dest if o.lower().endswith(".xmp") and not any(
        dest.get(o[:-4] + e, "")[:-4] == dest[o][:-4] for e in (".ARW", ".arw"))]
    out[-1] += f" | xmp sem RAW de mesmo destino: {len(bad)}"
    return "\n".join(out) + "\n"


def rodar(ficha_path: str, executar: bool) -> int:
    ficha = yaml.safe_load(open(ficha_path))
    pl = DADOS / "plano_pastas.csv"
    if not executar:
        inv = DADOS / "inventario.csv"
        linhas = list(csv.DictReader(open(inv, encoding="utf-8")))
        plano = construir(ficha, linhas)
        with open(pl, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, PLANO_CAMPOS)
            w.writeheader()
            w.writerows(plano)
        txt = resumo(plano, linhas)
        (DADOS / "plano_pastas_resumo.txt").write_text(txt, encoding="utf-8")
        print(f"Gravado: {pl}\n")
        print(txt)
        return 0
    # executar: usa o plano gravado (o que o usuário aprovou), não recalcula
    plano = list(csv.DictReader(open(pl, encoding="utf-8")))
    reg = DADOS / f"registro_organizar_{datetime.now():%Y%m%d-%H%M%S}.csv"
    feitos = 0
    with open(reg, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["origem", "destino"])
        for r in plano:
            if r["acao"] != "mover":
                continue
            o, d = Path(r["origem"]), Path(r["destino"])
            if not o.exists() or d.exists():
                print("PULADO (origem sumiu ou destino já existe):", o)
                continue
            d.parent.mkdir(parents=True, exist_ok=True)
            os.rename(o, d)  # mesmo volume: só renomeia; nunca sobrescreve (conferido acima)
            w.writerow([str(o), str(d)])
            f.flush()
            feitos += 1
    print(f"{feitos} arquivos movidos. Registro: {reg}")
    return 0


def desfazer(registro: str) -> int:
    linhas = list(csv.DictReader(open(registro, encoding="utf-8")))
    n = 0
    for r in reversed(linhas):
        o, d = Path(r["origem"]), Path(r["destino"])
        if d.exists() and not o.exists():
            o.parent.mkdir(parents=True, exist_ok=True)
            os.rename(d, o)
            n += 1
        else:
            print("PULADO:", d)
    print(f"{n} arquivos devolvidos ao lugar de origem.")
    return 0
