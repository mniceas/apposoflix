Para os vídeos que **você já tem**: acha problemas na legenda, no nome e nos dados do arquivo, resolve sozinho o que dá e mostra o que falta.

O app olha **só o que você apontar**, nunca o computador inteiro. Verificar não altera nada.

## Pasta já aberta: Verificar legendas
Abriu uma pasta normalmente e quer saber como estão as legendas? Clique em **Verificar legendas**, em cima da lista. Não abre outra aba nem muda as suas opções de saída.

O *Status* de cada vídeo diz se a legenda no seu idioma existe, se é completa e se está no tempo certo. O painel em cima da lista mostra o que falta, com o botão que resolve (*Buscar legendas*, *Gerar pelo áudio*, *Traduzir*…). O que o app consegue acertar sozinho, como a sincronia, já vem acertado e com o vídeo marcado; os que estão certos ficam como estavam.

- Com vários vídeos selecionados, verifica só eles. No botão direito também tem *Verificar legendas*.
- Onde só há uma legenda, a sincronia é conferida pelo áudio: alguns segundos por vídeo. *Parar* mantém o que já foi visto.
- *Completa e no tempo* não fala da tradução. Se ela parecer automática e malfeita (“Vamos apenas…”, “eu não acho precisamos…”), o Status avisa *tradução ruim?*, com exemplos ao passar o mouse. Nem toda tradução ruim é percebida: na dúvida, use *Testar um trecho*.
- O *×* do painel fecha o resultado.

O botão *Verificar* da barra de cima, abaixo, é para a biblioteca: confere também nomes e pastas e troca os arquivos no lugar.

## 1. Escolha o que verificar
No botão *Verificar* da barra de cima:

| Opção | Para quê |
|---|---|
| **Biblioteca** (`Ctrl+Shift+B`) | As pastas cadastradas nas [[Configurações]]. É rápida; marque *Verificação completa* para conferir também a sincronia e o texto das legendas |
| **Uma pasta…** | Uma série, uma temporada ou um filme. Sempre completa |
| **Um ou mais arquivos…** | Só os vídeos escolhidos. Sempre completa |

Para um vídeo que já está na lista, clique nele com o botão direito e em *Verificar e corrigir no lugar, em outra aba…*.

## 2. Veja o resultado
A verificação tem duas partes, com o tempo que falta:
- **Faixas, legendas e nomes**: alguns segundos, mesmo para uma série grande.
- **Sincronia pelo áudio**: só para os vídeos sem outra legenda para comparar. Lê cada vídeo inteiro (segundos por vídeo num SSD). *Pular esta parte* segue sem ela.

Se for uma série só, ela já abre, com **uma aba por temporada**. Se forem várias, aparece a lista por série ou filme: marque quais quer e clique em *Corrigir os marcados*.

![Resultado por série e filme](verificar.jpg)

### O mesmo problema na biblioteca inteira
Em *Mostrar*, troque *Por série ou filme* por **Por problema**. A lista passa a ter um grupo para cada coisa que falta: sem legenda no seu idioma, áudio sem idioma marcado, nome fora do padrão… Marque um grupo (ou só alguns vídeos dele) e clique em *Corrigir os marcados*: todos abrem juntos numa aba, e o botão do painel vale para todos de uma vez. A correção mexe só no problema escolhido; por exemplo, dizer o idioma do áudio não muda nenhum vídeo de pasta.

## 3. Resolva o que falta
A aba traz todos os vídeos com problema. O painel em cima da lista diz quantos estão prontos e o que falta, com o botão que resolve cada coisa. A coluna *Status* mostra o mesmo, vídeo a vídeo.

![Painel da verificação na aba](corrigir.jpg)

