# ApposoFlix

Software para auxiliar a empacotar arquivos de vídeo locais e inserção de legendas.

Junta legendas e escolhe faixas de áudio de **uma temporada inteira de uma vez**, gerando MKV ou MP4
prontos para o Jellyfin, sem recomprimir o áudio.

- Arraste a pasta da temporada: cada legenda é casada com o episódio **pelo número** (S01E05, 1x05,
  “- 05 [BD]”, “Episode 5”…), mesmo quando os nomes são diferentes do vídeo.
- Idioma, nome da faixa, **padrão** e **forçada** são definidos **uma vez** por tipo de legenda e valem
  para todos os episódios (pt-BR, forçada e SDH são reconhecidos pelo nome do arquivo).
- Escolha quais áudios (dublagens) manter e qual é o padrão.
- Saída em **MKV** (aceita tudo) ou **MP4** (legendas viram texto simples; legendas de imagem e fontes
  ficam de fora, e o app avisa antes).
- Por padrão só remonta o arquivo (rápido, sem perda). Opcional: comprimir o vídeo em **AV1**, pelo
  processador (SVT-AV1) ou pela placa de vídeo (VAAPI). Num Blu-ray de anime, o modo equilibrado
  deixa o vídeo com ~10–15% do tamanho.
- Nada é apagado: o original só vai para a **lixeira** se você marcar essa opção.

## Rodar sem instalar

    sudo dnf install ffmpeg python3-pyside6   # ou ffmpeg-free
    python3 -m apposoflix [pasta]

## Testes

    python3 -m unittest discover -s tests -t .

## Pacotes

- RPM: `packaging/apposoflix.spec` (precisa de `rpm-build`).
- Flatpak: `packaging/io.github.mniceas.ApposoFlix.yml` (precisa de `flatpak-builder`).
