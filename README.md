# ApposoFlix

*Facilite sua vida e assista suas coisas na paz.*

Junta legendas e escolhe os áudios de **uma temporada inteira de uma vez**, gerando MKV ou MP4 prontos para o
Jellyfin, sem recomprimir o áudio. Para Linux.

![Temporada aberta no ApposoFlix: lista de episódios, pôster e informações da série ao lado e, embaixo, as faixas do episódio](docs/screenshots/janela.png)

## O que dá para fazer

- **Juntar legendas em lote**: cada uma é casada com o episódio pelo número, mesmo com nomes diferentes.
- **Escolher áudios e legendas**: manter, ordenar, marcar padrão e forçada, e aplicar a todos os episódios.
- **Sincronizar sozinho**: corrige atraso, taxa de quadros e legenda de outra versão do vídeo.
- **Buscar legendas** no OpenSubtitles, com a mais parecida com o seu vídeo já recomendada.
- **Traduzir para português ou gerar a legenda pelo áudio**, tudo no seu computador.
- **Organizar para o Jellyfin**: pastas e nomes no padrão, na biblioteca certa, com pôster e dados do TMDB.
- **Comprimir em AV1**, se quiser economizar espaço.
- **Trabalhar em abas**, com várias séries e filmes ao mesmo tempo.

Os originais não são alterados: só vão para a lixeira se você pedir.

## Instalar

Baixe em [releases](https://github.com/mniceas/apposoflix/releases/latest).

**Flatpak** (qualquer distribuição):

    flatpak install --user ApposoFlix-0.6.0.flatpak

**RPM** (Fedora; o segundo pacote é opcional, para gerar legenda pelo áudio):

    sudo dnf install ./apposoflix-0.6.0-1.fc45.noarch.rpm ./apposoflix-whisper-1.9.6-1.fc45.x86_64.rpm

## Aprender a usar

Está tudo na **[wiki](https://github.com/mniceas/apposoflix/wiki)**:
[primeiros passos](https://github.com/mniceas/apposoflix/wiki/Primeiros-passos) ·
[legendas](https://github.com/mniceas/apposoflix/wiki/Buscar-e-sincronizar-legendas) ·
[tradução](https://github.com/mniceas/apposoflix/wiki/Traduzir-e-transcrever) ·
[Jellyfin](https://github.com/mniceas/apposoflix/wiki/Organizar-para-o-Jellyfin) ·
[configurações](https://github.com/mniceas/apposoflix/wiki/Configurações) ·
[dúvidas](https://github.com/mniceas/apposoflix/wiki/Dúvidas-e-problemas) ·
[desenvolvimento](https://github.com/mniceas/apposoflix/wiki/Desenvolvimento)

## Licença

Copyright © 2026 Matheus Nicéas. Software livre, sem garantia, sob a [GPL-3.0](LICENSE). Os programas incluídos no Flatpak
mantêm as [suas licenças](https://github.com/mniceas/apposoflix/wiki/Desenvolvimento#licenças-de-terceiros).

Este produto usa a API do TMDB, mas não é endossado nem certificado pelo TMDB. As telas usam títulos fictícios.
