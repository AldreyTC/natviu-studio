"""Linha de comando: `python -m estudio <etapa> <ficha.yaml>`."""
import argparse
import sys


def main() -> None:
    p = argparse.ArgumentParser(prog="estudio", description="Natviu Estúdio")
    sub = p.add_subparsers(dest="etapa", required=True)

    inv = sub.add_parser("inventario", help="Etapa 1: só lê os arquivos e grava _estudio/inventario.csv")
    inv.add_argument("ficha", help="expedicoes/<ficha>.yaml")
    inv.add_argument("--saida", help="CSV de saída (padrão: inventario.csv na pasta de dados)")
    inv.add_argument("--processos", type=int, default=6, help="leituras em paralelo (padrão 6)")

    org = sub.add_parser("organizar", help="Etapa 2: plano de pastas (simula; --executar move o plano aprovado)")
    org.add_argument("ficha")
    org.add_argument("--executar", action="store_true", help="move o que está no plano_pastas.csv")
    des = sub.add_parser("desfazer", help="devolve ao lugar o que um registro_organizar_*.csv moveu")
    des.add_argument("registro")

    tri = sub.add_parser("triagem", help="Etapa 3: triagem automática de um dia (só lê os RAW)")
    tri.add_argument("ficha")
    tri.add_argument("--dia", required=True, help="AAAA-MM-DD")
    tri.add_argument("--processos", type=int, default=4)

    ide = sub.add_parser("identificar", help="Etapa 4: sugere a espécie (BioCLIP) nos recortes de um dia")
    ide.add_argument("ficha")
    ide.add_argument("--dia", required=True, help="AAAA-MM-DD")

    ava = sub.add_parser("avaliar", help="Etapa 5: dá as estrelas (--escrever grava .xmp novos)")
    ava.add_argument("ficha")
    ava.add_argument("--dia", required=True)
    ava.add_argument("--escrever", action="store_true", help="grava .xmp só para RAW sem .xmp")

    rev = sub.add_parser("revisar", help="Etapa 6: tela de revisão em http://127.0.0.1:8790")
    rev.add_argument("ficha")

    eb = sub.add_parser("clarear", help="Edição básica automática SÓ para ver melhor na revisão (prev_ed/ e crops_ed/)")
    eb.add_argument("ficha")
    eb.add_argument("--dia", required=True)

    ie = sub.add_parser("importar-ebird", help="Separa a exportação MyEBirdData.csv por dia da expedição")
    ie.add_argument("ficha")
    ie.add_argument("csv")

    ed = sub.add_parser("editar", help="Etapa 7: grava no .xmp a edição das fotos 4★/5★ (--simular não grava)")
    ed.add_argument("ficha")
    ed.add_argument("--dia", required=True)
    ed.add_argument("--simular", action="store_true")

    ex = sub.add_parser("exportar", help="JPEG das 5★ do dia, com recorte, luz e redução de ruído, em Editadas/")
    ex.add_argument("ficha")
    ex.add_argument("--dia", required=True)
    ex.add_argument("--apenas", nargs="*", help="só estes arquivos (nome do arquivo sem extensão)")

    ro = sub.add_parser("roteiro", help="Monta o roteiro a partir do arquivo do eBird (MyEBirdData.csv)")
    ro.add_argument("csv")
    ro.add_argument("--inicio", required=True, help="AAAA-MM-DD")
    ro.add_argument("--fim", required=True, help="AAAA-MM-DD")

    a = p.parse_args()
    if a.etapa == "roteiro":
        from .roteiro import rodar
        sys.exit(rodar(a.csv, a.inicio, a.fim))
    elif a.etapa == "inventario":
        from .inventario import rodar
        sys.exit(rodar(a.ficha, a.saida, a.processos))
    elif a.etapa == "organizar":
        from .organizar import rodar
        sys.exit(rodar(a.ficha, a.executar))
    elif a.etapa == "triagem":
        from .triagem import rodar
        sys.exit(rodar(a.ficha, a.dia, a.processos))
    elif a.etapa == "identificar":
        from .identificar import rodar
        sys.exit(rodar(a.ficha, a.dia))
    elif a.etapa == "avaliar":
        from .avaliar import rodar
        sys.exit(rodar(a.ficha, a.dia, a.escrever))
    elif a.etapa == "revisar":
        from .revisao.servidor import main as srv
        srv(a.ficha)
    elif a.etapa == "clarear":
        from .edbasica import rodar
        sys.exit(rodar(a.ficha, a.dia))
    elif a.etapa == "importar-ebird":
        from .importar_ebird import rodar
        sys.exit(rodar(a.ficha, a.csv))
    elif a.etapa == "exportar":
        from .exportar import rodar
        sys.exit(rodar(a.ficha, a.dia, a.apenas))
    elif a.etapa == "editar":
        from .editar import rodar
        sys.exit(rodar(a.ficha, a.dia, a.simular))
    elif a.etapa == "desfazer":
        from .organizar import desfazer
        sys.exit(desfazer(a.registro))


if __name__ == "__main__":
    main()
