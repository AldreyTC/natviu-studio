from __future__ import annotations
"""Etapa 4: sugere a espécie com o BioCLIP, só entre as espécies das listas do eBird do usuário.

A lista de espécies da região (nomes) vem do arquivo indicado em `lista_especies` na ficha: JSON com
[{"code", "pt", "en", "sci", "order", "family", "states"}]. As listas do dia vêm de `importar-ebird`.
Sem lista que cubra a foto, a sugestão vale só como palpite do estado.
Por cena: média das probabilidades dos recortes. Confiança: ≥0,5 provável; 0,3–0,5 possível;
< 0,3 sem ID. Espécie é SUGERIDA, nunca afirmada (o usuário confirma na revisão).
Grava ids_fotos.csv e ids_cenas.csv em <destino>/_estudio/<dia>/.
"""
import csv
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import yaml

from .caminhos import DADOS

MOLDES = ["a photo of {sci}.",
          "a photo of Animalia Chordata Aves {order} {family} {sci} with common name {en}."]
# exóticas, domésticas e fujonas (códigos do eBird): nunca candidatas
EXCLUIR = {"emu1", "empgoo", "cangoo", "mutswa", "rudshe", "comshe", "recpoc", "helgui", "wiltur", "compea", "redjun",
           "emedov2", "diadov1", "rorpar", "pahros1", "budger", "peflov", "fislov1", "yeclov", "labcro1", "piecro1",
           "rewbul", "eursta", "eurrob1", "zebfin2", "eaywag1", "eurgol", "gragoo", "blkswa", "brnpel"}


def rotulo(p):
    return "provavel" if p >= 0.5 else "possivel" if p >= 0.3 else "sem ID"


