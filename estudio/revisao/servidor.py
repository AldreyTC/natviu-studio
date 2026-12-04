from __future__ import annotations
"""Etapa 6: tela de revisão (FastAPI, só em 127.0.0.1). Uma página por dia, uma faixa por cena.

Cada mudança do usuário: (1) grava em revisao.json (fonte da verdade), (2) registra em
_estudio/correcoes.csv (o que foi sugerido × o que ele decidiu) e (3) vai para o .xmp na hora,
SÓ se o .xmp for do Estúdio. .xmp do usuário nunca é alterado
(a decisão fica no revisao.json e no CSV). Descartar move RAW e .xmp para _to_delete/descartadas/ e
registra em registro_revisao_*.csv (desfazível).
"""
import csv
import json
import os
import re
import unicodedata
from datetime import datetime
from pathlib import Path

import yaml
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from ..avaliar import XMP
from ..caminhos import DADOS, REGRAS
from ..inventario import xmp_info
from ..triagem import chave
from ..formatos import eh_raw, raws as raws_de

DESTINO: Path = None
ESPECIES: list = []
app = FastAPI()


def sem_acento(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()


def abrir(ficha_path: str):
    """Carrega a ficha da expedição e a lista de espécies indicada nela."""
    global DESTINO, ESPECIES
    ficha = yaml.safe_load(open(ficha_path))
    DESTINO = Path(ficha["destino"])
    lista = json.loads(Path(ficha["lista_especies"]).expanduser().read_text(encoding="utf-8"))
    ESPECIES = [dict(pt=e["pt"][:1].upper() + e["pt"][1:], en=e["en"], sci=e["sci"], code=e["code"],
                     chave=sem_acento(f"{e['pt']} {e['en']} {e['sci']}")) for e in lista]


def pasta(dia): return DESTINO / "_estudio" / dia


def rawmap(dia):
    return {chave(p): p for p in raws_de(DESTINO, f"*_{dia}/RAW*")}


def carregar(dia):
    d = pasta(dia)
    tri = list(csv.DictReader(open(d / "triagem.csv", encoding="utf-8")))
    ava = {r["arquivo"][:-4]: r for r in csv.DictReader(open(d / "avaliacao.csv", encoding="utf-8"))}
    ids = {r["cena"]: r for r in csv.DictReader(open(d / "ids_cenas.csv", encoding="utf-8"))}
    rv = json.load(open(d / "revisao.json")) if (d / "revisao.json").exists() else {"fotos": {}, "cenas": {}}
    return d, tri, ava, ids, rv


def evs(dia):
    f = pasta(dia) / "edicao_basica.csv"
    return {r["arquivo"][:-4]: float(r["ev"]) for r in csv.DictReader(open(f, encoding="utf-8"))} if f.exists() else {}


def nit_min():
    return yaml.safe_load(open(REGRAS / "estrelas.yaml"))["automatico"].get("nitidez_minima") or 0


def salvar_rv(dia, rv):
    json.dump(rv, open(pasta(dia) / "revisao.json", "w"), ensure_ascii=False, indent=1)


def corrigir(dia, arquivo, campo, sugerido, decidido):
    f = DADOS / "correcoes.csv"
    novo = not f.exists()
    with open(f, "a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if novo:
            w.writerow(["quando", "dia", "arquivo", "campo", "sugerido", "decidido"])
        w.writerow([datetime.now().isoformat(timespec="seconds"), dia, arquivo, campo, sugerido, decidido])


# ---------- .xmp ----------
def _set_li(txt, prefixos, novo):
    def tira(m):
        return "" if any(m.group(1).startswith(p) for p in prefixos) else m.group(0)
    txt = re.sub(r"[ \t]*<rdf:li>([^<]*)</rdf:li>\n?", tira, txt)
    if novo:
        txt = re.sub(r"(<dc:subject>\s*<rdf:Bag>\n?)", lambda m: m.group(1) + f"     <rdf:li>{novo}</rdf:li>\n", txt, count=1)
    return txt


def atualizar_xmp(raw: Path, rating=None, especie=None, paisagem=None, outro=None):
    from xml.sax.saxutils import escape
    x = raw.with_suffix(".xmp")
    if not x.exists():
        x.write_text(XMP.format(estrelas=rating if rating is not None else 0,
                                itens="     <rdf:li>Natviu Estudio</rdf:li>"), encoding="utf-8")
    else:
        dono = xmp_info(raw)[1]
        if dono != "estudio":
            return "preservado (.xmp seu)"
    t = x.read_text(encoding="utf-8")
    if rating is not None:
        if re.search(r'xmp:Rating="-?\d"', t):
            t = re.sub(r'xmp:Rating="-?\d"', f'xmp:Rating="{rating}"', t, count=1)
        elif re.search(r"<xmp:Rating>-?\d</xmp:Rating>", t):
            t = re.sub(r"<xmp:Rating>-?\d</xmp:Rating>", f"<xmp:Rating>{rating}</xmp:Rating>", t, count=1)
        else:
            t = t.replace('rdf:about=""', f'rdf:about="" xmp:Rating="{rating}"', 1)
    if (especie is not None or paisagem is not None or outro is not None) and "<dc:subject>" not in t:
        DC = 'xmlns:dc="http://purl.org/dc/elements/1.1/"'
        bloco = "<dc:subject><rdf:Bag>\n</rdf:Bag></dc:subject>"
        if re.search(r"<rdf:Description[^>]*/>", t):
            t = re.sub(r"(<rdf:Description[^>]*?)\s*/>", lambda m: m.group(1) + ("" if "xmlns:dc" in m.group(1) else " " + DC) + ">" + bloco + "</rdf:Description>", t, count=1)
        else:
            if "xmlns:dc" not in t:
                t = t.replace("<rdf:Description", "<rdf:Description " + DC, 1)
            t = t.replace("</rdf:Description>", bloco + "</rdf:Description>", 1)
    if especie is not None:
        t = _set_li(t, ("Espécie", "ID-pendente"), escape(f"Espécie: {especie}") if especie else "ID-pendente")
    if paisagem is not None:
        t = _set_li(t, ("Paisagem",), "Paisagem" if paisagem else None)
        if paisagem:  # paisagem não tem espécie: tira a sugestão que a cena tinha
            t = _set_li(t, ("Espécie", "ID-pendente"), None)
    if outro is not None:  # "" = tira a marcação
        t = _set_li(t, ("Outro animal",), escape(outro if outro == "Outro animal" else f"Outro animal: {outro}") if outro else None)
        if outro:
            t = _set_li(t, ("Espécie", "ID-pendente"), None)
    x.write_text(t, encoding="utf-8")
    return "gravado"


# ---------- API ----------
@app.get("/", response_class=HTMLResponse)
def home():
    return (Path(__file__).parent / "pagina.html").read_text(encoding="utf-8")


@app.get("/api/dias")
def dias():
    base = DESTINO / "_estudio"
    return sorted(p.name for p in base.glob("20*") if (p / "avaliacao.csv").exists())


@app.get("/api/dia/{dia}")
def dia_(dia: str):
    d, tri, ava, ids, rv = carregar(dia)
    ev, nmin = evs(dia), nit_min()
    cenas = {}
    for r in tri:
        stem = r["arquivo"][:-4]
        a = ava.get(stem, {})
        fv = rv["fotos"].get(stem, {})
        cenas.setdefault(r["cena"], []).append(dict(
            stem=stem, hora=r["data_hora"][11:19], local=r["local"], ave=r["ave"], nitidez=r["nitidez"],
            crop=r["crop"], estrelas=fv.get("estrelas", int(a.get("estrelas", 1))),
            estrelas_sugeridas=int(a.get("estrelas", 1)), origem=a.get("origem", ""), motivo=a.get("motivo", ""),
            existente=a.get("rating_xmp_existente", ""), paisagem=fv.get("paisagem", False), outro=fv.get("outro", ""),
            descartada=fv.get("descartada", False), ev=ev.get(stem, 0), editada=bool(ev),
            sug_desc=(int(a.get("estrelas", 1)) <= 2 and (r["ave"] != "sim" or "repetição" in a.get("motivo", "")
                      or (r["nitidez"] != "" and float(r["nitidez"]) < nmin)))))
    out = []
    for n, fotos in sorted(cenas.items(), key=lambda x: int(x[0])):
        i = ids.get(n, {})
        sug = [dict(nome=i.get(f"esp{k}", ""), p=i.get(f"p{k}", "")) for k in range(1, 6) if i.get(f"esp{k}")]
        out.append(dict(cena=int(n), hora=fotos[0]["hora"], local=fotos[0]["local"], fotos=fotos,
                        sugestoes=sug, confianca=i.get("confianca", ""), fonte=i.get("fonte", ""),
                        especie=rv["cenas"].get(n)))
    return out


@app.get("/img/{dia}/{tipo}/{nome}")
def img(dia: str, tipo: str, nome: str):
    if tipo not in ("crops", "prev", "crops_ed", "prev_ed") or "/" in nome:
        raise HTTPException(404)
    p = pasta(dia) / tipo / nome
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p)


@app.get("/api/original/{dia}/{stem}")
def original(dia: str, stem: str, ed: int = 0):
    """Prévia JPEG embutida no ARW em resolução total (para dar zoom nos detalhes). Só lê o RAW.
    Com ed=1 aplica a edição básica (mesmo EV da prévia clareada), em faixas para poupar memória."""
    import io
    import numpy as np
    import rawpy
    from fastapi.responses import Response
    from PIL import Image
    from ..edbasica import ajustar
    if not re.fullmatch(r"[A-Za-z0-9_]+(-\d+)?", stem):
        raise HTTPException(404)
    raw = rawmap(dia).get(stem) or next((p for p in (DESTINO / "_to_delete").glob("**/*") if eh_raw(p) and chave(p) == stem), None)
    if not raw:
        raise HTTPException(404)
    with rawpy.imread(str(raw)) as r:
        t = r.extract_thumb()
    if t.format != rawpy.ThumbFormat.JPEG:
        raise HTTPException(404)
    if not ed or stem not in evs(dia):
        return Response(t.data, media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})
    im = np.asarray(Image.open(io.BytesIO(t.data)).convert("RGB"))
    out = np.empty_like(im)
    passo = max(1, im.shape[0] // 8)
    for y in range(0, im.shape[0], passo):
        out[y:y + passo] = ajustar(im[y:y + passo], evs(dia)[stem])
    buf = io.BytesIO()
    Image.fromarray(out).save(buf, "JPEG", quality=92)
    return Response(buf.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})


