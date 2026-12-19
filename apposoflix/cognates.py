"""Mini dicionário inglês → português só para reconhecer que duas legendas dizem a mesma coisa
(sincronia por trechos). Não serve para traduzir: são as palavras comuns em diálogos que não se parecem."""

_PAIRS = """
father pai|mother mae|brother irmao|sister irma|son filho|daughter filha|child crianca|children criancas filhos
wife esposa mulher|husband marido|woman mulher|women mulheres|man homem|men homens|boy garoto menino rapaz
girl garota menina moca|friend amigo amiga|friends amigos|baby bebe|king rei|queen rainha|god deus|lord senhor
miss senhorita|lady dama senhora|police policia|thief ladrao|killer assassino|murder assassinato homicidio|enemy inimigo
house casa|home casa|door porta|window janela|street rua|road estrada|city cidade|town cidade|world mundo|room quarto sala
bed cama|table mesa|chair cadeira|car carro|horse cavalo|dog cachorro cao|cat gato|fish peixe|bird passaro|tree arvore
water agua|fire fogo|blood sangue|bread pao|wine vinho|drink beber bebida|eat comer|food comida|money dinheiro|gold ouro
silver prata|gun arma pistola|knife faca|sword espada|war guerra|peace paz|army exercito|soldier soldado|ship navio
boat barco|train trem|book livro|letter carta|paper papel|newspaper jornal|word palavra|words palavras|name nome
truth verdade|lie mentira|lies mentiras|love amor amo ama|hate odeio odeia|fear medo|hope esperanca espero|heart coracao
soul alma|head cabeca|hand mao|hands maos|eye olho|eyes olhos|face rosto cara|mouth boca|leg perna|foot pe|body corpo
bone osso|bones ossos|skin pele|hair cabelo|dead morto morta mortos|death morte|die morrer|died morreu|kill matar
killed matou morto|life vida|live viver|alive vivo viva|born nasceu|sick doente|doctor medico doutor|hurt machucou doi
pain dor|sleep dormir|dream sonho|night noite|day dia|days dias|morning manha|evening noite|today hoje|tomorrow amanha
yesterday ontem|week semana|month mes|year ano|years anos|hour hora|hours horas|minute minuto|time tempo vez|now agora
never nunca|always sempre|again novamente|before antes|after depois|late tarde|early cedo|first primeiro primeira
second segundo segunda|last ultimo ultima|two dois duas|three tres|four quatro|five cinco|six seis|seven sete
eight oito|nine nove|ten dez|twenty vinte|thirty trinta|hundred cem|thousand mil|old velho velha|young jovem
new novo nova|good bom boa|bad mau ruim|big grande|small pequeno pequena|great grande otimo|strong forte|weak fraco
rich rico|poor pobre|happy feliz|sad triste|angry bravo zangado|beautiful linda bonita belo|black preto negro
white branco branca|red vermelho|green verde|blue azul|dark escuro escuridao sombrio|light luz|cold frio|hot quente
north norte|south sul|east leste|west oeste|sea mar|river rio|mountain montanha|island ilha|forest floresta
school escola|church igreja|work trabalho trabalhar|job emprego trabalho|business negocio negocios|office escritorio
help ajuda ajudar|please favor|thank obrigado obrigada|thanks obrigado|sorry desculpe sinto|forgive perdoe perdoar
wait espere esperar|stop pare parar|run corra correr|walk andar|fight lutar luta|speak falar fale|talk falar conversar
tell diga contar|say dizer diz|said disse|hear ouvir|listen ouca escute|see ver vejo|look olhe|watch assistir observe
find encontrar achar|found encontrei achou|lost perdido perdeu|know saber sei sabe|think pensar acho|believe acreditar
remember lembrar lembra|forget esquecer esqueca|understand entendo entender|want quero quer|need preciso precisa
give dar|take levar pegue|bring trazer traga|buy comprar|sell vender|pay pagar|open abrir abra|close fechar feche
leave sair deixe|stay ficar fique|return voltar retornar|begin comecar|end fim|play jogar tocar|game jogo|story historia
song cancao musica|question pergunta|answer resposta|trust confiar confio|promise prometo promessa|secret segredo
prison prisao|hang enforcado forca|guilty culpado|innocent inocente|witness testemunha|evidence prova provas
judge juiz|law lei|crime crime|steal roubar|stole roubou|stolen roubado|safe cofre seguro|key chave|box caixa
alone sozinho sozinha|together juntos|everything tudo|nothing nada|everyone todos|nobody ninguem|someone alguem
like gosto gosta|come venha vem vir|way caminho jeito maneira|place lugar|away embora longe|back volta costas|done feito
told disse contei contou|make fazer|made fez feito|let deixe vamos|care cuidado importa|little pouco pequeno|kind tipo gentil
seen visto viu|boys garotos meninos rapazes|lad rapaz garoto|lads rapazes|long longo muito|mind mente importa|best melhor
thought pensei achei pensava|ask perguntar pedir pergunto|asked perguntou pediu|saw viu vi|left deixou saiu esquerda
enough bastante suficiente chega|perhaps talvez|maybe talvez|else mais outro|coming vindo chegando|thing coisa|things coisas
missing desaparecido falta sumiu|keep mantenha continue guardar|kept manteve guardou|taken levado levaram|took levou pegou
wish desejo gostaria queria|wished queria desejava|justice justica|something algo alguma|streets ruas|going indo vou vai
gone foi embora sumiu|people pessoas povo gente|call chamar ligar chame|called chamado chamou|wrong errado|given dado deu
half metade meia|fall cair queda|free livre|says diz|tonight noite|course claro curso|chance chance oportunidade
looking procurando olhando|wanted queria procurado|knows sabe|knew sabia|real verdadeiro real|behind atras|afraid medo receio
matter importa assunto|matters importa assuntos|feel sentir sinto|came veio vim|better melhor|brought trouxe|killing matar matando
shirt camisa|true verdade|however entretanto porem contudo|show mostrar mostre|put colocar coloque|gave deu|next proximo
pretty bonita|went foi fui|lives vidas vive|bodies corpos|far longe|hunt cacar caca|hunter cacador|kids criancas
least menos|doubt duvida|often frequentemente|hold segure espere|past passado|account conta relato|chief chefe
purpose proposito|hell inferno diabo|turned virou|anything nada qualquer alguma|plan plano|beat bater|dance dancar danca
dogs caes cachorros|sure certeza claro|family familia|serve servir|part parte|master mestre|moment momento|known conhecido sabido
happened aconteceu|glad feliz contente|act agir ato|paid pagou pago|fate destino|allow permitir permita|full cheio|evil mal
ran correu|ought deveria devia|side lado|tried tentou tentei|trying tentando|darling querida querido|dear querido querida
control controle|anyone alguem ninguem|fact fato|guys caras pessoal|anxious ansioso|returned voltou retornou|walls paredes
teach ensinar|rest descanse resto descansar|trouble problema encrenca|murdered assassinado assassinada|met conheci encontrou
twice duas|beg imploro|longer mais tempo|near perto|price preco|others outros|offer oferta oferecer|shut feche cale encerrada
join juntar|forever sempre|passed passou passaram|fast rapido|follow siga seguir|expect esperar espero|lived viveu morava
spoke falou falei|currently atualmente|advice conselho|rope corda|saved salvou salvo|save salvar|trap armadilha|failed falhou
destroy destruir|power poder|dangerous perigoso perigosa|dreams sonhos|gods deuses|card cartao|become tornar virar
drinking bebendo|milk leite|arms bracos armas|fellow sujeito colega|questions perguntas|parents pais|changed mudou
change mudar mudanca|share compartilhar dividir|clue pista|waiting esperando espera|expected esperava esperado|times vezes tempos
meat carne|flesh carne|meet encontrar conhecer|pursue perseguir|suffering sofrimento|somewhere algum lugar|threatened ameacou
locked trancado|shame vergonha|tells diz conta|news noticia noticias|easy facil calma|learn aprender|months meses
murderer assassino|proud orgulhoso orgulho|ready pronto pronta|floor chao andar|sun sol|neck pescoco|fingers dedos
leaving saindo partindo|read ler leia|sweet doce|wash lavar|worse pior|shadow sombra|already ja|ends fins|walking andando
mistake erro engano|saving salvar salvando|burn queimar|curse maldicao|watching olhando vendo|factory fabrica|mess bagunca
sent enviou mandou mandados|missed perdeu|ground chao terra|hid escondeu|hide esconder|capture capturar|supposed deveria suposto
danger perigo|use usar|exactly exatamente|bells sinos|fail falhar|hard dificil duro|doors portas|choose escolher
choosing escolhendo|choice escolha|choices escolhas|comfort conforto|worry preocupe|worries preocupacoes|wall parede|soon logo breve
silent calado silencio|market mercado|scars cicatrizes|freedom liberdade|grieve luto|piece pedaco|pieces pedacos|double duplo dobro
guess acho adivinha|able capaz|flowers flores|taught ensinou|write escrever|wrote escreveu|bright brilhante|explain explicar explique
cause causa|brain cerebro|breakfast cafe|grateful grato agradecido|worthy digno|mad louco|brains cerebro miolos|betray trair
ahead frente|guest convidado hospede|cost custo custa|costly cara|reason motivo razao|kindness bondade gentileza|escaped escapou fugiu
single unico unica|birds passaros|guard guarda|land terra|throat garganta|scared assustado medo|uncle tio|heal curar
fugitives fugitivos|neither nem|pass passar|fresh fresco|send enviar mande|quiet quieto silencio|brave corajoso bravo
reached alcancou chegou|kneel ajoelhe|stand ficar levante|age idade|fallen caido caiu|brings traz|cross cruz|honest honesto
nose nariz|smell cheiro|everywhere lugar|welcome bem-vindo bem|shelter abrigo|spent gastou passou|looks parece|speed velocidade
whole todo inteiro|lunch almoco|dare ousa atreve|bringing trazendo|lay deitar|weapon arma|problem problema|winter inverno
summer verao|approach aproxime|ancient antigo|sky ceu|magic magia|jump pular pule|dagger adaga|belong pertence|hidden escondido
workers trabalhadores operarios funcionarios|nightmare pesadelo|quite bastante|certainly certamente|indeed verdade fato
pray reze rezar rezamos|obituary obituario|inspector inspetor|lesson licao|building predio obra|development obra projeto
appointment compromisso|appointments compromissos|achievement conquista|workmen operarios|daughters filhas|sons filhos
yes sim|why porque|where onde|when quando|here aqui|there ali|sir senhor|gentlemen senhores|ladies senhoras
"""

EN_PT: dict[str, set[str]] = {}
for _item in _PAIRS.replace("\n", "|").split("|"):
    _parts = _item.split()
    if _parts:
        EN_PT[_parts[0]] = {w[:4] for w in _parts[1:]}
