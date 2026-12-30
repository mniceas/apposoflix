Tudo roda **no seu computador**: o áudio e as legendas não são enviados para nenhum serviço.

Os comandos estão no botão direito dos vídeos:

![Menu do botão direito](menu.jpg)

| O vídeo tem | Use |
|---|---|
| Legenda em outro idioma | *Traduzir legenda para português* |
| Nenhuma legenda | *Gerar legenda em português pelo áudio* (transcreve e traduz) |
| Nenhuma, e você quer na língua falada | *Gerar legenda pelo áudio, na língua falada* |
| Só legenda de imagem (PGS, de Blu-ray) em inglês | *Traduzir*: o texto é lido antes com o Tesseract |
| Legenda de imagem no seu idioma | *Transformar legenda de imagem em texto (SRT)* |

A tradução sai no **seu idioma principal** (o primeiro da lista em *Configurações → Idiomas e legendas*), se ele for português do Brasil ou inglês, os dois em que foi testada. Os nomes dos comandos acompanham: com inglês em primeiro, o menu diz *Traduzir legenda para inglês*.

## Legenda de imagem vira texto
As legendas de Blu-ray (PGS) são **imagens**, não texto: não dá para editar, não cabem em MP4 e alguns aparelhos não mostram. Clique com o botão direito na legenda, ou nos vídeos da lista, e escolha **Transformar em texto (SRT)**.

- A legenda nova entra como faixa, com os mesmos tempos e no lugar da de imagem, que fica desmarcada. Nada muda no vídeo até você processar.
- Leva poucos segundos por filme (cerca de 900 falas em 4 a 14 s) e roda no seu computador.
- Lê português, inglês, espanhol, francês, alemão e italiano. Se faltar um idioma, o app oferece um download de 14 MB, que você remove quando quiser em *Configurações → Tradução e transcrição → Extras opcionais*.
- Pode trocar uma letra ou outra, principalmente em itálico: confira as falas (📄).

As de DVD (VobSub) ainda não dá para ler.

## Outros idiomas: japonês, chinês, coreano, hindi…
A transcrição entende dezenas de idiomas. Antes de transcrever, o app **ouve o áudio** para saber a língua falada (veja [[Faixas e idiomas]]). Assim a abertura cantada ou um trecho em outra língua não engana o modelo.

Na tradução, japonês, chinês, coreano, hindi, árabe, russo e afins **passam pelo inglês** antes do português. Medido em animes com a legenda brasileira oficial, isso deixou a tradução bem mais fiel (japonês de 32,6 para 37,8 pontos; chinês de 28,8 para 35,1) e fala por fala, sem frases cortadas no lugar errado. Leva o dobro do tempo (cerca de 3 min por episódio). Espanhol, francês e italiano, próximos do português, vão direto. Para o inglês, todos vão direto, em cerca de 2 min.

**Hindi:** há um modelo opcional (1,1 GB) que ouve hindi e já escreve em inglês. Medido em dois trechos de um filme com a legenda brasileira oficial, foi de 31 para 48 e de 28 para 44 pontos. Instale e remova em *Configurações → Tradução e transcrição → Extras opcionais*. Ele só é usado em *Gerar legenda em português pelo áudio* (ou em inglês, se esse é o seu idioma principal). Em japonês, chinês e coreano o resultado empatou com o do modelo comum, por isso nesses o app não o usa.

## Nomes da série
Se outros episódios da mesma pasta já têm uma boa legenda em português, o app tira dela os **nomes de personagens, lugares e termos** ("Pavilhão Nebulin", "Seita do Vento Quieto") e passa ao tradutor, que passa a escrevê-los do mesmo jeito. Medido num desenho chinês: os nomes certos foram de 6 para 10 em 11 vezes. O resto da frase não muda. Só entram legendas de texto completas, não feitas pelo próprio app nem com cara de tradução automática; o episódio que está sendo traduzido nunca entra. Nada vem da internet.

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
