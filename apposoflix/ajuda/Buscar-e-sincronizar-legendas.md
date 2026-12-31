## Buscar no OpenSubtitles e no SubDL
Precisa da chave de pelo menos um dos dois sites (veja [[Configurações]]). Com as duas, os resultados vêm juntos na mesma janela; os do SubDL têm “SubDL” no fim da linha. Use *Buscar legendas* na barra ou o botão direito nos vídeos.

![Resultados da busca](busca.jpg)

- A `★ recomendada` é sempre no **seu idioma** primeiro e, nele, a mais parecida com o vídeo: feita para aquele arquivo, mesmo fps, mesma origem e qualidade.
- **Baixar em inglês e traduzir** serve para quando não há boa legenda no seu idioma.
- **Obra com outro nome no site?** O app descobre sozinho pelos nomes dos episódios (precisa da chave do TMDB) e mostra o nome achado no resultado. Se mesmo assim não vier nada, troque o nome ou a temporada na própria janela e clique em *Buscar assim*.
- Buscar não gasta a cota do dia; baixar gasta. Legenda já baixada não gasta de novo.
- No SubDL muita legenda vem em pacote da temporada inteira: o app baixa só o arquivo do episódio certo.

## Sincronia automática
As legendas que entram são comparadas com as falas do áudio ou com outra legenda do vídeo. O app corrige:
- atraso ou avanço fixo;
- legenda feita para outra taxa de quadros (25 × 23,976 fps);
- **legenda de outra versão do vídeo** (estendida, da TV, com cenas cortadas): cada trecho recebe um ajuste e as falas das cenas que faltam saem.

Costuma levar alguns segundos. Quando o áudio sozinho não dá certeza, *Auto* e a busca de legendas transcrevem as falas para conferir, o que leva de 1 a poucos minutos por vídeo. Em filmes (mais de 1h15), o app ouve primeiro 64 trechos de meio minuto, o que leva cerca de 1 minuto, e só transcreve o resto se eles não derem certeza ou se parecer que falta ou sobra uma cena. O *Status* mostra a etapa, a porcentagem e quanto falta; *Parar* deixa a legenda como estava.

Ela só é aplicada quando há certeza. Na dúvida, o app não mexe e avisa na coluna *Status*.

**Pelo texto**: em séries de fala rápida e emendada (desenhos chineses, por exemplo), nem a transcrição dá certeza pelo tempo das falas. Aí o app traduz a transcrição para o idioma da legenda (português ou inglês) e alinha as falas que **dizem a mesma coisa**. Acha legenda atrasada em minutos, trechos com atrasos diferentes e legenda feita para outra taxa de quadros. Precisa do Ollama com o modelo de tradução e leva uns 3 minutos por vídeo na primeira vez; depois a tradução fica guardada. Ajustes de menos de 2 s ele não faz por esse caminho: o texto não tem essa precisão.

### Quando não dá certo
| Situação | O que fazer |
|---|---|
| “sincronia incerta” | A legenda pode ser de outro episódio ou versão. Teste ou busque outra |
| Desenho ou vídeo com música o tempo todo | Peça a sincronia pelo botão *Auto*: ela pode usar a transcrição das falas |
| Uma fala fora do lugar perto de um corte | É uma limitação; confira com *Testar um trecho* |
| Só falta um ajuste pequeno | Digite os segundos na coluna *Sincronia* |

Para desligar a conferência automática: *Configurações → Idiomas e legendas*.