def rodar(ficha_path: str, dia: str) -> int:
    import open_clip
    import torch
    from PIL import Image
    ficha = yaml.safe_load(open(ficha_path))
    uf_sigla = ficha["sigla_estado"]
    out = Path(ficha["destino"]) / "_estudio" / dia
    linhas = [r for r in csv.DictReader(open(out / "triagem.csv", encoding="utf-8")) if r["crop"]]
    if not linhas:
        print("Sem recortes.")
        return 1
    # local do trecho -> hotspot do eBird (do roteiro)
    from .organizar import limpa
    hot = {limpa(t["local"]): t["hotspot"] for d in ficha["roteiro"] for t in d["trechos"] if t.get("hotspot")}

    esp = [e for e in json.loads(Path(ficha["lista_especies"]).expanduser().read_text(encoding="utf-8")) if uf_sigla in e["states"] and e["code"] not in EXCLUIR]
    print(f"{len(esp)} espécies do estado; {len(linhas)} recortes. Carregando BioCLIP…", flush=True)
    torch.set_num_threads(4)
    modelo, _, pre = open_clip.create_model_and_transforms("hf-hub:imageomics/bioclip")
    tok = open_clip.get_tokenizer("hf-hub:imageomics/bioclip")
    modelo.eval()
    with torch.no_grad():
        vts = []
        for m in MOLDES:
            fr = [m.format(**e) for e in esp]
            v = torch.cat([modelo.encode_text(tok(fr[i:i + 128])) for i in range(0, len(fr), 128)])
            vts.append(v / v.norm(dim=-1, keepdim=True))
        vt = sum(vts)
        vt = (vt / vt.norm(dim=-1, keepdim=True)).numpy()

    def quadrado(im):
        w, h = im.size
        s = max(w, h)
        fundo = Image.new("RGB", (s, s), tuple(int(c) for c in np.asarray(im).reshape(-1, 3).mean(0)))
        fundo.paste(im, ((s - w) // 2, (s - h) // 2))
        return fundo

    vecs = []
    with torch.no_grad():
        for i in range(0, len(linhas), 16):
            x = torch.stack([pre(quadrado(Image.open(out / r["crop"]).convert("RGB"))) for r in linhas[i:i + 16]])
            v = modelo.encode_image(x)
            vecs.append(v / v.norm(dim=-1, keepdim=True))
    logits = 100.0 * torch.cat(vecs).numpy() @ vt.T          # (recortes, espécies do estado)

    def softmax(l, mask=None):
        if mask is not None:
            l = np.where(mask[None, :], l, -1e9)
        e = np.exp(l - l.max(1, keepdims=True))
        return e / e.sum(1, keepdims=True)

    # listas do eBird do dia (<dados>/ebird_listas/<dia>.json), se existirem
    lista_dia = DADOS / "ebird_listas" / f"{dia}.json"
    listas_dia = []   # [(locId, {nomes científicos}, {códigos})]
    if lista_dia.exists():
        for l in json.loads(lista_dia.read_text())["listas"]:
            sci = {e["sci"] for e in l.get("especies", [])}
            cod = set(l["codigos"].split(",")) if l.get("codigos") else set()
            listas_dia.append((l["locId"], sci, cod, l.get("hora", ""), l.get("duracao_min", "")))
        print(f"  listas do eBird do dia: {len(listas_dia)} lista(s), {len(set().union(*[x[1] for x in listas_dia] or [set()]))} espécies")

    def minutos(h):
        a, b = h.split(":")[:2]
        return int(a) * 60 + int(b)

    def mascara_lista(loc, hora=""):
        """A lista é a referência. Primeiro as listas que cobrem o horário (±20 min);
        senão as do mesmo local; senão todas as do dia."""
        cobre = []
        if hora:
            m = minutos(hora)
            cobre = [x for x in listas_dia if x[3] and minutos(x[3]) - 20 <= m <= minutos(x[3]) + int(float(x[4] or 0)) + 20]
        ls = cobre or [x for x in listas_dia if x[0] == loc]
        if not ls:
            return None
        sci = set().union(*[x[1] for x in ls])
        cod = set().union(*[x[2] for x in ls])
        return np.array([(e["sci"] in sci) or (e["code"] in cod) for e in esp])
    estado = softmax(logits)

    def nome(j):
        return f"{esp[j]['pt'][:1].upper()}{esp[j]['pt'][1:]} ({esp[j]['sci']})"

    por_cena = defaultdict(list)
    for i, r in enumerate(linhas):
        por_cena[r["cena"]].append(i)
    cenas_saida, foto_fonte = [], {}
    for c, idx in por_cena.items():
        local = linhas[idx[0]]["local"]
        loc = hot.get(local)
        fonte, p = "estado", estado[idx].mean(0)
        hora = linhas[idx[0]]["data_hora"][11:16]
        m = mascara_lista(loc, hora) if listas_dia else None
        if m is not None and m.sum() >= 1:
            massa = float(p[m].sum())          # só informativo: quanto o modelo poria na lista sem a restrição
            fonte, p = f"lista do dia {loc} (peso no estado {massa:.2f})", softmax(logits[idx], m).mean(0)
        top = np.argsort(-p)[:5]
        cenas_saida.append([c, linhas[idx[0]]["arquivo"], linhas[idx[-1]]["arquivo"], linhas[idx[0]]["data_hora"][11:19],
                            len(idx), local, fonte, rotulo(p[top[0]])]
                           + [x for j in top for x in (nome(j), f"{p[j]:.2f}")])
        for i in idx:
            foto_fonte[i] = (fonte, mascara_lista(loc, linhas[i]["data_hora"][11:16]) if fonte.startswith("lista") else None)

    cab5 = [x for k in range(1, 6) for x in (f"esp{k}", f"p{k}")]
    with open(out / "ids_cenas.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["cena", "primeira", "ultima", "hora", "n_recortes", "local", "fonte", "confianca"] + cab5)
        w.writerows(sorted(cenas_saida, key=lambda x: int(x[0])))
    with open(out / "ids_fotos.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["arquivo", "cena", "fonte", "confianca"] + cab5)
        for i, r in enumerate(linhas):
            fonte, m = foto_fonte[i]
            p = softmax(logits[i:i + 1], m)[0]
            top = np.argsort(-p)[:5]
            w.writerow([r["arquivo"], r["cena"], fonte, rotulo(p[top[0]])] + [x for j in top for x in (nome(j), f"{p[j]:.2f}")])
    conf = [x[7] for x in cenas_saida]
    print(f"{len(cenas_saida)} cenas: provável {conf.count('provavel')}, possível {conf.count('possivel')}, "
          f"sem ID {conf.count('sem ID')}. Saída: {out}")
    return 0
