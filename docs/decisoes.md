# Decisões

Decisões do Aldrey sobre o projeto. A mais nova vale sobre a mais antiga.

## 04/12/2026

| # | Assunto | Decisão |
|---|---|---|
| D1 | Licença | GPL-3.0 |
| D2 | Detector de aves | **YOLOv8m** (AGPL-3.0, compatível com a GPL-3.0), com a regra nova de escolher a ave principal. Acertou 90,4% no teste da Fase 0. O RT-DETR (Apache-2.0) fica como alternativa em `regras/detector.yaml` |
| D3 | Onde roda a tela | No computador: o Motor instalado entrega a tela no navegador |
| D4 | Repositório | Novo e aberto, na conta pessoal do Aldrey no GitHub, separado do Natviu, Avistur e Auvis. Ainda não foi criado |
| D5 | Tema escuro | Sim |
| D6 | Assinatura dos instaladores | Fica para a Fase 6 |
| — | Câmeras | Sony, Canon e Nikon (`.ARW`, `.CR2`, `.CR3`, `.NEF`) |
| — | Roteiro da expedição | O usuário digita na tela ou importa o arquivo do eBird (`MyEBirdData.csv`), informando a data de início e de fim |
| — | Nomes das espécies | A mesma base do Auvis (tabela `bird_taxa`: taxonomia do eBird com nomes em 9 idiomas). Se faltar algo, criar na API do Natviu uma rota para o Estúdio |
| — | E-mail dos commits | `contato@natviu.org` (o e-mail pessoal não fica público) |

### Notas

- **Nomes das espécies.** A API do Natviu já entrega a lista de um país com nome em português
  (`GET /api/ebird/species/BR?locale=pt_BR`, 3 s, testado em 04/12/2026). A lista de um estado
  (`/api/ebird/species/BR-PA`) deu tempo esgotado no mesmo dia: depende do eBird ao vivo. Na Fase 2
  o Estúdio guarda uma cópia local, para funcionar sem internet. Antes de publicar, conferir os termos
  de uso da taxonomia do eBird e dos nomes vindos do Wikidata.
- **E-mail.** Para o GitHub ligar os commits à conta, `contato@natviu.org` precisa estar cadastrado
  nela (Settings › Emails).