class Est(BaseModel):
    dia: str
    stem: str
    estrelas: int


@app.post("/api/estrelas")
def estrelas(b: Est):
    d, tri, ava, ids, rv = carregar(b.dia)
    antes = rv["fotos"].get(b.stem, {}).get("estrelas", int(ava[b.stem]["estrelas"]))
    rv["fotos"].setdefault(b.stem, {})["estrelas"] = b.estrelas
    salvar_rv(b.dia, rv)
    corrigir(b.dia, b.stem, "estrelas", ava[b.stem]["estrelas"], b.estrelas)
    raw = rawmap(b.dia).get(b.stem)
    return {"xmp": atualizar_xmp(raw, rating=b.estrelas) if raw else "RAW não encontrado", "antes": antes}


class Esp(BaseModel):
    dia: str
    cena: int
    especie: str   # "Nome (Científico)"


@app.post("/api/especie")
def especie(b: Esp):
    d, tri, ava, ids, rv = carregar(b.dia)
    rv["cenas"][str(b.cena)] = b.especie
    salvar_rv(b.dia, rv)
    sug = ids.get(str(b.cena), {}).get("esp1", "")
    corrigir(b.dia, f"cena {b.cena}", "especie", sug, b.especie)
    raws = rawmap(b.dia)
    st = []
    for r in tri:
        if r["cena"] == str(b.cena) and r["ave"] == "sim" and r["arquivo"][:-4] in raws:
            fv = rv["fotos"].get(r["arquivo"][:-4], {})
            if fv.get("descartada") or fv.get("paisagem") or fv.get("outro"):
                continue
            st.append(atualizar_xmp(raws[r["arquivo"][:-4]], especie=b.especie))
    return {"xmp": sorted(set(st))}


