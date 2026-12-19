# ApposoFlix

*Facilite sua vida e assista suas coisas na paz.*

Software para auxiliar a empacotar arquivos de vídeo locais e inserção de legendas.

Junta legendas e escolhe faixas de áudio de **uma temporada inteira de uma vez**, gerando MKV ou MP4
prontos para o Jellyfin, sem recomprimir o áudio.

![Temporada aberta no ApposoFlix: lista de episódios com o nome de cada um, pôster e informações da série ao lado e, embaixo, as faixas do episódio e o caminho no padrão do Jellyfin](docs/screenshots/janela.png)

- Arraste a pasta da temporada: cada legenda é casada com o episódio **pelo número** (S01E05, 1x05,
  “- 05 [BD]”, “Episode 5”…), mesmo quando os nomes são diferentes do vídeo.
- Cada vídeo mostra as suas faixas (áudios e legendas, de dentro do vídeo ou de arquivos): manter, idioma,
  nome, **padrão**, **forçada**, ordem e sincronia. Ajuste um episódio e use **Aplicar a todos**: as faixas
  casam pelo idioma e pelas marcações, mesmo quando os episódios têm faixas diferentes.
- pt-BR × Portugal, espanhol latino, forçada e SDH são reconhecidos pelo nome do arquivo e pelo nome
  da faixa (“Portuguese (Brazil) [Forced]”, “Brazilian”, “English [CC]”…). Sem idioma no nome, o app
  lê o texto da legenda.
- **Manter só alguns idiomas**: um release com 33 legendas vira pt-BR + inglês na temporada inteira, ou já abre assim,
  se você ligar a opção.
- **Sincronia automática**: compara as falas com o áudio (no 5.1, só o canal dos diálogos) ou com outra
  legenda do vídeo; corrige atraso e legenda feita para outra taxa de quadros (25 × 23,976 fps). Em
  desenhos e vídeos com música o tempo todo, onde o áudio não basta, compara com a transcrição das falas.
- **Legenda de outra versão do vídeo** (estendida, da TV, com cenas cortadas): acha um ajuste para cada
  trecho e tira as falas das cenas que o seu vídeo não tem. Perto dos cortes pode sobrar uma fala fora do
  lugar; confira no teste.
- **Testar vídeo + legenda**: abre no seu player 1min30 do vídeo com a legenda já ajustada, antes de
  processar. Dá para escolher o trecho, inclusive logo depois de uma cena cortada.
- **Legenda de imagem (PGS, de Blu-ray)** vira texto no próprio computador (Tesseract), para traduzir; e os
  tempos dela servem de referência para sincronizar outra legenda.
- **Pronto para o Jellyfin**: cria a pasta completa, `Série (Ano) [tmdbid-…]/Season 03/Série S03E05.mkv` ou
  `Filme (Ano) [tmdbid-…]/Filme (Ano).mkv`, junto do vídeo (“Jellyfin, junto do vídeo”) ou direto na biblioteca
  (“Jellyfin, em outra pasta…”). Os originais ficam onde estão. O nome de hoje e o novo aparecem lado a lado em
  cada vídeo e podem ser editados. Se o arquivo já existe, o app pergunta se substitui ou pula.
