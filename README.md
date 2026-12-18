# ApposoFlix

Software para auxiliar a empacotar arquivos de vídeo locais e inserção de legendas.

Junta legendas e escolhe faixas de áudio de **uma temporada inteira de uma vez**, gerando MKV ou MP4
prontos para o Jellyfin, sem recomprimir o áudio.

![Temporada aberta no ApposoFlix: lista de episódios com bandeiras dos idiomas e, embaixo, as faixas do episódio selecionado](docs/screenshots/janela.png)

- Arraste a pasta da temporada: cada legenda é casada com o episódio **pelo número** (S01E05, 1x05,
  “- 05 [BD]”, “Episode 5”…), mesmo quando os nomes são diferentes do vídeo.
- Cada vídeo mostra as suas faixas (áudios e legendas, de dentro do vídeo ou de arquivos): manter, idioma,
  nome, **padrão**, **forçada**, ordem e sincronia. Ajuste um episódio e use **Aplicar a todos**: as faixas
  casam pelo idioma e pelas marcações, mesmo quando os episódios têm faixas diferentes.
- pt-BR × Portugal, espanhol latino, forçada e SDH são reconhecidos pelo nome do arquivo e pelo nome
  da faixa (“Portuguese (Brazil) [Forced]”, “Brazilian”, “English [CC]”…). Sem idioma no nome, o app
  lê o texto da legenda.
- **Manter só alguns idiomas**: um release com 33 legendas vira pt-BR + inglês na temporada inteira.
- **Sincronia automática**: compara as falas com o áudio (no 5.1, só o canal dos diálogos) ou com outra
  legenda do vídeo; corrige atraso e legenda feita para outra taxa de quadros (25 × 23,976 fps).
- **Abas**: uma série numa aba, um filme na outra; cada aba tem as suas opções e as abas processam
  ao mesmo tempo, com a % no nome da aba e no ícone da barra de tarefas.
- **Buscar legendas no OpenSubtitles.com**: procura pelo “hash” do arquivo (acha a legenda feita para
  aquele vídeo exato, já sincronizada) e por série/temporada/episódio; a melhor opção já vem escolhida
  e as que não foram feitas para o arquivo passam pela sincronia automática. Precisa de uma chave da
  API (grátis, em Configurações); login opcional aumenta a cota diária.
- **Gerar legenda pelo áudio** (vídeo sem legenda): transcrição local com o whisper.cpp na placa de vídeo
  (Vulkan). Num episódio de 45 min: ~1 min na RX 7600, 95% das palavras da legenda oficial. O modelo
  (1,6 GB) é baixado na primeira vez. O Flatpak já traz o whisper.cpp; fora dele, instale o `whisper-cli`.
- **Traduzir legenda para português (Brasil)**, também no computador: usa o [Ollama](https://ollama.com)
  (`ollama pull translategemma:4b`). A tradução vai em blocos com as falas anteriores e o nome da
  série como contexto, mantém os tempos e tira marcas como [música]. Num episódio de 45 min, ~3 min.
  Vídeo sem legenda nenhuma: "Gerar legenda em português pelo áudio" transcreve e depois traduz.
- Ouça 20 s de um áudio ou veja as primeiras falas de uma legenda antes de decidir.
- Salve na mesma pasta, numa pasta nova junto do vídeo ou em outra pasta, com nome no padrão do Jellyfin.
- Saída em **MKV** (aceita tudo) ou **MP4** (legendas viram texto simples; legendas de imagem e fontes
  ficam de fora, e o app avisa antes).
- Por padrão só remonta o arquivo (rápido, sem perda). Opcional: comprimir o vídeo em **AV1**, pelo
  processador (SVT-AV1) ou pela placa de vídeo (VAAPI). Num Blu-ray de anime, o modo equilibrado
  deixa o vídeo com ~10–15% do tamanho.
- Nada é apagado: o original só vai para a **lixeira** se você marcar essa opção.

## Telas

Botão direito nos vídeos: buscar legenda na internet, sincronizar, gerar pelo áudio e traduzir.

![Menu do botão direito com as opções de legenda](docs/screenshots/menu.png)

Configurações: chave do OpenSubtitles e modelo de tradução do Ollama.

<img src="docs/screenshots/config.png" alt="Janela de configurações" width="560">

## Rodar sem instalar

    sudo dnf install ffmpeg python3-pyside6 python3-numpy   # ou ffmpeg-free
    python3 -m apposoflix [pasta]

## Testes

    python3 -m unittest discover -s tests -t .

## Pacotes

- RPM: `packaging/apposoflix.spec` (precisa de `rpm-build`).
- Flatpak: `packaging/io.github.mniceas.ApposoFlix.yml` (precisa de `flatpak-builder`).
