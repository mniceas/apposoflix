## MKV ou MP4?
**MKV aceita tudo** e é o padrão. Use MP4 só se o seu aparelho exigir:

| | MKV | MP4 |
|---|---|---|
| Legenda SRT | sim | sim, como texto simples |
| Legenda ASS (cores e posições) | sim | perde o estilo |
| Legenda de imagem (PGS, VobSub) | sim | fica de fora; a PGS pode virar texto |
| Fontes anexadas | sim | ficam de fora |
| Áudio TrueHD e alguns DTS | sim | pode não funcionar |

O app avisa, por vídeo, antes de começar.

## Comprimir o vídeo (AV1)
Por padrão **nada é recomprimido**: o app só remonta o arquivo, rápido e sem perda. O áudio nunca é recomprimido.

Para economizar espaço, escolha um nível em *Comprimir vídeo*:

| Usar | Vantagem | Desvantagem |
|---|---|---|
| Processador | Arquivo com melhor qualidade | Lento |
| Placa de vídeo | Cerca de 10× mais rápido | Qualidade um pouco menor |

**Que tamanho vai ficar?** Ao escolher um nível, o app comprime até 40 trechos curtos do vídeo, sem gravar nada, e mostra o tamanho embaixo das opções, com a margem. Leva de alguns segundos a uns 2 minutos, em segundo plano, e o número vai ficando mais certo. Num filme 4K pelo processador, a margem fica maior, porque cabem menos trechos nesse tempo. Numa temporada, os trechos saem de até 8 episódios. Nos testes contra vídeos comprimidos inteiros, o erro foi de 3 a 16%. Mudar de nível mede de novo; voltar a um já medido é na hora.

**Quanto tempo leva?** Aparece ao lado do tamanho, e a barra de baixo mostra quanto falta desde o começo. Um filme 4K pelo processador leva horas; um jogo aberto deixa mais lento. Depois do primeiro vídeo comprimido, a conta usa o que ele levou no seu computador. Se você processar antes de o app medir, ele mede uns trechos no fim; para isso, o vídeo original precisa continuar na pasta.

O ganho muda muito conforme o vídeo, e recomprimir sempre perde um pouco de qualidade: teste num episódio antes de fazer a temporada. Se quase não economizar, o app avisa.

**HDR**: o HDR comum é mantido. O HDR10+ se perde na compressão; sem comprimir, tudo fica.

**Dolby Vision**: comprimindo pelo *Processador*, ele fica nos vídeos de perfil 8 com HDR10, o tipo mais comum em filmes de streaming. Pela *Placa de vídeo*, ele se perde e sobra o HDR comum. Em AV1 ele passa a ser do perfil 10, que nem toda TV reconhece: comprima um trecho ou um episódio e veja se o aviso *Dolby Vision* aparece antes de apagar o original. O perfil 5 não pode ser comprimido, porque as cores sairiam erradas.

**Mais rápido** usa o mesmo nível do equilibrado, pelo processador, em cerca de 2/3 do tempo. Medido em 7 vídeos 1080p, o arquivo saiu de 7 a 28% maior e com um pouco menos de qualidade. Use quando a pressa valer mais que o espaço. Na placa de vídeo, é igual ao equilibrado.

Em placas AMD, o vídeo feito pela placa pode sair com 2 linhas pretas embaixo. Confira também se a sua TV ou aparelho toca AV1.