- **Pôster e informações** do [TMDB](https://www.themoviedb.org) (o mesmo que o Jellyfin usa): ano, gêneros,
  nota, sinopse e o nome de cada episódio, com chave grátis em Configurações. Errou a obra? “Corrigir…”.
- **Várias pastas de uma vez**: marque com Ctrl ou Shift (vários filmes ou temporadas) ou arraste todas juntas.
- **Abas**: uma série numa aba, um filme na outra; cada aba tem as suas opções e as abas processam
  ao mesmo tempo, com a % no nome da aba e no ícone da barra de tarefas.
- **Buscar legendas no OpenSubtitles.com**: procura pelo “hash” do arquivo (acha a legenda feita para
  aquele vídeo exato, já sincronizada) e por série/temporada/episódio. A recomendada é sempre no **seu
  idioma** primeiro e, nele, a mais parecida com o vídeo (fps, origem e qualidade); a sincronia é acertada depois. Também oferece **baixar em
  inglês e traduzir**. A busca fica guardada e legenda já baixada não gasta a cota de novo; Configurações
  mostra se está conectado e quantos downloads restam hoje. Precisa de uma chave da API (grátis).
- **Gerar legenda pelo áudio** (vídeo sem legenda): transcrição local com o whisper.cpp na placa de vídeo
  (Vulkan). Num episódio de 45 min: ~1 min na RX 7600, 95% das palavras da legenda oficial. O modelo
  (1,6 GB) é baixado na primeira vez. O Flatpak já traz o whisper.cpp; no Fedora, instale
  também o RPM `apposoflix-whisper`.
- **Traduzir legenda para português (Brasil)**, também no computador: usa o [Ollama](https://ollama.com)
  (`ollama pull translategemma:4b`). Junta a frase cortada em várias legendas antes de traduzir e manda
  como contexto as falas anteriores, quem está falando, a sinopse e o elenco do episódio (TMDB). Mantém os
  tempos e tira marcas como [música]. Rápida (modelo de 4B, ~2 min por episódio) ou melhor qualidade
  (`translategemma:12b`, ~12 min). É tradução automática: confira antes de usar.
  Vídeo sem legenda nenhuma: "Gerar legenda em português pelo áudio" transcreve e depois traduz.
- Ouça 20 s de um áudio ou veja as primeiras falas de uma legenda antes de decidir.
- Salve na mesma pasta, numa pasta nova junto do vídeo ou em outra pasta, com nome no padrão do Jellyfin.
- Saída em **MKV** (aceita tudo) ou **MP4** (legendas viram texto simples; legendas de imagem e fontes
  ficam de fora, e o app avisa antes).
- Por padrão só remonta o arquivo (rápido, sem perda). Opcional: comprimir o vídeo em **AV1**, pelo
  processador (SVT-AV1) ou pela placa de vídeo (VAAPI). Num Blu-ray de anime, o modo equilibrado
  deixa o vídeo com ~10–15% do tamanho.
- **Relatar problema**: se algo der errado, o app avisa e abre uma issue no GitHub já preenchida com o erro e o
  fim do registro. Nomes de vídeos e pastas, chaves e senhas são trocados antes de gravar; nada é enviado sem você.
- **Sincronia sozinha**: as legendas que entram nos vídeos são conferidas em segundo plano e acertadas só quando há
  certeza (1 a 3 segundos por vídeo). Dá para desligar.
- **As suas bibliotecas do Jellyfin** (Séries, Filmes, Animes, Doramas…): o app acha as pastas, sugere o tipo de cada uma e
  manda cada vídeo para onde a obra já está ou para a biblioteca do tipo dela.
- **Respeita o seu jogo**: antes de traduzir, transcrever ou comprimir, o app vê se a placa de vídeo (AMD) ou o
  processador já está ocupado e pergunta se continua; se você esperar, começa sozinho quando liberar.
- **Avisa quando termina**, com uma notificação do sistema.
- **Avisa antes de perder trabalho**: fechar o app, fechar uma aba ou limpar a lista com vídeos ainda não processados pede
  confirmação.
- **Configurações** com idioma principal das legendas, SDH opcional, áudio padrão, idioma dos metadados, opções das abas novas, modelos de tradução (instalar e remover por botão), espaço usado e
  **atalhos de teclado** personalizáveis. O botão **Aplicar** grava sem fechar a janela. Dá para exportar e importar tudo, sem as chaves.
- Nada é apagado: o original só vai para a **lixeira** se você marcar essa opção.

## Documentação

O passo a passo completo está na [wiki](https://github.com/mniceas/apposoflix/wiki), e as novidades de cada versão, nas
[releases](https://github.com/mniceas/apposoflix/releases).

## Telas

Vários filmes numa aba, organizados para a biblioteca de filmes do Jellyfin:

![Aba com dois filmes, o ano na primeira coluna e o pôster ao lado](docs/screenshots/filmes.png)

Botão direito nos vídeos: buscar legenda na internet, sincronizar, gerar pelo áudio e traduzir.

![Menu do botão direito com as opções de legenda](docs/screenshots/menu.png)

Legendas encontradas, agrupadas por idioma: o seu primeiro, com uma recomendada, e a opção de traduzir a inglesa.

![Resultados da busca de legendas por episódio e idioma](docs/screenshots/busca.png)

Configurações: o que está pronto para usar, idiomas, pastas, contas, modelos de tradução e atalhos.

<img src="docs/screenshots/config.png" alt="Configurações com a lista de recursos prontos, cada um com um visto verde" width="720">

*(As telas usam títulos fictícios, vídeos de teste e um pôster desenhado.)*

## Rodar sem instalar

    sudo dnf install ffmpeg python3-pyside6 python3-numpy tesseract-libs tesseract-langpack-eng   # ou ffmpeg-free
    python3 -m apposoflix [pasta]

## Testes

    python3 -m unittest discover -s tests -t .

## Pacotes

- RPM: `packaging/apposoflix.spec` (precisa de `rpm-build`). A transcrição do áudio vem à parte, em
  `packaging/apposoflix-whisper.spec` (só o `whisper-cli`, com Vulkan). Para instalar os dois:
  `sudo dnf install ./apposoflix-0.6.0-1.fc45.noarch.rpm ./apposoflix-whisper-1.9.6-1.fc45.x86_64.rpm`
- Flatpak: `packaging/io.github.mniceas.ApposoFlix.yml` (precisa de `flatpak-builder`).

## Licença

Copyright © 2026 Matheus Nicéas. O ApposoFlix é software livre, sob a [GPL-3.0](LICENSE) (somente a versão 3), sem garantia:
você pode usar, modificar e distribuir, inclusive vendendo, desde que quem receber também receba o código-fonte sob a mesma licença.

Programas de terceiros mantêm as suas licenças. O Flatpak inclui, entre outros, o [ffmpeg](https://ffmpeg.org) (GPL),
o [SVT-AV1](https://gitlab.com/AOMediaCodec/SVT-AV1) (BSD), o [whisper.cpp](https://github.com/ggml-org/whisper.cpp) (MIT), o
[Tesseract](https://github.com/tesseract-ocr/tesseract) (Apache 2.0) e o [Qt/PySide6](https://www.qt.io) (LGPL). O endereço e a
versão do código de cada programa compilado no pacote estão em `packaging/io.github.mniceas.ApposoFlix.yml`.
