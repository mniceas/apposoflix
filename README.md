<p align="center"><img src="icons/png/256x256/apposoflix.png" width="160" alt="Logo do ApposoFlix: uma claquete com uma seta para baixo e .ASS | .SRT"></p>
<h1 align="center">ApposoFlix</h1>
<p align="center"><em>Facilite sua vida e assista suas coisas na paz.</em></p>
<p align="center">Português · <a href="README.en.md">English</a></p>

Para **séries, filmes, animes, doramas, desenhos** e o que mais você tiver em vídeo: junta legendas, escolhe os áudios e
organiza **tudo de uma vez**, de um filme só a uma coleção inteira. Gera MKV ou MP4 prontos para o seu programa de mídia
(Jellyfin, Plex, Emby, Kodi) ou para qualquer player, sem recomprimir o áudio. Para Linux.

![Temporada aberta no ApposoFlix: lista de episódios, pôster e informações da série ao lado e, embaixo, as faixas do episódio](docs/screenshots/janela.png)

## O que dá para fazer

- **Juntar legendas em lote**: cada uma vai para o seu filme ou episódio, mesmo com nomes diferentes.
- **Escolher áudios e legendas**: manter, ordenar, marcar padrão e forçada, e aplicar a todos os vídeos.
- **Transformar legenda de imagem** (Blu-ray) em texto.
- **Juntar dois vídeos**: a imagem de um arquivo com o áudio e as legendas de outro, já em sincronia.
- **Sincronizar sozinho**: corrige atraso, taxa de quadros e legenda de outra versão do vídeo.
- **Buscar legendas** no OpenSubtitles, com a mais parecida com o seu vídeo já recomendada.
- **Traduzir para português (ou inglês) e gerar a legenda pelo áudio**, tudo no seu computador.
- **Verificar os vídeos que você já tem**: na biblioteca, na pasta ou no vídeo que você apontar, acha legenda que falta, fora de sincronia, com defeito
  ou solta, e nomes fora do padrão. Já resolve o que dá e mostra o que falta.
- **Organizar para Jellyfin, Plex, Emby ou Kodi**: pastas e nomes no padrão, na biblioteca certa, com pôster e dados do TMDB.
- **Comprimir em AV1**, se quiser economizar espaço.
- **Avisar quando chega um vídeo novo** em Downloads e repetir as escolhas de faixas de cada série.
- **Editar as falas** das legendas: texto e tempo, com a imagem e o som do vídeo naquele ponto.
- **Editar os capítulos**: nomes, tempos e nomes em português, em um ou em todos os episódios.
- **Saber se existe dublagem** no seu idioma (animes) e onde assistir, e juntar a que você já tem em outra cópia do vídeo.
- **Desfazer**: um histórico do que foi processado, com o original de volta da lixeira.
- **Trabalhar em abas**, com vários trabalhos ao mesmo tempo, no tema que você quiser, claro ou escuro.

Os originais não são alterados: só vão para a lixeira se você pedir.

## Instalar

Os pacotes também estão em [releases](https://github.com/mniceas/apposoflix/releases/latest).

**Flatpak** (qualquer distribuição; não precisa baixar antes):

    flatpak install --user --from https://mniceas.github.io/apposoflix-flatpak/ApposoFlix.flatpakref

**RPM** (Fedora; o segundo pacote é opcional, para gerar legenda pelo áudio):

    sudo dnf install ./apposoflix-0.7.2-1.fc45.noarch.rpm ./apposoflix-whisper-1.9.6-1.fc45.x86_64.rpm

## Aprender a usar

Está tudo na **[wiki](https://github.com/mniceas/apposoflix/wiki)**:
[primeiros passos](https://github.com/mniceas/apposoflix/wiki/Primeiros-passos) ·
[legendas](https://github.com/mniceas/apposoflix/wiki/Buscar-e-sincronizar-legendas) ·
[tradução](https://github.com/mniceas/apposoflix/wiki/Traduzir-e-transcrever) ·
[biblioteca](https://github.com/mniceas/apposoflix/wiki/Organizar-a-biblioteca) ·
[configurações](https://github.com/mniceas/apposoflix/wiki/Configurações) ·
[dúvidas](https://github.com/mniceas/apposoflix/wiki/Dúvidas-e-problemas) ·
[desenvolvimento](https://github.com/mniceas/apposoflix/wiki/Desenvolvimento)

## Licença

Copyright © 2026 Matheus Nicéas. Software livre, sem garantia, sob a [GPL-3.0](LICENSE). Os programas incluídos no Flatpak
mantêm as [suas licenças](https://github.com/mniceas/apposoflix/wiki/Desenvolvimento#licenças-de-terceiros).

## Aviso legal

Use só com vídeos e legendas que você tem o direito de usar. O ApposoFlix trabalha com arquivos que já estão no seu computador: não
baixa vídeos, não traz conteúdo e não remove proteção contra cópia. As legendas da busca vêm do OpenSubtitles, com a sua conta.

Projeto independente, sem ligação com Netflix, Jellyfin, Plex, Emby, Kodi, OpenSubtitles ou TMDB; as marcas são dos seus donos.
As telas e os exemplos usam títulos inventados.

<img src="apposoflix/tmdb.svg" height="14" alt="TMDB">

Este produto usa o TMDB e as APIs do TMDB, mas não é endossado, certificado nem aprovado de outra forma pelo TMDB.
