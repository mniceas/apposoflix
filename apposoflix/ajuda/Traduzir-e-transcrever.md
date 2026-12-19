Tudo roda **no seu computador**: o áudio e as legendas não são enviados para nenhum serviço.

Os comandos estão no botão direito dos vídeos:

![Menu do botão direito](menu.jpg)

| O vídeo tem | Use |
|---|---|
| Legenda em outro idioma | *Traduzir legenda para português (Brasil)* |
| Nenhuma legenda | *Gerar legenda em português pelo áudio* (transcreve e traduz) |
| Nenhuma, e você quer na língua falada | *Gerar legenda pelo áudio, na língua falada* |
| Só legenda de imagem (PGS, de Blu-ray) em inglês | *Traduzir*: o texto é lido antes com o Tesseract |

A tradução é sempre para português do Brasil, o único idioma em que foi testada.

## Modelos de tradução
![Modelo de tradução nas configurações](traducao.jpg)

**Basta o recomendado**, `translategemma:4b`, o mais leve. Os outros ficam atrás de *Mostrar outros modelos* e nenhum é instalado sem você pedir.

| Modelo | Tamanho | Tempo por episódio* |
|---|---|---|
| `translategemma:4b` (recomendado) | 3,3 GB | ~2 min |
| `translategemma:12b` | 8,1 GB | ~12 min |

\* Medido numa RX 7600 de 8 GB, sem outro programa usando a placa. A transcrição de um episódio de 45 min levou cerca de 1 min na mesma placa; só no processador demora bem mais.

## Enquanto isso
A aba continua livre: dá para ajustar faixas e processar outros vídeos. A tradução tem fila, andamento e *Parar* próprios. Vídeos que ainda esperam a legenda ficam para depois.

**Jogo aberto?** Antes de usar a placa de vídeo ou comprimir, o app vê se ela (AMD) ou o processador já está ocupado e pergunta se continua. Se você esperar, começa sozinho quando liberar.

> É tradução automática. Erra nomes, gênero e expressões: confira antes de guardar.