class Pai(BaseModel):
    dia: str
    stem: str
    valor: bool


@app.post("/api/paisagem")
def paisagem(b: Pai):
    d, tri, ava, ids, rv = carregar(b.dia)
    rv["fotos"].setdefault(b.stem, {})["paisagem"] = b.valor
    salvar_rv(b.dia, rv)
    corrigir(b.dia, b.stem, "paisagem", "", b.valor)
    raw = rawmap(b.dia).get(b.stem)
    return {"xmp": atualizar_xmp(raw, paisagem=b.valor) if raw else "RAW não encontrado"}


class Out(BaseModel):
    dia: str
    stem: str
    nome: str = ""   # vazio = remove a marcação


@app.post("/api/outro")
def outro(b: Out):
    d, tri, ava, ids, rv = carregar(b.dia)
    nome = b.nome.strip()[:80]
    f = rv["fotos"].setdefault(b.stem, {})
    antes = f.get("outro", "")
    f["outro"] = nome
    if nome:
        f["paisagem"] = False
    salvar_rv(b.dia, rv)
    corrigir(b.dia, b.stem, "outro_animal", antes, nome)
    raw = rawmap(b.dia).get(b.stem)
    st = "RAW não encontrado"
    if raw:
        st = atualizar_xmp(raw, outro=nome)
        if nome:
            atualizar_xmp(raw, paisagem=False)
    return {"xmp": st}


