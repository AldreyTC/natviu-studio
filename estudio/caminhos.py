"""Onde ficam as regras (no programa) e os dados de trabalho (na pasta do usuário)."""
import os
from pathlib import Path

PROGRAMA = Path(__file__).resolve().parent.parent
REGRAS = PROGRAMA / "regras"
# inventário, plano, registros e listas do eBird: nunca dentro do repositório do programa
DADOS = Path(os.environ.get("ESTUDIO_DADOS", Path.home() / "NatviuEstudio")).expanduser()
