# Novidades da versão 0.7.2

As versões anteriores, com os pacotes para baixar, estão nas [releases do GitHub](https://github.com/mniceas/apposoflix/releases). Para atualizar sem sair do app: o botão **Procurar atualização**, no canto direito da barra de cima (veja [[Instalação]]).

## Nesta versão
- **Sincronia de filmes mais rápida**: para conferir a legenda pelas falas, o app agora ouve só trechos espalhados pelo filme. Nos filmes medidos, caiu de 2 a 3 minutos para cerca de 1. Se os trechos não derem certeza, ele transcreve tudo, como antes. Veja [[Buscar e sincronizar legendas]].
- Corrigido: medir o tamanho da compressão ao mesmo tempo que a sincronia, a transcrição ou a tradução atrasava as duas. Agora a medição espera a vez.
- **As faixas aparecem inteiras**: quando sobra lugar vazio na lista de vídeos, ele vai para a seção das faixas. Se você arrastar a divisão, vale a sua posição.

## Tradução para o inglês (0.7.1)
- **Reiniciar abre as mesmas pastas**: ao trocar o idioma do aplicativo, e depois de atualizar da 0.7.1 em diante, as abas voltam com as pastas e os arquivos que estavam abertos. As escolhas feitas nas faixas não ficam.
- **Tradução também para o inglês**: quem tem o inglês como primeiro idioma de legenda agora traduz e gera legendas em inglês, a partir de qualquer idioma. Para quem usa português, tudo continua igual. Veja [[Traduzir e transcrever]].
- **Verificar com inglês em primeiro**: os botões *Gerar pelo áudio* e *Traduzir* também aparecem.
- O *Status* avisa quando o vídeo só tem legenda em outro idioma que dá para traduzir; antes, só se ela fosse em inglês.
- Corrigido: ao traduzir legendas japonesas, as descrições de som, como "(música triste)", iam junto com as falas.

## ApposoFlix em inglês (0.7.0)
- **ApposoFlix em inglês**: janelas, avisos, ajuda e atalhos. O app segue o idioma do sistema (português ou, nos outros, inglês), e dá para escolher em *Configurações → Geral → Idioma do aplicativo*.
- **Idiomas pelo sistema**: numa instalação nova, a lista de idiomas de legenda começa pelo do sistema. Para quem já usava o app, nada muda.
- **Instalação do Flatpak por endereço**: a loja do sistema mostra a logo e o número da versão. Veja [[Instalação]].

## Tamanho e tempo da compressão (0.6.16)
- **Tamanho antes de comprimir**: ao escolher uma compressão, o app mede uns trechos do seu vídeo e mostra, na *Saída desta aba*, que tamanho ele vai ter. Avisa também quando quase não compensa. Veja [[Formatos e compressão]].
- **Tempo de compressão**: o app diz quanto deve levar antes de começar, e quanto falta desde o início (antes, só depois de 10%).
- Ao clicar em Processar com uma dublagem achada e ainda não juntada, o app pergunta antes.
- Corrigido: comprimir um vídeo HDR com a placa de vídeo reduzia as cores de 10 para 8 bits. Se você comprimiu algum assim, vale refazer a partir do original.
- **Dolby Vision mantido ao comprimir pelo processador**. Pela placa de vídeo ele se perde: o app avisa e oferece a troca. O tipo que ficaria com as cores erradas (perfil 5) não pode ser comprimido.
- **Juntar a dublagem** aparecia em dois lugares. Agora fica no aviso em cima da lista e no botão direito do vídeo, e a coluna *Status* lembra que há dublagem para juntar. O painel de informações ficou só com os dados da obra.

## Editor de falas (0.6.15)
- **Editor de falas**: corrija o texto e o tempo de uma legenda dentro do app, vendo a imagem do vídeo e a onda do som naquele ponto. Localiza e substitui, divide e junta falas, muda o tempo de várias de uma vez, compara com outra legenda e aponta as que passam rápido demais. O arquivo original não muda. Veja [[Faixas e idiomas]].
- Corrigido: obra sem título em português no TMDB ficava com o nome só em japonês (ou coreano, chinês…). Agora vale o título em inglês. Quando o título original é outro, ele aparece embaixo do nome, no painel de informações, e na aba.

## Capítulos e dublagem (0.6.14)
- **Editor de capítulos**: mude nomes e tempos, adicione, tire ou crie capítulos. Um botão põe os nomes de costume em português, e dá para levar os nomes aos outros episódios. Veja [[Faixas e idiomas]].
- **Dublagem no seu idioma**: se o vídeo não tem áudio em português, o painel de informações diz se a dublagem existe (animes) e onde assistir. Se você já tiver outra cópia do mesmo episódio com a dublagem, o app acha e oferece **Juntar a dublagem**. Veja [[Faixas e idiomas]].
- **Séries baixadas por parte são reconhecidas**: nomes como "Obra Part 6 - Vento Sul (Part 3)" ou "Obra Vento Sul 25-38" agora acham a série e a temporada certas, e "1920x1080" no nome não é mais lido como ano.
- Corrigido: o painel do Verificar dava erro ao achar legenda de outro episódio ou áudio de comentários.

## Histórico e capítulos (0.6.13)
- **Histórico com desfazer**: *Abrir → Histórico e desfazer* (`Ctrl+H`) mostra o que já foi processado e devolve tudo ao que era: o original volta da lixeira, e o arquivo novo vai para ela. Vale para um vídeo ou para todos de uma vez. Veja [[Primeiros passos]].
- **Capítulos nas faixas**: quando o vídeo tem capítulos, eles aparecem na última linha da lista, com os tempos e os nomes. Desmarque para tirar. Veja [[Faixas e idiomas]].

## Vídeo novo e escolhas por série (0.6.12)
- **Aviso de vídeo novo em Downloads**: com o app aberto, ele avisa quando um vídeo termina de baixar, com um botão para abrir. Também avisa dos que chegaram enquanto estava fechado. Vem desligado: ligue em *Configurações → Pastas*. Veja [[Primeiros passos]].
- **Escolhas de faixas por série**: o app lembra quais áudios e legendas você deixou em cada série. Ao abrir a próxima temporada, oferece **Repetir as escolhas**, com *Desfazer*. Veja [[Faixas e idiomas]].
- Episódio solto em Downloads é reconhecido pelo nome do arquivo; antes, a série podia sair como "Downloads".

## Lista do que falta (0.6.11)
- **Lista do que falta, por problema**: em *Verificar → Biblioteca*, escolha *Mostrar: Por problema*. Todos os vídeos sem legenda no seu idioma, ou com áudio sem idioma, abrem juntos numa aba só, com o botão que resolve todos de uma vez. Veja [[Verificar os vídeos]].
- **Código da obra junto do vídeo**: um arquivo `.nfo` pequeno diz ao programa de mídia qual é a série ou o filme, e ele baixa pôster e sinopse mesmo que o nome da pasta não ajude. Dá para desligar. Veja [[Organizar a biblioteca]].

## Legenda de imagem vira texto (0.6.10)
- **Legenda de imagem vira texto**: as legendas de Blu-ray (PGS) viram SRT em segundos, com os mesmos tempos. Dá para editar, traduzir e usar em MP4. Botão direito na legenda, ou em vários vídeos de uma vez. Veja [[Traduzir e transcrever]].
- **Lê português, inglês, espanhol, francês, alemão e italiano**. Se faltar um idioma, o app oferece baixar (14 MB), e dá para remover.
- **AV1 mais rápido**: uma opção nova em *Comprimir vídeo*, com 1/3 menos tempo e arquivo um pouco maior. Veja [[Formatos e compressão]].

## Etiquetas na hora (0.6.9)
- **Etiquetas na hora, sem copiar o vídeo**: quando só mudam idioma, nome, padrão ou forçada de um MKV que você ia substituir, o app altera o próprio arquivo, em menos de um segundo. Vídeo, áudio e legendas não são tocados, e o app confere o resultado; se algo não bate, desfaz. Veja [[Faixas e idiomas]].
- **Nomes de faixa limpos**: "[Grupo]_CR_AAC" e "DTS 1509 Kbps" viram o nome do idioma. Nomes úteis, como "Comentários do diretor", ficam. A verificação da biblioteca também aponta esses vídeos.
- **Pastas abrem até 5 vezes mais rápido**: os vídeos são lidos em paralelo. Listas com centenas de vídeos não prendem mais a janela.
- Depois de atualizar, o botão diz **Reiniciar o aplicativo**, e o painel vai direto às novidades.

## Aviso ao abrir (0.6.8)
- **O aviso de versão nova aparece logo ao abrir**: antes levava 6 segundos.
- O recado "Você já tem a versão mais nova" não muda mais de lugar a cada clique.
- **Se não der para instalar por dentro**, o app copia um comando pronto para o terminal. O Discover saiu desse caminho, porque não atualiza um app instalado por pacote.

## Atualizar sem sair do app (0.6.7)
- **O Flatpak se atualiza sozinho**: clique em *Atualizar agora* e, no fim, em **Reiniciar o aplicativo**. Não passa mais pelo Discover.
- **Um painel no lugar da janela**: as novidades descem do próprio botão, que fica pintado de verde. Clicar fora fecha, e o andamento aparece no botão enquanto você usa o app.
- **Pular esta versão** tira o verde do botão até sair a próxima.
- **O Discover também avisa** das versões novas do ApposoFlix.
