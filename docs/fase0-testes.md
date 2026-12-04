# Fase 0 · Testes de risco

04/12/2026. Computador usado: Mac com Apple M2, 8 núcleos, 8 GB, na tomada.

## Resumo

| Teste | Resultado | O que falta |
|---|---|---|
| a) LightCraft e RawNIND no Windows | **Há versão para Windows**, com a linha de comando. O modelo de ruído é um arquivo que serve nos três sistemas | Rodar de verdade num Windows |
| b) Detector novo contra o YOLOv8m | **RT-DETR fica perto do atual**: um pouco abaixo no total, acima onde o atual errava. **Decisão: fica o YOLOv8m** | Nada |
| c) Tempo sem placa de vídeo | **Aceitável em lote.** Cerca de 1 s por foto para preparar; 10 s por JPEG; 30 a 50 s com redução de ruído | Medir num Windows comum |

## a) LightCraft e RawNIND no Windows (pesquisa)

Não há Windows nesta máquina. Nada foi executado no Windows.

**Visto nas páginas do projeto** ([storytold/lightcraft](https://github.com/storytold/lightcraft), versão 0.22.0, de 28/11/2026):

- A versão tem instalador (`.msi`) e pacote portátil (`.zip`) para Windows x64, arm64 e x86.
- O roteiro de montagem (`packaging/windows/package.ps1`) compila e coloca `lightcraft-cli.exe` junto
  de `lightcraft.exe`, e o instalador também o lista. Os programas são assinados.
  Não existe, como no Mac, um download separado só da linha de comando.
- Sem placa de vídeo, o LightCraft faz as mesmas contas no processador (`LIGHTCRAFT_GPU=0` força isso).
- Licença MIT ou Apache-2.0.

**RawNIND.** Não precisamos do programa de pesquisa do RawNIND. O que usamos é o modelo (arquivo
`.onnx`, 31 MB, GPL-3.0), executado pelo próprio LightCraft, no processador ou na placa de vídeo.
Por isso não há "versão para Windows" do modelo: o mesmo arquivo serve.

**Pontos de atenção**

- O LightCraft **não traz o modelo** e a versão padrão não oferece o download. O Estúdio terá de baixar o
  modelo (de [darktable-ai](https://github.com/darktable-org/darktable-ai/tree/master/models/rawdenoise-nind)),
  mostrar a licença e instalar com o comando `denoise.models.install`. Há um redutor interno sem modelo
  como reserva.
- Há um [relato aberto](https://github.com/storytold/lightcraft/issues/4551) de que, em placa de vídeo lenta
  no Windows, a redução de ruído pode ser interrompida pelo sistema. Saída: usar o processador.
- O projeto é muito novo (criado em setembro de 2026) e muda depressa. Convém fixar a versão 0.22.0 e
  testar antes de atualizar.

**Não conferido:** o conteúdo do `.zip` para Windows (não foi baixado) e o funcionamento real.

## b) Detector de aves

### Como foi medido

- 1.064 fotos de aves de um acervo já processado, com a caixa da ave conferida. Só leitura.
- Todos os detectores receberam a mesma prévia de 1600 px. Código: [`testes/detector.py`](../testes/detector.py).
- "Escolhida certa": a caixa que o programa tomaria como ave principal coincide com a conferida
  (sobreposição de 50% ou mais). "Achou": alguma das caixas coincide.

**Cuidado com o gabarito.** Em 721 fotos a caixa conferida é a própria caixa do YOLOv8 que foi aceita:
isso favorece o YOLOv8. Nas outras 343 a caixa foi marcada à mão (grade grosseira, de 10 em 10%),
em geral porque o YOLOv8 tinha errado: isso o desfavorece. Nenhum dos dois grupos é neutro.

### Escolha da ave principal

O programa antigo escolhia pela conta "confiança × área". Com os detectores novos, que devolvem muitas
caixas fracas, isso erra muito (RT-DETR 640: 78,6%). A regra nova é "confiança⁴ × raiz da área".
Ela foi ajustada em metade dos dias e conferida na outra metade (a conferência não ficou pior que o
ajuste). A regra nova também melhora o YOLOv8.

### Resultado (% das fotos)

| Detector e ajuste | Escolhida certa (todas) | Achou (todas) | Escolhida certa nas 721 | Escolhida certa nas 343 à mão |
|---|---|---|---|---|
| **YOLOv8m como é hoje** (1280, regra antiga, limite 0,08) | **88,5** | **94,1** | 94,5 | 76,1 |
| YOLOv8m com a regra nova | 90,4 | 94,1 | 95,7 | 79,3 |
| RT-DETR 640, limite 0,08 | 87,1 | 93,7 | 88,9 | 83,4 |
| **RT-DETR 640, limite 0,2 (adotado)** | **85,5** | **90,6** | 87,4 | 81,6 |
| RT-DETR 1280, limite 0,08 | 88,0 | 94,7 | 90,7 | 82,2 |
| RT-DETR 1280, limite 0,2 | 87,4 | 92,5 | 90,4 | 81,0 |
| D-FINE grande 640, limite 0,08 | 85,2 | 94,7 | 87,1 | 81,3 |
| D-FINE grande 1280, limite 0,08 | 86,7 | 94,7 | 89,3 | 81,0 |
| D-FINE médio 640, limite 0,08 | 82,0 | 95,6 | 82,1 | 81,9 |
| D-FINE médio 1280, limite 0,08 | 82,4 | 93,9 | 84,9 | 77,3 |

YOLOX não foi testado: os pesos oficiais vêm num formato que executa código ao abrir, e os dois
candidatos testados já bastaram.

### Fotos em que o YOLOv8 não via ave

De 1.012 fotos sem ave segundo o YOLOv8, uma amostra de 200 foi dada ao RT-DETR 640. Ele viu algo em 93
(limite 0,2) e em 53 (limite 0,35). Olhando 24 delas, várias têm ave clara que o YOLOv8 perdeu (no céu,
na água, na folhagem) e algumas são alarme falso (uma mancha na estrada). **É impressão visual, não
medida:** não há gabarito de fotos sem ave.

### Decisão (Aldrey, 04/12/2026)

**Fica o YOLOv8m** (1280 px, limite 0,08), agora com a regra nova de escolher a ave principal
(90,4%). Como o projeto é aberto (GPL-3.0), a licença AGPL-3.0 do YOLOv8 não é obstáculo: as duas
são compatíveis. O RT-DETR continua disponível em `regras/detector.yaml` para quem não quiser AGPL.

### Conclusão do teste (antes da decisão)

O teste indicava o **RT-DETR (`PekingU/rtdetr_r50vd`, Apache-2.0) a 640 px**, com limite 0,2.

- No total fica 3 pontos abaixo do programa de hoje (85,5 contra 88,5). Com limite 0,08, 1,4 ponto.
- Nos casos em que o atual errava, fica 5,5 pontos acima.
- É mais rápido: 0,30 s contra 0,74 s por foto no processador.

"Qualidade igual" é uma leitura razoável, não uma certeza. O limite de confiança e o limite usado para
juntar aves vizinhas no corte (0,35) precisam ser calibrados na Fase 2 com um dia revisado do zero.
Para voltar atrás ou mudar o tamanho, basta editar `regras/detector.yaml`.

## c) Tempo por foto sem placa de vídeo

### Medido (Mac M2, placa de vídeo desligada)

RAW de cerca de 29 MP (6224 × 4672), cópias em disco interno.

| Passo | Tempo |
|---|---|
| Abrir a prévia do RAW, salvar e medir nitidez | 0,22 s por foto |
| Achar a ave (RT-DETR 640) | 0,30 s por foto (0,33 s com 2 linhas de processamento) |
| RT-DETR 1280, para comparação | 1,38 s por foto |
| Sugerir a espécie (BioCLIP) | 0,06 s por recorte, mais 2 s para carregar |
| Triagem completa de 20 fotos pelo programa | 16 s |
| Identificar 18 recortes pelo programa | 23 s (a maior parte é preparar a lista de 971 espécies) |
| Clarear 20 prévias | 3,8 s |
| Prévia de 1400 px ao mexer num controle | **1,3 s** |
| JPEG final sem redução de ruído por IA | 4 a 5 s o arquivo; **cerca de 10 s** com as medidas de luz |
| JPEG final com redução de ruído por IA (ISO 3200) | **30 a 50 s** |
| Exportar 6 fotos (2 com redução por IA) | 127 s |
| Pico de memória | cerca de 3 GB (detector e BioCLIP; o mesmo no LightCraft com ruído por IA) |

Todo o caminho (inventário, organizar, desfazer, triagem, identificar, estrelas, edição e JPEG) rodou
com o código novo.

### Estimativa (não medida)

Um notebook Windows comum, sem placa de vídeo, deve ser **2 a 4 vezes mais lento** que este Mac, cujo
processador é forte para essas contas. Para um dia de 200 fotos com 30 JPEG (5 com ruído por IA):

| | Este Mac, só processador (calculado das medidas) | Windows comum (estimado) |
|---|---|---|
| Preparar as 200 fotos | cerca de 3 min | 6 a 12 min |
| Gerar os 30 JPEG | cerca de 9 min | 18 a 36 min |

### O que isso muda no plano

- Lote: serve, em fila, com pausa e retomada.
- Redução de ruído por IA: opção que o usuário liga, com aviso de tempo.
- Edição ao vivo (Fase 3): **não será instantânea** por este caminho. 1,3 s no Mac, talvez 3 a 5 s num
  Windows comum. Vale testar o LightCraft ligado o tempo todo e uma prévia menor.
- Memória: pedir **8 GB no mínimo**.
