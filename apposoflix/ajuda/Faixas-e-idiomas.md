Clique num vídeo para ver as faixas dele: áudios e legendas, de dentro do vídeo ou de arquivos.

| Coluna | Para que serve |
|---|---|
| **Manter** | Desmarcada, a faixa não entra no arquivo novo |
| **Nome da faixa** | O texto que o player mostra. Vazio, a faixa vai com o nome do idioma em português ("Coreano", "Português Brasileiro"), que aparece em cinza no campo |
| **Idioma** | Reconhecido pelo nome do arquivo, pelo nome da faixa ou pelo texto da legenda. Legenda marcada só como "português" tem a variante descoberta pelo texto ("está fazendo", "você" × "está a fazer", "tu"): Brasil ou Portugal; sem pistas, vale a do Brasil |
| **Padrão** | A que começa ligada; uma por tipo |
| **Forçada** | Legenda só de placas e falas em outra língua |
| **Sincronia** | Atraso ou avanço em segundos; *Auto* acerta sozinho |

As setas mudam a ordem, e o botão no fim da linha toca 20 s do áudio ou mostra as primeiras falas da legenda, com a opção de editá-las.

O botão direito numa faixa também a remove, só deste vídeo ou de todos os vídeos da aba. O arquivo original não muda até você processar.

## Editar as falas de uma legenda
Botão direito na legenda → **Editar as falas…**. Vale para legendas de arquivo e de dentro do vídeo. Legenda de imagem (PGS) precisa virar texto antes: *Transformar em texto (SRT)*, no mesmo menu.

![Editor de falas](falas.jpg)

- **Texto**: clique na fala e escreva embaixo. A imagem mostra o vídeo no começo dela.
- **Tempo**: arraste as bordas da fala na onda do som, ou escreva em *Começa* e *Termina*. Os tempos são os do vídeo, já com a sincronia da faixa.
- **Adicionar, Dividir, Juntar e Apagar**: *Dividir* corta onde está o cursor no texto.
- **Mudar o tempo…**: adianta ou atrasa só as selecionadas, dali em diante ou todas.
- **Localizar** (`Ctrl+F`): acha e troca um nome em todas as falas de uma vez.
- **Conferir** (`F8`): passa pelas falas rápidas demais para ler, que se cruzam, sem texto ou com tempo errado. São só avisos.
- **Comparar com outra legenda**: mostra o que outra legenda do vídeo diz naquele momento, útil para revisar uma tradução.
- **Ver no player**: abre um trecho com as falas como estão, mesmo sem salvar.

`Ctrl+Z` desfaz, `Ctrl+↓` e `Ctrl+↑` passam de uma fala para outra, e `Ctrl+S` salva.

**O arquivo original não muda.** O app salva uma cópia, que entra nas faixas no lugar da original e vai para o vídeo quando você processar. Para desistir: botão direito → *Voltar à legenda original*. Se fechar o app antes de processar, a cópia fica guardada, e o editor oferece continuar dela. Numa legenda ASS, estilos e posições ficam como estavam.

## Dublagem no seu idioma
Quando o vídeo não tem áudio no seu idioma principal, o app procura nas suas bibliotecas, em Downloads e na última pasta usada em *Adicionar vídeo ou áudio…* outra cópia do mesmo episódio ou filme que tenha. Se achar, um aviso em cima da lista oferece **Juntar a dublagem**: traz só esse áudio e acerta a sincronia pelo som. O outro arquivo não muda. Se você fechar o aviso, a coluna *Status* continua dizendo *dublagem para juntar*, e o botão direito no vídeo faz o mesmo.