class Desc(BaseModel):
    dia: str
    stem: str
    voltar: bool = False


def _registro(dia):
    return DADOS / f"registro_revisao_{datetime.now():%Y%m%d}.csv"


@app.post("/api/descartar")
def descartar(b: Desc):
    d, tri, ava, ids, rv = carregar(b.dia)
    raw = rawmap(b.dia).get(b.stem)
    alvo = DESTINO / "_to_delete" / "descartadas-na-revisao"
    f = rv["fotos"].setdefault(b.stem, {})
    reg = _registro(b.dia)
    novo = not reg.exists()
    if not b.voltar:
        if not raw:
            raise HTTPException(404, "RAW não encontrado (já descartado?)")
        if raw.parent.name != "RAW":          # mesmo nome em RAW-2/RAW-3: subpasta própria, sem renomear
            alvo = alvo / raw.parent.name
        alvo.mkdir(parents=True, exist_ok=True)
        with open(reg, "a", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            if novo:
                w.writerow(["origem", "destino"])
            for p in (raw, raw.with_suffix(".xmp")):
                if p.exists() and not (alvo / p.name).exists():
                    os.rename(p, alvo / p.name)
                    w.writerow([str(p), str(alvo / p.name)])
        f["descartada"] = True
        f["origem"] = str(raw.parent)
        corrigir(b.dia, b.stem + raw.suffix, "descarte", "", "sim")
    else:
        orig = Path(f.get("origem", ""))
        nome, _, n = b.stem.partition("-")
        if n:
            alvo = alvo / f"RAW-{n}"
        for p in [q for q in alvo.glob(nome + ".*") if eh_raw(q) or q.suffix.lower() == ".xmp"]:
            if orig.is_dir():
                os.rename(p, orig / p.name)
        f["descartada"] = False
        corrigir(b.dia, b.stem, "descarte", "sim", "desfeito")
    salvar_rv(b.dia, rv)
    return {"ok": True}


@app.get("/api/especies")
def buscar(q: str = ""):
    t = sem_acento(q).split()
    if not t:
        return []
    r = [e for e in ESPECIES if all(x in e["chave"] for x in t)]
    r.sort(key=lambda e: (not sem_acento(e["pt"]).startswith(t[0]), e["pt"]))
    return [dict(nome=f"{e['pt']} ({e['sci']})", en=e["en"]) for e in r[:20]]


def main(ficha_path: str):
    import uvicorn
    abrir(ficha_path)
    uvicorn.run(app, host="127.0.0.1", port=8790, log_level="warning")
