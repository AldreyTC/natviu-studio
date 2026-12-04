from __future__ import annotations
"""Etapa 5: dá as estrelas sobre o resultado da triagem. Se houver avaliacao_manual.txt no dia
(`foto:estrelas:motivo`, uma por linha), ela vale; as demais candidatas recebem 2★.

Grava ratings.json e avaliacao.csv. Escreve .xmp NOVO só para RAW sem .xmp. Nunca altera .xmp
existente: nesses, a sugestão fica só no CSV.
"""
import csv
import json
from pathlib import Path
from xml.sax.saxutils import escape

import yaml

from .triagem import chave, xmp_rating
from .formatos import raws as raws_de

XMP = """<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="Natviu Estudio">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about=""
    xmlns:xmp="http://ns.adobe.com/xap/1.0/"
    xmlns:dc="http://purl.org/dc/elements/1.1/"
    xmp:Rating="{estrelas}"
    xmp:CreatorTool="Natviu Estudio">
   <dc:subject>
    <rdf:Bag>
{itens}
    </rdf:Bag>
   </dc:subject>
  </rdf:Description>
 </rdf:RDF>
</x:xmpmeta>
"""


def rodar(ficha_path: str, dia: str, escrever_xmp: bool) -> int:
    ficha = yaml.safe_load(open(ficha_path))
    out = Path(ficha["destino"]) / "_estudio" / dia
    tri = {r["arquivo"][:-4]: r for r in csv.DictReader(open(out / "triagem.csv", encoding="utf-8"))}
    idf = out / "ids_cenas.csv"
    ids = {r["cena"]: r for r in csv.DictReader(open(idf, encoding="utf-8"))} if idf.exists() else {}
    vistas = {}
    manual = out / "avaliacao_manual.txt"
    if manual.exists():
        for linha in manual.read_text(encoding="utf-8").splitlines():
            n, e, m = linha.split(":", 2)
            vistas[n] = (int(e), m)
    elif escrever_xmp:
        raise SystemExit("Sem avaliacao_manual.txt neste dia: não escrevo .xmp (rode sem --escrever).")
    raw_dir = {}
    for p in raws_de(Path(ficha["destino"]), f"*_{dia}/RAW*"):
        raw_dir[chave(p)] = p
    linhas, novos = [], 0
    for stem, r in tri.items():
        if stem in vistas:
            est, motivo = vistas[stem]
            origem = "visual"
        elif r["nota_auto"] in ("1", "2"):
            est, motivo, origem = int(r["nota_auto"]), r["motivo"], "automatica"
        elif manual.exists():
            est, motivo, origem = 2, "repetição de rajada, não avaliada visualmente", "automatica"
        else:  # dia só com triagem: sem nota até alguém avaliar
            est, motivo, origem = 0, "ainda sem avaliação", "sem avaliação"
        c = ids.get(r["cena"], {})
        esp = c.get("esp1", "") if (c.get("confianca") in ("provavel", "possivel") and r["ave"] == "sim") else ""
        arq = raw_dir.get(stem)
        existente = xmp_rating(str(arq)) if arq else ""
        acao = "sugestão apenas (já existe .xmp)" if (arq and arq.with_suffix(".xmp").exists()) else "xmp novo"
        if acao == "xmp novo" and arq and escrever_xmp:
            itens = [f"Natviu Estudio", f"Expedição {ficha['expedicao']}", f"Local {r['local']}"]
            itens.append(f"Espécie sugerida (não confirmada): {esp}" if esp else "ID-pendente")
            arq.with_suffix(".xmp").write_text(XMP.format(
                estrelas=est, itens="\n".join(f"     <rdf:li>{escape(i)}</rdf:li>" for i in itens)), encoding="utf-8")
            novos += 1
        linhas.append(dict(arquivo=stem + (arq.suffix if arq else ""), cena=r["cena"], estrelas=est, origem=origem, motivo=motivo,
                           especie_sugerida=esp, confianca=c.get("confianca", ""), rating_xmp_existente=existente,
                           acao=acao))
    linhas.sort(key=lambda x: x["arquivo"])
    with open(out / "avaliacao.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(linhas[0].keys()))
        w.writeheader()
        w.writerows(linhas)
    json.dump({l["arquivo"]: {"estrelas": l["estrelas"], "motivo": l["motivo"]} for l in linhas},
              open(out / "ratings.json", "w"), ensure_ascii=False, indent=1)
    from collections import Counter
    print("Estrelas:", dict(sorted(Counter(l["estrelas"] for l in linhas).items())))
    print(f".xmp novos escritos: {novos}" if escrever_xmp else "(simulação: nenhum .xmp escrito)")
    ex = [l for l in linhas if l["rating_xmp_existente"] != ""]
    if ex:
        igual = sum(1 for l in ex if str(l["estrelas"]) == l["rating_xmp_existente"])
        print(f"Comparado com os {len(ex)} .xmp existentes: nota igual em {igual}; "
              f"diferença de 1 ponto em {sum(1 for l in ex if abs(l['estrelas']-int(l['rating_xmp_existente']))==1)}")
    return 0