Se não achar, o painel de informações (`F9`) mostra:
- **Dublagem**: se ela existe, segundo o [MyDubList](https://mydublist.com). A lista só cobre animes e não separa português do Brasil e de Portugal.
- **Onde assistir**: os serviços que têm a obra no seu país (dados do JustWatch, pelo TMDB). Eles não dizem o idioma do áudio: confira lá.

O app não procura nem baixa áudio na internet, e nada sobre os seus arquivos vai para o MyDubList: a lista é baixada inteira e consultada no seu computador. Precisa da chave do TMDB. Para desligar: *Configurações → Idiomas → Procurar a dublagem no meu idioma*.

## Capítulos
São os pontos para pular de cena no player. Quando o vídeo tem capítulos, a última linha da lista mostra quantos são, os tempos e os nomes (muitos arquivos vêm sem nome). Eles vão para o arquivo novo; **desmarque a linha** para tirar. O botão direito nela tira ou mantém os capítulos de todos os vídeos da aba. Ao juntar dois vídeos, valem os capítulos do vídeo de onde vem a imagem.

Para mudar, clique no **lápis** da linha, ou use o botão direito → *Editar os capítulos…*:
- **Tempo e nome**: clique duas vezes e escreva. O tempo é `horas:minutos:segundos`, como `0:22:18`.
- **Adicionar** e **Tirar**; *Ver este ponto* abre no seu player um trecho a partir dali.
- **Nomes em português**: Intro vira Abertura, Credits vira Créditos, Part 01 vira Parte 1. Se o seu player pula a abertura sozinho, ele pode depender dos nomes em inglês.
- **Trocar os mesmos nomes nos outros vídeos**: leva só os nomes; os tempos de cada episódio ficam.

Vídeo sem capítulos: botão direito nas faixas → *Criar capítulos…*.

![Editor de capítulos](capitulos.jpg)

## Nomes de grupo e de site
Muito arquivo traz no nome da faixa quem o publicou ou dados técnicos: “[Grupo]_CR_AAC”, “DTS 1509 Kbps”. O app tira isso ao abrir, e a faixa vai com o nome do idioma. Passe o mouse no campo para ver o que está no arquivo. Nomes que dizem algo (“Comentários do diretor”, “Dublagem clássica”) ficam. Para desligar: *Configurações → Idiomas e legendas → Tirar nomes de grupo e de site do nome das faixas*.

## Mudar só as etiquetas
Trocar idioma, nome, padrão ou forçada não exige copiar o vídeo. O app altera **o próprio arquivo**, em menos de um segundo, quando:
- o vídeo é MKV e continua MKV, sem compressão;
- *Mandar o original para a lixeira* está marcado, ou você escolheu substituir os originais no *Verificar*;
- nenhuma faixa entra, sai, muda de ordem ou de sincronia.

Como o arquivo é o mesmo, **não vai cópia para a lixeira**, e o app avisa antes. Ele guarda o cabeçalho antigo enquanto grava, confere o arquivo depois e, se algo não bater ou faltar luz, devolve o que era. Se não couber no espaço do cabeçalho, se o destino for outro disco ou se o arquivo tiver um segundo nome no disco (um torrent semeando por link), ele copia as faixas como sempre. Para sempre copiar: *Configurações → Idiomas e legendas → Se só mudam as etiquetas, alterar o próprio arquivo*.

## Juntar dois vídeos (imagem de um, áudio do outro)
Tem a imagem em 4K, mas a dublagem só no 720p? Abra um deles e clique em **Adicionar vídeo ou áudio…**, embaixo das faixas, ou arraste o outro arquivo até a lista de faixas. Numa temporada, arraste a pasta inteira das dublagens: cada uma entra no seu episódio.

1. O outro vídeo entra na lista com tudo o que tem: a imagem, os áudios e as legendas. *Vídeo 1* é o que você abriu, *Vídeo 2* é o adicionado, e cada faixa diz de qual deles veio.
2. **Escolha a imagem** marcando o vídeo na lista. O ▶ no fim da linha abre cada um no seu player, para comparar.
3. Deixe marcados os áudios e as legendas que quer. O app compara a música e os efeitos dos dois vídeos e acerta a sincronia, mesmo com a dublagem em outro idioma: uns 15 s por episódio, 30 s num filme. Trocar a imagem refaz a conta sozinho.

Para uma temporada, selecione todos os arquivos de uma vez: cada um vai para o episódio certo, e uma janela pergunta o que trazer. Um arquivo só de áudio também serve.

- **O original é o vídeo que você abriu**: o nome, a pasta e *Mandar o original para a lixeira* valem para ele. O adicionado nunca é alterado nem apagado.
- **Nada é recomprimido**: o áudio é copiado como está.
- **Cenas a mais ou a menos** (✂ na Sincronia): o que sobra sai; onde falta dublagem, o áudio fica mudo. Confira perto dos cortes em *Testar um trecho*, com o áudio selecionado na lista.
- **Outra velocidade** (versões de 25 quadros por segundo): só dá para encaixar recomprimindo aquele áudio. O app pergunta antes.
- Se o Status disser *confira a sincronia*, o som dos dois não bateu: pode ser outro episódio, ou uma versão muito diferente.

Um áudio que já está dentro do vídeo, mas fora de tempo, também se acerta com *Auto*, na coluna Sincronia.

## Áudio sem idioma marcado
Muito vídeo vem com o áudio “indefinido”. Com o modelo de transcrição instalado, o app **ouve 6 trechos** de cada áudio assim, em segundo plano, uns 6 s por vídeo. Quando tem certeza, marca o idioma, e a coluna Status diz *idioma do áudio descoberto*. Na dúvida, não muda nada e mostra o palpite (*talvez japonês, confira*).

Para conferir um áudio já marcado, use o botão direito nele: *Descobrir o idioma deste áudio pelo som*. Se o que se ouve não bate com a marca, o app pergunta se troca.

O app confere o palpite do modelo pelo texto que ele escreve (kana é japonês, hangul é coreano…), porque só o palpite engana: num anime antigo, o modelo disse *coreano, 99%* e transcreveu japonês. Para desligar: *Configurações → Idiomas e legendas → Descobrir pelo som o idioma dos áudios sem idioma marcado*.

## Legenda queimada na imagem
Alguns vídeos já trazem as falas **escritas na própria imagem**, sem faixa de legenda. Ela não dá para tirar nem trocar, e também não aparece na lista de faixas. Quando o vídeo não tem legenda nem áudio no seu idioma, o app lê a parte de baixo de alguns quadros, em segundo plano. Se achar falas escritas, a coluna Legendas mostra *🇧🇷 na imagem* e o Status diz *legenda em português já na imagem: não precisa de outra*. Passe o mouse para ver algumas falas lidas.

Logotipo de canal, placa e nome no canto não contam: só texto no meio da tela, com cara de legenda, em vários momentos diferentes. A *Verificar* também não aponta esses vídeos como *sem legenda*.

## Aplicar a todos
Arrume um episódio e clique em **Aplicar a todos os vídeos**. As faixas casam pelo idioma e pelas marcações, não só pela posição, então funciona quando os episódios têm faixas diferentes. Uma faixa que o modelo não tem segue o que você escolheu para o mesmo idioma; se você deixou só algumas legendas, as de idiomas que o modelo nem tem também saem. Com vários vídeos selecionados (Ctrl ou Shift), vale só para eles.

## Repetir as escolhas de uma série
Quando um episódio fica pronto, o app guarda as escolhas de faixas daquela série: quais ficaram, idiomas, nomes e a padrão. Ao abrir outros episódios dela, como a próxima temporada, ele oferece **Repetir as escolhas**. Nada muda sem você clicar, e o *Desfazer* volta ao que estava.

- Também está no botão direito da lista de vídeos.
- A sincronia não é repetida, porque é de cada episódio. Legendas e áudios trazidos à mão também não.
- Para desligar ou esquecer o que foi guardado: *Configurações → Idiomas e legendas*.

## Manter só alguns idiomas
*Manter idiomas…* tira de uma vez o que não interessa, num vídeo ou na aba toda. Para os vídeos já abrirem assim, ligue *Abrir os vídeos só com as legendas dos meus idiomas marcadas* em *Configurações → Idiomas e legendas*.

## SDH
Legenda para surdos, que descreve os sons e diz quem fala. Por padrão, só é escolhida quando não há a comum no idioma. Dá para inverter nas configurações.