| O que foi achado | O que acontece |
|---|---|
| Legenda fora de sincronia | Já vem acertada |
| Legenda solta, fora do vídeo | Já vem junto: entra no vídeo, e o arquivo dela vai para a lixeira |
| Nome ou pasta fora do padrão | Já vem com o nome e a pasta certos, pelo TMDB. Confira o pôster e a temporada |
| Legenda sem idioma marcado | O app descobre pelo nome da faixa (“BR Completa”) ou pelo texto; se não der, o painel pergunta |
| Título interno de download | Já vem trocado |
| Legenda automática com defeito (falas em laço, tempos inventados) | *Buscar legendas* ou *Gerar pelo áudio* |
| Tradução que parece automática e malfeita (só em português) | *Buscar legendas* ou, se você acha que serve, *Está boa: manter* |
| Sem legenda | *Buscar legendas* ou *Gerar pelo áudio* |
| Legenda só em outro idioma | *Traduzir* ou *Buscar legendas* |
| Sincronia que não deu para confirmar | *Comparar com a transcrição* (cerca de 1 minuto por vídeo). Se nem assim der certeza, veja um trecho em *Testar um trecho* e clique em *Já conferi: está certa* |
| Legenda de outro episódio (as falas não batem com o áudio em nenhum ponto) | Aparece depois de *Comparar com a transcrição*. *Buscar legendas* ou *Gerar pelo áudio*; se você conferiu e ela está certa, *Já conferi: está certa* |
| Áudio de comentários (dois áudios no mesmo idioma com conteúdo diferente) | Se a legenda mostra qual é o do filme, o de comentários já vem desmarcado (marque de volta se quiser). Se não dá para ter certeza, *Ouvir 20 s* e escolha *Tirar este áudio* ou *Já ouvi: pode manter* |
| Áudio sem idioma | O app descobre pelo nome da faixa (“BR”, “JP”…) ou ouvindo o áudio; se não der, o painel oferece *Descobrir pelo som* e *Dizer o idioma…* |
| Nome de grupo ou de site nas faixas | Já vem limpo |
| Arquivo que não abre | Baixe de novo; daqui não dá para consertar |

Quando um vídeo fica pronto, ele é marcado sozinho. Clique nos episódios citados no painel para selecionar todos eles na lista.

**Aplicar a todos** copia as escolhas de faixas de um vídeo para os outros. Se a temporada tem vídeos com faixas diferentes, o app pergunta se é para todos ou só para os que têm as mesmas. Nenhum fica sem a legenda que tinha no seu idioma.

## 4. Processe
Nessa aba o botão fica verde: *Reprocessar vídeos marcados*. Antes de começar, o app mostra como a pasta vai ficar e pergunta dos originais:
- **Substituir os originais**: cada um vai para a **lixeira** só depois que o novo ficar pronto. Nos MKV em que só mudam as etiquetas (idioma, nome, padrão), o próprio arquivo é alterado na hora, sem cópia na lixeira.
- **Manter os originais**: os dois ficam no disco.

- Não precisa esperar todos: os que ainda têm algo faltando ficam desmarcados.
- Se o nome do arquivo não diz a temporada, o app procura pelo nome da temporada no TMDB (“Parte 4 – …”) ou pela numeração corrida (episódio 118 = temporada 4, episódio 5). Se nem assim der, usa a 1 e avisa no *Status*: botão direito → *Mudar a temporada…* troca.
- Quando o TMDB junta ou divide as temporadas de outro jeito (2 temporadas de 12 no arquivo, 1 de 24 no TMDB), o app usa a numeração do TMDB, que é a que o programa de mídia entende, e diz isso no *Status*.
- A pasta antiga vai para a **lixeira** quando fica vazia ou só com sobras: capas, `.nfo`, legendas e as prévias da barra de tempo que o programa de mídia cria (pasta `trickplay`). Se ainda tiver outro vídeo, ela fica. As capas não vão para a pasta nova (o programa de mídia baixa de novo) e ele pode esquecer o que já foi assistido.
- As opções dessa aba não mudam as suas preferências.

Legenda completa que o arquivo marca como forçada não é problema: o app vê quantas falas ela tem.
