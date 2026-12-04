# Natviu Estúdio

Programa gratuito e de código aberto para observadores de aves. A ideia é levar as fotos do cartão
até o eBird e o WikiAves: organizar pastas, sugerir a espécie, dar estrelas, editar em lote, gerar o
JPEG, montar listas e ajudar a publicar. Para Mac e Windows, com a tela no navegador.

**Situação: em construção (Fase 1). Ainda não serve para o uso do dia a dia.** Não há instalador e a
tela nova não existe. O código aceita RAW da Sony (`.ARW`), Canon (`.CR2`, `.CR3`) e Nikon (`.NEF`),
mas só a Sony foi testada com fotos reais. Nada foi testado no Windows.

## Regras do programa

- Nada é apagado. Descarte vai para `_to_delete/`.
- Antes de mover ou renomear, o programa mostra o plano e espera o OK. Todo movimento tem registro e pode ser desfeito.
- Cada `.xmp` acompanha o seu RAW. `.xmp` que não foi criado pelo programa nunca é alterado.
- O RAW original não muda de nome.
- A data vem de dentro do arquivo.
- As fotos não saem do seu computador.
- A espécie é uma sugestão. Quem confirma é você.

## O que há aqui

| Pasta | O que é |
|---|---|
| `estudio/` | O motor, em Python |
| `regras/` | Regras em texto (nomes, estrelas, edição, exportação), que você pode mudar |
| `exemplos/` | Uma ficha de expedição fictícia |
| `testes/` | Testes de risco |
| `docs/` | Resultado dos testes |

## Para quem programa

Precisa de Python 3.9 ou mais novo e do
[LightCraft](https://github.com/storytold/lightcraft) (linha de comando) para gerar os JPEG.

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install -r requisitos.txt
```

```bash
.venv/bin/python -m estudio --help
```

Os arquivos de trabalho (inventário, plano, registros e listas do eBird) ficam em `~/NatviuEstudio`.
Para usar outra pasta, defina a variável `ESTUDIO_DADOS`.

A lista de nomes das espécies não vem no programa: a origem e a licença dos dados ainda precisam ser
resolvidas. O formato está em `exemplos/expedicao.yaml`.

## Peças e licenças

| Função | Peça | Licença |
|---|---|---|
| Achar a ave na foto | YOLOv8m (via `ultralytics`); RT-DETR como alternativa | AGPL-3.0; Apache-2.0 |
| Sugerir a espécie | BioCLIP | MIT (conferir antes de publicar) |
| Revelar o RAW | LightCraft | MIT ou Apache-2.0 |
| Reduzir ruído (opcional) | RawNIND | GPL-3.0 |

Os modelos são baixados na primeira vez. Nenhum vem dentro deste repositório.

## Licença

GPL-3.0. O texto está em [`LICENSE`](LICENSE).
