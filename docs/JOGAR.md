# Jogar — o mundo 3D

## Arrancar

- Windows: duplo clique em **`jogar.bat`** (usa o `.venv` se existir).
  Sem aparelhos: **`jogar-simulado.bat`**. Para experimentar tudo (todas as zonas,
  velódromos, crits e pistas abertos, seja qual for o nível): **`jogar-tudo-aberto.bat`**.
- Linha de comandos: `py -m ergquest.play [--sim] [--tudo-aberto] [--port 8788] [--casa PASTA] [--sem-browser]`.

Abre `http://127.0.0.1:8788/` no browser. Tudo corre no computador: o servidor
só aceita ligações locais. Para jogar com outros atletas, ver
[Online](#online-quem-está-perto-conversas-e-desafios-).

## A primeira vez

Na primeira vez que abres o jogo aparecem as **boas-vindas** (quem já tem voltas ou
XP não as vê), em quatro passos:

1. **O desporto**: 🚴 ciclismo, 🏃 corrida ou 🚣 remo.
2. **O perfil**: o peso e o limiar desse desporto (FTP, ritmo de limiar ou FTP no
   remo). Se não sabes, marca **não sei**: o jogo põe um valor de partida (2,5 W/kg
   na bicicleta, 2 W/kg no remo, 6:00/km a correr) e afina-o depois com as tuas
   voltas (📈 Limiares).
3. **Os aparelhos**: o que cada desporto precisa e o que já está ligado (atualiza
   sozinho enquanto os ligas na página Aparelhos). Ou **joga sem aparelhos**, no
   modo teclado.
4. **A primeira volta**: a **volta guiada**, da Praça do Comércio ao Rossio (no remo,
   do cais do Terreiro do Paço à doca do Cais do Sodré), e a primeira entrega.

Na volta guiada, um cartão no meio do ecrã explica uma coisa de cada vez e realça a
parte do ecrã de que fala: os teus números, o esforço (as teclas ou o aparelho), o
GPS e o mapa, os cruzamentos, o telemóvel, a recolha e a entrega. Os primeiros
passos avançam sozinhos ao fim de uns metros (ou com **Seguinte**); os outros
quando fazes o que pedem. Até chegares ao destino o telemóvel fica calado; depois
só traz entregas (os recados e serviços vêm nas voltas seguintes). As teclas que o
cartão mostra são as tuas (⚙ Opções → Teclas). **Saltar as dicas** acaba o guia e
a volta continua.

Se saltares a volta guiada, o ecrã inicial lembra-a (**Fazer agora** ou **Já
sei**). O botão **🧭 Guia** volta a abrir as boas-vindas quando quiseres.

## Ecrã inicial

- **Modalidade**: 🚴 Ciclismo, 🏃 Corrida ou 🚣 Remo. Cada uma tem o seu nível,
  as suas zonas abertas e os seus pedidos.
- **Nível e XP** de ciclismo e a próxima zona que abre.
- **💪 Robustez** (do ginásio) e o que ela dá agora: o multiplicador do XP, os
  pedidos a mais e a carga máxima. O botão **🏋 Ginásio** abre o registo (ver
  abaixo).
- **🗓 Hoje** (o Treinador): a sessão que o plano marca para hoje, com a duração
  e o TSS, e porque mudou (se mudou). **Escolher** põe a modalidade e o treino
  no ecrã inicial — só falta escolher a partida e começar. Nos dias de «jogo
  livre» não há treino: é jogar (entregas, recados, volta livre) em Z2. Sem plano
  feito, **Configurar** abre o Treinador (ver abaixo).
- **📈 Limiares**: quando os esforços recentes (ou um teste) dizem que o FTP, o
  ritmo de limiar ou a FC de limiar mudaram, aparece um aviso — «O teu FTP de
  bicicleta parece ter subido para 285 W: atualizar?» — com **Atualizar** e
  **Ignorar** (ver «Limiares e testes» abaixo).
- **Aparelhos**: o que está ligado (potência, FC, rolo). O botão "Aparelhos" abre
  o banco de testes, onde se procuram e ligam o rolo, a banda e os pedais (Bluetooth
  ou ANT+). A potência vem dos pedais quando os há; senão, do rolo.
- **Partida**: sítios de Lisboa para o mundo aberto, ou um **recinto** (velódromo,
  crit coberto, crit de rua, pista de atletismo — ver abaixo). Os que ficam em zonas
  ainda fechadas aparecem bloqueados, com o nível em que abrem.
- **Modo**: *aparelhos* (a potência real move o ciclista e o rolo recebe o declive)
  ou *teclado* (potência virtual, para experimentar).
- **Dificuldade**: a parte do declive real que o rolo sente (como no Zwift).
- **🧭 Guia**: as boas-vindas e a volta guiada (ver «A primeira vez»).
- **🗺 Rotas**: as tuas rotas, de um .gpx ou desenhadas no mapa, postas em cima
  do mapa do teu nível (ver «As tuas rotas: .gpx ou desenhadas»). As guardadas
  aparecem também em **Partida**. Com uma rota na partida e um **Treino**
  escolhido, o jogo diz quanto tempo demora uma volta ao ritmo do treino e
  quantas voltas o treino dá.
- **🏅 Conquistas**: as missões do dia e da semana, as medalhas e as zonas (ver
  «Conquistas, missões e zonas»).
- **📅 Hoje é…**: nas datas especiais, o XP a dobrar ou a triplicar e as gorjetas a
  dobrar (ver «Datas especiais»). Por baixo vem a tua **⭐ avaliação de estafeta**.
- **🧪 Testes**: a lista dos testes com os aparelhos reais e o diagnóstico (ver
  «Testes com os aparelhos»).

## Opções (⚙)

No ecrã inicial (**⚙ Opções**) ou durante a volta (botão ⚙ ou tecla **O**). As
mudanças só ficam com **Guardar**; **Repor este separador** volta aos valores por
omissão. Ficam em `~/ErgQuest/opcoes.json` (só o que mudaste).

| Separador | O quê |
| :--- | :--- |
| **Perfil** | peso, FTP de bicicleta, ritmo de limiar a correr (`4:45`), FTP no remo, FC de limiar — o mesmo perfil dos treinos (`atleta.json`); conta a partir da volta seguinte |
| **Jogo** | dificuldade proposta ao começar, vento e corrente, câmara (perto / normal / longe), duração dos avisos, largura do mapa, a que distância aparecem os cartões do cruzamento, quantos NPCs andam à tua volta (0–40), trânsito (normal / pouco / sem carros), passo da potência no modo teclado |
| **Gráficos** | estilo (Realista / Ilustrado / Retro), qualidade (automática / baixa / média / alta), hora do dia, tempo, contador de imagens por segundo — ver abaixo |
| **Som** | volume geral (0 desliga tudo) e de cada parte: ambiente, atleta, trânsito e avisos — ver «Som» |
| **Aparelhos** | de quanto em quanto tempo e a partir de que mudança o rolo recebe o declive; velocidade inicial da passadeira manual; inclinação máxima da tua passadeira (o jogo nunca sugere mais); **Diagnóstico** (gravar tudo o que os aparelhos mandam em cada volta com aparelhos — ver «Testes com os aparelhos») |
| **Teclas** | todas as teclas do jogo: carrega no botão e depois na tecla nova (Esc cancela); uma tecla não pode servir duas ações |
| **Comando** | o que faz cada botão dos comandos da Zwift (Click, Play, Ride): virar, meia-volta, GPS, pausa, mais/menos, escolher e aceitar pedidos, ou nada |
| **Ligações** | enviar as atividades para o intervals.icu, Strava, TrainingPeaks e Garmin Connect — **desligados** e ainda bloqueados: o envio chega numa próxima versão |

### Gráficos

Três estilos, à escolha em **⚙ Opções → Gráficos** (muda logo, mesmo a meio da volta):

- **Realista** (por omissão): céu com o sol e o seu brilho, luz e sombras que seguem
  o ciclista, neblina ao longe, reflexos do céu na água do Tejo e nos vidros das
  janelas. A imagem é tratada como a de uma câmara: a luz junta-se menos nos cantos
  e debaixo dos carros, o que brilha muito espalha um pouco de luz e as cores são
  menos vivas do que num desenho. A cidade tem as cores de Lisboa:
  - fachadas em ocre, rosa, azul e creme já batidos pelo sol, com janelas recuadas
    na parede, cantarias, varandas de ferro, e portas e montras no rés-do-chão, que
    acompanha a inclinação da rua;
  - prédios de azulejo, e telhados, asfalto, reboco e relva a partir de fotografias
    de materiais verdadeiros;
  - passeios em calçada portuguesa com lancil, e passadeiras junto aos cruzamentos;
  - guias e eixo tracejado nas avenidas;
  - candeeiros, carros estacionados com vidros, jantes e faróis, e árvores com
    ramos e folhas (fotografadas) que mexem com o vento;
  - atletas com proporções de gente, roupa com costuras e dobras, capacete e óculos,
    numa bicicleta de estrada com transmissão, travões de disco e bidões.
- **Ilustrado**: cores lisas e mais leve, o estilo das primeiras versões.
- **Retro (pixel)**: píxeis grandes (a cena desenha-se com 200 linhas e é ampliada
  sem suavizar), poucas cores com pontilhado, como os jogos antigos. Tem o céu, as
  nuvens e a hora do dia, e é o mais leve dos três.

Nos três estilos, **Lisboa é a verdadeira**:
- os edifícios têm a planta e a altura reais (Overture Maps). Onde a altura não é
  conhecida, o jogo estima-a pelo tipo de prédio e pela densidade do bairro;
- no centro histórico os prédios são pombalinos e de azulejo, com lojas e portas na rua e
  telhado de telha; as torres e os armazéns são modernos;
- o chão segue o uso do solo: relva nos jardins, mata em Monsanto, campos de jogos,
  areia, linhas de comboio e calçada nas praças;
- as árvores estão onde estão as verdadeiras, e as matas e os jardins têm as suas;
- há marcos da cidade: a **Ponte 25 de Abril** (torres, cabos e tabuleiro a 70 m do
  rio), o **Cristo Rei**, a **Torre de Belém**, o **Padrão dos Descobrimentos**, o
  **Arco da Rua Augusta** (passa-se por baixo) e o **Elevador de Santa Justa**;
- o Tejo tem duas ondulações cruzadas e o sol brilha nelas. Onde há rio vem do
  desenho da água no mapa: as ruas à beira-rio nunca ficam alagadas;
- **não se atravessam paredes**: as paredes que entravam na rua são chegadas para
  o passeio, os edifícios por onde a rua passa abrem um **arco**, a câmara não
  entra nos edifícios (aproxima-se de ti) e nas esquinas o atleta segue a curva da
  rua.

Na Ponte 25 de Abril, o tabuleiro sobe agora até 72 m a meio do vão. Antes descia até
ao rio, porque o perfil vinha do modelo de terreno. As subidas da ponte são agora
suaves, até 3 %.

**Hora do dia** (no Realista e no Retro): manhã, meio-dia, tarde, pôr do sol, noite, ou **a do
relógio**, que segue o sol de Lisboa à hora a que estás a pedalar. O nascer e o pôr
do sol mudam com a época do ano. À noite acendem-se as janelas, as montras e os
candeeiros, aparecem as estrelas e a bicicleta leva farol.

**Tempo**: céu limpo, algumas nuvens (por omissão), nublado, chuva, nevoeiro, ou o
**tempo real em Lisboa**:
- o céu é o de Lisboa agora: as nuvens, a chuva quando chove e o nevoeiro quando há;
- o sol segue o relógio, com o nascer e o pôr do sol verdadeiros, seja qual for a
  hora do dia escolhida;
- de 10 em 10 minutos o jogo volta a ver o tempo. Se começar ou parar de chover, a
  mudança faz-se aos poucos e aparece um aviso (🌧 «Começou a chover em Lisboa»);
- precisa de Internet. O jogo pergunta ao **Open-Meteo** (gratuito, sem conta) e só
  envia as coordenadas da Baixa. Sem ligação, fica «algumas nuvens» e tenta outra vez
  passados 2 minutos.
- As nuvens andam com o vento e tomam a cor da luz (rosadas ao pôr do sol).
- Com o céu encoberto o sol enfraquece, as sombras quase desaparecem e o céu fica
  cinzento.
- Com chuva caem gotas à tua volta e o chão molha-se: o asfalto e a calçada ficam
  mais escuros e refletem o céu. Quando para de chover, o chão seca devagar.
- Com nevoeiro só se veem algumas centenas de metros.
- O tempo só muda o que vês: o declive no rolo, as velocidades, os prazos e as
  contas do jogo não mudam.

**Qualidade**:

| Nível | O que muda |
| :--- | :--- |
| muito baixa | para computadores antigos: resolução baixa (60 %), sem sombras, edifícios até 400 m, sem árvores espalhadas nos jardins nem carros estacionados, a cidade ao longe até 1,5 km |
| baixa | sem sombras, resolução um pouco reduzida, edifícios até 700 m, a cidade ao longe até 2,2 km |
| média | sombras à tua volta (cerca de 80 m) e tratamento de imagem (cantos mais escuros, brilho, arestas suaves), edifícios até 1 km, a cidade ao longe até 3 km |
| alta | sombras mais nítidas e até mais longe (cerca de 125 m), tratamento de imagem mais fino, resolução total, edifícios até 1,4 km, mais candeeiros, carros e árvores ao longe, a cidade ao longe até 4 km |

Em todos os níveis o detalhe baixa com a distância:
- **perto**, os edifícios têm fachadas, lojas, varandas e telhados de telha, e fazem
  sombra;
- **mais longe** (a partir de 160 m na muito baixa até 620 m na alta), cada bloco de
  300 m passa a uma só peça de paredes lisas e telhados, sem sombras;
- **depois dos edifícios**, a cidade continua como caixas de 50 m com a altura e a
  densidade do que lá está construído. As colinas de Lisboa veem-se cheias de prédios
  até ao horizonte, quase sem custo;
- ao longe, as árvores ficam com copas simples, e os carros com menos pormenores.

O Retro com a qualidade muito baixa é a combinação mais leve de todas.

A **automática** (por omissão) começa na média e baixa sozinha, até à muito baixa,
se o jogo ficar lento (menos de 26 imagens por segundo durante uns segundos). Quando
isso acontece aparece um aviso. Para veres o valor, liga **Mostrar as imagens por
segundo**. Se escolheres outro nível nas opções, o mundo à tua volta refaz-se logo.

Num **portátil com duas placas gráficas** (por exemplo Intel Iris Xe + NVIDIA
MX330), o browser usa muitas vezes a Intel. Para usar a NVIDIA: **Definições do
Windows → Sistema → Ecrã → Gráficos**, escolhe o teu browser (Chrome ou Edge) →
**Opções → Alto desempenho**, e volta a abrir o jogo.

## Durante a volta

| Tecla | O quê |
| :--- | :--- |
| ← ↑ → | volta livre: escolher o caminho no próximo cruzamento (quando quiseres) |
| ↓ | volta livre: meia-volta já |
| G | GPS: desligar (passa a volta livre) / voltar a seguir a missão |
| + / − | bicicleta com rolo: mudança mais dura / mais leve · modo teclado: potência · passadeira manual: velocidade · Domyos: nível |
| 1 … 9 | ver o resumo do pedido (ou do serviço) com esse número; o mesmo número outra vez, ou Enter, aceita · Esc fecha |
| 0 | ver o resumo da surpresa que está à vista na rua ou na água; outra vez, ou Enter, aceita |
| T | brick: gravar esta parte e passar à corrida (ou à bicicleta) aqui mesmo |
| P | pausa / continuar |

- **HUD**: watts, velocidade, declive, FC, cadência, declive no rolo, distância,
  tempo, subida acumulada.
- **Mapa** (rodado para a frente) e **altitude dos próximos 2 km**.
- **Navegação sem comando**: tudo se faz com as setas do teclado (ou com um
  comando, se houver). Há dois modos:
  - **Volta livre** (sem destino): escolhes tu. Carregas na seta a qualquer
    momento — não é preciso esperar pelos cartões do cruzamento — e a escolha fica
    marcada no painel do topo ("próximo cruzamento: ← esquerda") até lá chegares.
    Sem escolha, segue em frente.
  - **GPS** (um destino no painel, ou uma missão aceite): segues a rota azul, sem
    desvios — as setas não mudam o caminho e o jogo lembra que o GPS está ligado.
    Para escolheres tu, **G** (ou "Desligar GPS") passa a volta livre; a missão
    continua no mapa e **G** volta a ligar o GPS para ela.
- **GPS**: escolher um destino; o caminho mais rápido aparece a azul no chão e no
  mapa. Se te afastares da rota (por exemplo um sentido único sem saída), recalcula.
- O rolo recebe o declive no máximo a cada 2 s e só quando muda ≥ 0,3 %.
- **Terminar e gravar**: escreve o `.fit` em `~/ErgQuest/atividades/` (com posição
  GPS, altitude, declive e dados dos pedais) e soma o XP ao jogador
  (`~/ErgQuest/jogador.json`). Ao lado do `.fit` fica um resumo `.json` com o que
  o `.fit` não guarda (tipo de sessão, entregas, voltas no recinto, XP).

## Comandos Zwift (Click, Play, Ride)

Liga o comando em **Ligar aparelhos** (como o rolo): aparece como **comando
(botões)**. Durante a volta, a barra de baixo mostra 🎮 com o nome e a bateria. Os
botões fazem o mesmo que as teclas (tabela em `docs/JOGO.md`) e mudam-se em
**⚙ Opções → Comando**. Com pedidos no telemóvel, **Y** passa ao pedido seguinte
(fica com a moldura azul) e **A** aceita-o.

**Mudanças virtuais**: com o rolo e sem ERG, **+**/**−** (teclado, Click, botões
de mudança ou alavancas) mudam a mudança (1–24; a 12 é a estrada). O rolo fica mais
duro ou mais leve na hora; a barra mostra a mudança e quanto soma ao declive.

## Atividades (📋)

No ecrã inicial (**📋 Atividades**) ou no fim da volta (**Ver nas atividades**):
o histórico de tudo o que está em `~/ErgQuest/atividades/` — voltas livres,
entregas, recintos e treinos (os do mundo e os da página `/treinos`), do mais
recente para o mais antigo, com filtro por modalidade e os totais dos últimos 7 e
30 dias (atividades, horas, km, TSS, XP).

Cada atividade mostra: tempo, distância, subida, velocidade (ou ritmo a correr e
por 500 m no remo), potência média e normalizada, FC média e máxima, TSS e XP; o
gráfico de potência, FC e altitude; o percurso; as entregas com as estrelas; as
voltas no recinto (★ a melhor); o resumo do treino; e as melhores potências de
5 s, 1, 5 e 20 min.

- **Descarregar o .fit** — para enviares à mão para o Strava, Garmin Connect,
  intervals.icu ou TrainingPeaks enquanto o envio automático não chega.
- **Abrir a pasta** — abre `~/ErgQuest/atividades/` no Explorador.
- **Apagar** — apaga o `.fit` e o resumo (pede confirmação; não há volta atrás).

Também aparecem `.fit` copiados de outros sítios (relógio, Zwift…): o ErgQuest lê
o ficheiro e mostra o que lá estiver.

**📈 Forma**: o gráfico dos últimos 90 dias com a **fitness** (CTL, média de 42
dias do TSS), a **fadiga** (ATL, média de 7 dias) e a **forma** (TSB = fitness −
fadiga do dia anterior), em barras por baixo, mais o TSS de cada dia. Diz como
estás hoje: abaixo de −30 é sobrecarga (descansa), entre −30 e −10 estás a
construir, até +5 neutro, acima de +5 fresco (bom dia para dar tudo) e acima de
+25 a perder forma. Conta o TSS de cada atividade: o do treino, ou o estimado pela
potência no ciclismo. As partes de um brick aparecem com a etiqueta **Brick 1** e
**Brick 2**; os serviços, com a tabela de estrelas.

## Treinador (🗓)

No ecrã inicial (**🗓 Hoje → Plano**) ou nas Atividades (**🗓 Treinador**). Diz-se
uma vez quanto tempo há em cada dia da semana, a modalidade principal (e as
outras que também se fazem), quantas sessões de ginásio se querem e, se houver,
a prova com a data. O treinador faz a semana e ajusta-a todos os dias ao que foi
feito de verdade — no jogo ou em treino. Tudo no computador, sem internet.

- **Fases**: com prova, contam-se para trás a partir dela — semana da prova,
  afinação, 2 semanas de pico, construção e, longe da prova, base — com uma
  **semana leve a cada quatro**. Sem prova: 8 semanas de base e depois construção,
  sempre com o 3 + 1.
- **Meta da semana** (TSS): a que faz subir a fitness (CTL) uns 3–4 pontos por
  semana (2 no pico; menos nas semanas leves e na afinação), limitada ao tempo que
  há. Com menos de 6 semanas de histórico, o CTL ainda não diz a forma: conta a
  **forma de partida** que se escreve no plano (30 por omissão).
- **Os dias**: a **longa** no dia com mais tempo; as **sessões-chave** (sweet spot
  na base; limiar e VO2 na construção e no pico; uma abertura curta na semana da
  prova) longe uma da outra e da longa; **recuperação** a seguir ao que é duro;
  o resto em **resistência** — ou **jogo livre em Z2** (com a opção ligada), que é
  fazer entregas e recados no mundo com o alvo de watts (ou de ritmo) no plano. As
  outras modalidades entram nos dias fáceis; o que passa de uma hora fica na
  principal. O **ginásio** vai para dias fáceis que não são véspera de um dia
  duro (2 por semana é o que a Robustez pede).
- **O ajuste diário** (↻ no dia, com o porquê): se o fim de semana (ou os dois
  últimos dias) teve muito mais carga do que o plano — por exemplo, um sábado e um
  domingo inteiros a fazer entregas —, a sessão-chave de hoje passa a resistência
  (ou a recuperação, se a forma estiver em sobrecarga) e vai para um dia fácil
  mais à frente, se houver um sem dias duros ao lado; senão fica de fora. Com a
  forma (TSB) abaixo de −30, o dia passa a recuperação (ou a descanso, se já era
  recuperação). Se a semana já vai acima da meta, encurta-se o que falta. **O que
  ficou por fazer não se recupera**: não se acumula nos dias seguintes.
- **Os treinos**: primeiro procura-se na tua biblioteca (`/treinos`) um da mesma
  categoria e com a duração certa (±25 %); senão o treinador gera um («Plano ·
  Limiar 4×8′», «Plano · VO2 5×4′», «Plano · Longa 2h00»…) e grava-o na biblioteca
  quando carregas em **Escolher** (os antigos do plano saem). Na corrida os
  treinos são para a passadeira (modo manual), na bicicleta e no remo com ERG.
- **O ecrã**: a fase e o que quer dizer, a prova e as semanas que faltam, o TSS
  feito e a meta, a fitness e a forma de hoje; os sete dias com a sessão, a
  duração, o TSS, o alvo, o que mudou (era / ↻ porquê) e o estado (✅ feito,
  ◐ em parte, ✖ ficou por fazer, + fora do plano); por baixo, a próxima semana.
  **⚙ O meu plano** muda os dias, as modalidades, o ginásio, a prova e a forma de
  partida (**recomeçar as fases do zero** volta à 1.ª semana de base).
- **As tuas rotas** (🗺): se tens rotas guardadas, o plano sugere em cada dia a
  que melhor enche a sessão, com o tempo estimado pela tua FTP (ou ritmo) e pelo
  declive de cada rua. Num dia com treino, a rota pode dar várias voltas («🗺
  Voltinha ×6»), porque se repete até o treino acabar. Num dia de jogo livre, só
  se sugere uma rota que se faça numa volta. **Fazer hoje** já põe a partida nessa
  rota.
- **Na rua, numa subida** (⛰): nas sessões-chave de bicicleta e de corrida (VO2,
  limiar, sweet spot, tempo), o plano sugere também uma subida de Lisboa que dê
  os intervalos certos — «6× Subida à Graça a 115 %». **Preparar** faz o treino
  N× subida (ver «Treino no terreno») e põe a partida nessa rota.
- **A Volta a Lisboa** (🏆): os dias das etapas entram no plano como **provas**
  («Etapa 2 da Volta a Lisboa · Plana», com 15 min de aquecimento); a véspera da
  primeira etapa, se era dura, passa a **abertura**; os dias duros entre etapas
  passam a **recuperação**. No dia de uma etapa, **Fazer hoje** abre a Volta.

O plano guarda-se em `~/ErgQuest/plano.json`.

## Limiares e testes (📈)

No ecrã inicial, nas Atividades ou em Opções → Perfil. Os limiares (FTP de
bicicleta e de remo, ritmo de limiar a correr, FC de limiar) dão as zonas, o
TSS, os alvos dos treinos, o ritmo das entregas e o plano do Treinador; por isso
convém que estejam certos.

- **Estimativa automática**: o jogo olha para os últimos 90 dias e procura os
  melhores esforços — 20 minutos (× 0,95), 1 hora, 8 minutos (× 0,90) na
  bicicleta e no remo; 30 minutos a correr (ritmo ajustado ao declive); a FC
  média dos esforços duros para a FC de limiar. Só contam voltas com **aparelhos
  a sério** e `.fit` vindos de fora (relógio, ciclocomputador); o modo teclado e
  os aparelhos simulados ficam de fora.
- **Sugestões**: só para melhor (≥ 3 % e ≥ 3 W, ou ~2 % no ritmo). **Ignorar**
  deixa o valor como está; a sugestão só volta se aparecer um esforço ainda
  melhor. **Atualizar** grava no perfil (o mesmo das páginas de treinos).
- **Curva de potência**: os melhores 5 s, 1, 5, 8, 20, 30 e 60 minutos, em W e
  W/kg, com a data; na corrida, o ritmo a 20, 30 e 60 minutos.
- **Testes** — **Escolher** põe a modalidade e o treino no ecrã inicial (com o
  ERG certo); escolhe uma partida plana ou um recinto e começa:
  - *Teste de rampa (bicicleta)*, com ERG: degraus de 1 minuto, cada um mais
    forte, até não aguentares; FTP = 75 % do melhor minuto.
  - *Teste de 20 minutos (bicicleta)*, sem ERG: FTP = 95 % da média; FC de
    limiar = 95 % da FC média.
  - *Teste de 20 minutos (remo)*: FTP de remo = 95 % da média.
  - *Teste de 30 minutos (corrida)*, na passadeira: ritmo de limiar = ritmo
    médio; FC de limiar = média dos últimos 20 minutos.

  No fim, o cartão da volta mostra o resultado. O teste mais recente pode
  sugerir subir **ou descer** os limiares (é uma medição feita de propósito). No
  modo teclado o resultado aparece mas não muda nada.

O que se ignorou e os testes feitos guardam-se em `~/ErgQuest/limiares.json`.

## Treinos no mundo

No ecrã inicial, em **Treino**, escolhe-se um treino da biblioteca (os do
construtor em `/treinos`, da modalidade escolhida), ou "Sem treino — volta livre".

- **ERG ligado** (bicicleta com rolo inteligente; remo com a Domyos): o aparelho
  impõe os watts de cada bloco. Na Domyos, o nível de resistência ajusta-se sozinho
  (ERG por resistência). No mundo anda-se com os watts reais, mas o declive não
  se sente: o rolo não recebe o declive.
- **ERG desligado**: sentes a estrada (o rolo recebe o declive) e cumpres o alvo
  com as mudanças, como lá fora. Sem destino no GPS, nos cruzamentos aparece
  **🎯 encaixa no treino** no ramo onde o alvo dos próximos blocos se cumpre com
  conforto: nem uma rampa de 10 % na recuperação, nem uma descida no limiar.
  Com destino, manda o GPS.
- **Remo por níveis**: cada bloco põe o seu nível na Domyos.
- **Corrida**: o alvo é a velocidade (e a inclinação) do bloco, para pores na
  passadeira.
- **No ecrã**, por baixo do nome da rua: o bloco, o tempo que falta, o alvo (azul
  abaixo, verde no alvo, vermelho acima), o bloco seguinte, a % do tempo no alvo
  e o perfil do treino, com a marca de onde vais.
- Com pedais e ERG, o alvo vale nos pedais (como no banco de testes).
- Quando o treino acaba, a volta continua livre. Há um só `.fit`, o da volta, com
  o percurso, e o resumo do treino aparece no fim.
- Os pedidos e o XP funcionam como numa volta livre.

## Recintos: velódromos, crits e pistas

No ecrã inicial, em **Partida**, além dos sítios da cidade há os recintos da
modalidade. São circuitos fechados: não há cruzamentos nem GPS, dá-se voltas, e o
jogo conta-as (volta atual, última, melhor e média no fim). Treinos funcionam
igual (com ou sem ERG). Não há entregas nos recintos.

| Recinto | Modalidade | Volta | Como é |
| :--- | :--- | :-: | :--- |
| Velódromo do Tejo, de Alverca, da Arrábida | ciclismo | 250 m | pista de madeira coberta, curvas a 42° e retas a 12°; a câmara inclina com a pista; plano (o rolo fica a 0 %) |
| Pavilhão Alcântara, Arena Odivelas, Hangar do Barreiro (crit coberto) | ciclismo | ~900 m | circuito num pavilhão com chicane e uma rampa de 1,5 % que sobe e desce em cada volta |
| Circuito da Avenida, Volta ao Parque Eduardo VII (crit de rua) | ciclismo | 1,5–2,2 km | ruas reais fechadas com grades (Av. da Liberdade, Marquês…), com a altimetria das ruas |
| Pavilhão do Terreiro, Pista Coberta de Benfica e de Almada | corrida | 200 m | pista coberta, curvas inclinadas |
| Pista do Campo Grande, do Jamor, da Caparica | corrida | 400 m | pista ao ar livre, 8 pistas |

Os recintos abrem com o nível, pela zona onde ficam (o Pavilhão do Terreiro, na
Baixa, abre logo). No `.fit` a atividade fica com o nome do recinto.

## Corridas contra NPCs (velódromos e crits)

Num recinto de ciclismo, por baixo da **Partida**, aparece **Corrida**: escolhe a
categoria e a duração (curta ~10 min, média ~20, longa ~40; o número de voltas
depende da volta do recinto). Sem categoria, são voltas livres como antes.

| Categoria | W/kg dos NPCs |
| :-: | :-: |
| E · Iniciação | 1,8–2,4 |
| D | 2,4–2,9 |
| C | 2,9–3,4 |
| B | 3,4–4,0 |
| A | 4,0–4,8 |

A tua categoria (pelo FTP e pelo peso do perfil) vem marcada «(a tua)».

- **15 NPCs**, cada um com FTP, peso, reserva acima do limiar (W′) e sprint
  próprios, com a mesma física que tu. **Contagem** de 5 s e **partida lançada**
  (todos a ~30 km/h).
- **Vácuo**: na roda de alguém poupas até 35 % do ar, mais no meio do pelotão
  (até 50 %). A mesma potência dá mais velocidade e o **rolo recebe menos
  declive** (o ar poupado convertido em rampa: ~1 % na roda, a 40 km/h). Debaixo
  do nome da rua: «🌀 Na roda de Rui · vácuo 35 % · rolo −1,0 %».
- **O pelotão**: quem vai na frente puxa e, ao fim de 20–45 s, encosta e deixa
  passar; quem vai atrás segue a roda com a potência que for precisa — até a W′
  acabar, e aí fica. Mais para o fim o ritmo sobe.
- **Ataques** («⚡ Tiago ataca!»): de minuto a minuto, um dos da frente com
  pernas arranca a 125–160 % do FTP durante 12–30 s. Quem pode segue; os outros
  perseguem. **🔔 Última volta** e **sprint** nos últimos 150–300 m.
- No painel da direita: a tua posição, a volta, o que falta e a classificação ao
  segundo (os 6 primeiros e quem vai perto de ti), com os W/kg de cada um. Os
  NPCs têm o nome e os W/kg por cima.
- No fim: a classificação, com os tempos. **XP** a mais pela posição (vitória
  como 3 entregas de 5 ★, pódio como 2, primeira metade como 1). Terminar antes
  da meta é **desistência**. Nas Atividades fica como «Corrida: recinto
  (categoria) · posição».

## Grupos na cidade (👥)

Na bicicleta, no mundo aberto, o painel do GPS tem **👥 Grupo**: escolhe o ritmo
(**Z2 tranquilo**, **Z2**, **Z2 rápido**) e **Juntar-me**. Sai um grupo de 8 de
onde estás para um sítio a 5–15 km (a Belém, ao Parque das Nações…), com o
percurso no GPS.

- O grupo espera por ti a rolar devagar; **entra na roda** (a menos de 5 m) e
  arrancam ao ritmo escolhido, calculado pelo teu FTP: quem puxa vai a 62–80 %,
  e na roda fazes **Z2 a sério** com menos esforço (o vácuo, como nas corridas).
  Também rodam na frente.
- Se ficas a mais de 12 m, o grupo abranda um pouco; a mais de 60 m durante um
  minuto, ou fora do percurso, **segue sem ti**. **Sair** deixa o grupo.
- No painel: o destino, quantos são, a velocidade, quanto falta e se estás na
  roda. No fim: «Chegaste a Belém com o grupo (25 min na roda)».
- Encaixa nos dias de **jogo livre** do Treinador.
- **Numa rota tua**: no painel do GPS, ao lado do ritmo, escolhe **🗺 uma das tuas
  rotas** em vez de «🎲 ≈10 km». O grupo sai de onde estás, leva-te ao início da
  rota e fá-la contigo até ao fim («Chegaste a fim de Voltinha com o grupo»). O
  teu tempo na rota fica guardado, como em qualquer volta à rota.
- Fora dos grupos também há vácuo: atrás de um ciclista NPC que vá no mesmo
  sentido, na mesma linha, a menos de 9 m.

## Segmentos e fantasma (🏁)

Troços fixos de Lisboa, traçados no mapa real, cada um para a sua modalidade:

| Segmento | Modalidade | Distância | Como é |
| :--- | :--- | :-: | :--- |
| Avenida da Liberdade | ciclismo e corrida | 1,1 km | dos Restauradores ao Marquês, 3 % |
| Marginal: Cais do Sodré → Belém | ciclismo | 6,3 km | Av. 24 de Julho e Av. da Índia, plano |
| Sprint da Infante D. Henrique | ciclismo | 0,9 km | do Campo das Cebolas a Santa Apolónia |
| Subida à Graça | ciclismo | 0,9 km | pela Calçada de Santo André, 6 % |
| Rampa do Castelo | ciclismo | 0,5 km | 7 % |
| Calçada da Estrela | ciclismo | 0,6 km | 8 % |
| Ribeira das Naus | corrida | 0,8 km | à beira-rio |
| Subida ao Castelo | corrida | 0,3 km | 12 % |
| Rio: Cais do Sodré → Terreiro do Paço | remo | 1,5 km | faixa do rio |
| Rio: Alcântara → Belém | remo | 5,2 km | faixa do rio |

- Na cidade há um **arco verde** na partida e um **vermelho** na meta (o nome
  aparece quando estás perto) e o traçado a laranja no minimapa. Abrem com o
  nível, como as zonas.
- Conta quando se **entra pela partida** e se passa por todas as ruas do traçado
  até à meta. Sair do traçado, dar meia-volta ou fazer pausa anula a tentativa.
- Durante a tentativa, no painel da direita: a distância feita, o tempo e a
  **diferença para o recorde** (verde à frente, vermelho atrás), segundo a
  segundo. O **fantasma** — o teu melhor tempo — vai na estrada, azul e
  transparente, ao ritmo exato dessa passagem.
- No fim: **🏆 Recorde pessoal** (com quanto melhoraste) ou o tempo, a diferença e
  a posição entre as tuas passagens. Guarda-se a potência média, os W/kg, a FC e a
  velocidade; no resumo da volta e nas Atividades aparecem os segmentos feitos.
- **🏁 Segmentos** (no ecrã inicial e no painel do GPS): a lista por modalidade,
  com o recorde, os W/kg e as 5 melhores passagens; durante a volta, **Ir para
  lá** põe o GPS na partida.
- **Recintos**: cada volta conta. A melhor volta de sempre em cada velódromo, crit
  ou pista corre contigo como fantasma, com a diferença no painel.
- **⚔ O rival**: cada segmento tem um NPC com tempo próprio, que anda contigo
  (laranja, ao lado do fantasma) a ritmo certinho. O primeiro é feito à tua
  medida (95 % do teu limiar de hoje, do princípio ao fim). Ganhas-lhe? Chega um
  novo, **3 % mais rápido do que o teu tempo** — «o habitué», «o dono do
  segmento», «a lenda do bairro». No painel aparece a diferença para ele; na
  lista, o rival de cada segmento e quantos já bateste.
- No **modo teclado** os tempos não contam para os recordes nem para os rivais
  (o fantasma e o rival aparecem na mesma).

Os tempos, as corridas e os rivais guardam-se em `~/ErgQuest/segmentos.json`.

### Rankings por categoria (📊, offline)

Sem servidor, cada segmento (e cada rota tua) tem uma **tabela da tua
categoria**: 200 atletas imaginários, sempre os mesmos, feitos com a física do
jogo — cada um com o seu peso, um limiar dentro da faixa da categoria e a forma
do dia — a fazer o segmento a ritmo de prova. Diz onde ficarias com o teu melhor
tempo.

| Categoria | Ciclismo (W/kg) | Remo (W/kg) | Corrida (ritmo de limiar) |
| :-: | :-: | :-: | :-: |
| E | até 2,4 | até 1,6 | mais lento do que 5:30 /km |
| D | 2,4–2,9 | 1,6–2,0 | 5:30–4:50 |
| C | 2,9–3,4 | 2,0–2,4 | 4:50–4:20 |
| B | 3,4–4,0 | 2,4–2,9 | 4:20–3:50 |
| A | 4,0 ou mais | 2,9 ou mais | 3:50 ou mais rápido |

- A categoria vem do perfil (FTP, FTP de remo, ritmo de limiar e peso). Na lista
  dos 🏁 Segmentos e das 🗺 Rotas aparece a tua letra e onde ficarias («na tua
  categoria ficarias em 37.º de 201»); **📊 Tabela** mostra os 10 primeiros e os
  que estão à tua volta, e deixa ver as outras categorias.
- No fim de cada tentativa (com aparelhos), a mensagem também diz o lugar na
  categoria.
- Quando o limiar sobe (no perfil ou em 📈 Limiares) e passas de categoria:
  «⬆ Subiste à categoria B de ciclismo! Os rankings passam a ser contra a B.».
  A categoria de cada desporto aparece nas 📊 Estatísticas.

As categorias e quando mudaram guardam-se em `~/ErgQuest/categorias.json`.

## As tuas rotas: .gpx ou desenhadas (🗺)

Uma rota tua — a volta de domingo, o treino de corrida de sempre — passa a existir
no jogo. **🗺 Rotas** está no ecrã inicial e no painel do GPS. Há duas maneiras
de a criar: a partir de um .gpx, ou desenhada no mapa (mais abaixo).

1. **Escolher .gpx** (do relógio, do ciclocomputador, de uma app de rotas: trilho,
   rota ou pontos) e a modalidade.
2. O jogo **põe o traçado em cima do mapa do teu nível**. No mapa, as ruas das
   zonas abertas aparecem com a cor da zona e as das zonas fechadas a cinzento. Por
   cima vai o traçado do .gpx: verde onde está dentro do teu mapa, vermelho onde
   passa por uma zona fechada (ou por uma ponte ou travessia bloqueada), laranja
   tracejado onde sai do mapa do jogo. A branco vai a rota já encaixada nas ruas,
   com a partida 🟢 e a chegada 🔴. Por baixo, as zonas: ✓ abertas, 🔒 com o nível
   em que abrem.
3. **Só se guarda se couber no mapa disponível para ti** nessa modalidade:
   nenhuma parte em zonas fechadas, e quase nada fora do mapa. O ruído do GPS e um
   atalho por um parque contam até 5 % do traçado. Se não couber, o jogo diz
   porquê: «passa por Zona Centro — abre no nível 3 (5,6 km)», «2,1 km do traçado
   não estão no mapa do jogo», «o remo é só no rio». Quando subires de nível,
   tenta outra vez.

**Como se encaixa.** Cada ponto do traçado, de 20 em 20 m, procura a rua mais
perto onde se pode andar nessa modalidade. As ruas que o traçado acompanha, **no
sentido em que vai**, formam um corredor; entre pontos de passagem (de 250 em
250 m) segue-se o caminho que prefere esse corredor. Assim:

- nas avenidas com duas faixas de sentido único fica a faixa certa;
- ao lado de uma ciclovia paralela o encaixe não salta entre as duas;
- uma ida e volta pela mesma rua fica como está;
- de bicicleta respeitam-se os sentidos proibidos;
- no rio, que no mapa tem poucas linhas, a folga é maior.

**Desenhar no mapa (✏).** Sem .gpx, a rota faz-se no próprio jogo:

1. **✏ Desenhar no mapa** abre o mapa do teu nível à tua volta (ou na primeira
   partida aberta da modalidade). As ruas das zonas abertas têm a cor da zona, as
   fechadas estão a cinzento.
2. **Clica nos pontos por onde queres passar**, pela ordem. O jogo liga-os pelo
   caminho mais curto **só pelas ruas abertas** (e, de bicicleta, pelo sentido
   certo das ruas). Cada ponto agarra-se a uma ponta da rua mais perto; o jogo
   escolhe as pontas que dão o caminho mais curto no conjunto. Por isso, a rota
   desenhada cabe sempre no mapa disponível para ti.
3. Um ponto numa zona fechada fica a vermelho e o jogo diz qual é («o ponto 4 fica
   numa zona fechada (Zona Centro — abre no nível 3)»). Um ponto longe de
   qualquer rua (no rio, de bicicleta) também fica a vermelho.
4. **➡ Só ida**, **🔁 Fechar a volta** (regressa ao primeiro ponto) ou **↔ Ida e
   volta** (volta pelos mesmos pontos). **↶ Desfazer** tira o último ponto e
   **Limpar** recomeça.
5. Arrasta para mover o mapa; a roda do rato (ou **−** e **+**) aproxima e
   afasta, e **⌖** volta ao início.
6. Põe um nome e **Guardar rota**.

**Editar uma rota desenhada (✏ na lista).** Os pontos voltam ao mapa e o botão
passa a **Guardar alterações**:

- **arrasta um ponto** para o mudar de sítio;
- **clica na linha branca** da rota para pôr um ponto a meio (entra entre os dois
  pontos onde o desvio é menor); um clique fora da linha junta um ponto no fim;
- **botão direito** num ponto tira-o;
- **⇄ Inverter** faz a rota ao contrário; o modo (só ida, fechar a volta, ida e
  volta) também se pode mudar.

Ao guardar, a rota fica com o mesmo nome na lista (ou o novo, se o mudaste). Se o
caminho pelas ruas mudou, os tempos guardados dessa rota (recorde, fantasma e
rival) **recomeçam** — o jogo pergunta antes; se só mudaste o nome, ficam.
**⧉ Duplicar** faz uma cópia («Voltinha (cópia)»), boa para experimentar uma
variante sem perder a original. As rotas de um .gpx não se editam ponto a ponto:
duplica-as e desenha por cima, ou importa outra vez.

**⬇ .gpx**: qualquer rota guardada (importada ou desenhada) sai em .gpx para o
relógio ou o ciclocomputador. Sai pelas ruas do jogo, com a altitude.

**Fazer a rota:**

- **▶ Começar aqui** (na lista) leva ao ecrã inicial com a partida na rota; também
  se escolhe em **Partida → As tuas rotas**. Começas na primeira rua da rota e o
  GPS segue-a rua a rua até ao fim.
- **Com um treino** (o do Treinador ou um da tua biblioteca), **a rota repete-se
  até o treino acabar**: no fim de cada volta o GPS começa outra («🔁 Volta 2 à
  rota Voltinha»). Se a rota não é uma volta fechada, o GPS leva-te primeiro de
  volta ao início. Cada volta tem o seu tempo. O ecrã inicial diz quanto demora
  uma volta ao ritmo do treino e quantas voltas o treino dá. Quando o treino
  acaba, a volta em curso é a última.
- Durante uma volta na cidade, **🧭 Seguir** (ou escolher a rota no painel do GPS):
  o GPS leva-te ao início e depois segue-a.
- Se saíres da rota, o GPS leva-te de volta à rua onde ias. Se desligares o GPS
  (G) ou aceitares uma entrega, a rota fica de lado. Volta quando ligares o GPS
  outra vez, ou quando a missão acabar («🗺 De volta à rota»).
- No topo aparece quanto já fizeste («🗺 Volta de domingo: 3,2 de 12,4 km»; com
  um treino, também a volta: «🗺 Voltinha (volta 2): 1,1 de 2,1 km»).
- Se a rota pede uma meia-volta (uma ida e volta, ou um beco), o GPS dá-a no
  cruzamento.
- Cada rota conta como um **segmento**: tempo, recorde pessoal, **fantasma** e um
  rival, como os segmentos de Lisboa. No modo teclado o tempo não conta para o
  recorde.
- O tempo na rota só conta **quando o GPS a está a seguir**: passar pelas mesmas
  ruas numa volta livre, ou acabar uma volta fechada e seguir em frente, não abre
  outra tentativa.
- **🤖** (na lista) abre uma corrida **contra bots nesta rota** (ver «Desafios
  contra bots»), e na bicicleta um **grupo** também a faz contigo (ver «Grupos na
  cidade»).
- **👁** mostra a rota no mapa do nível e **🗑** apaga-a (os tempos ficam nas
  atividades).

| Ficheiro | O que guarda |
| :-- | :-- |
| `rotas.json` | as rotas (as ruas por ordem e o traçado original — ou os pontos desenhados —, para se voltarem a encaixar se o mapa do jogo mudar) |
| `segmentos.json` | os tempos de cada rota, como os dos segmentos |

### Prémios de montanha e metas volantes

O jogo lê o perfil de cada rota e marca:

- **⛰ Prémios de montanha** nas subidas a sério (pelo menos 8 m a subir a 2 % ou
  mais), com a categoria pelos metros a subir: 4.ª (8 m), 3.ª (25 m), 2.ª (50 m),
  1.ª (100 m), Especial (200 m).
- **⚡ Metas volantes** nas rotas com 2 km ou mais (uma a meio; duas, a um terço e
  a dois terços, a partir de 8 km), num troço plano, com 250 m de sprint.

Cada um tem o **seu tempo e o seu recorde**, separado do da rota («⛰ Prémio de
montanha 1: 2:31 — 🏆 recorde!»). Na lista das rotas aparecem com o melhor tempo.

### Treino no terreno (🏋)

Um treino que **segue o terreno** da rota, em vez do relógio: **🏋 Treino no
terreno** (na lista) escolhe o alvo para as subidas, os planos e as descidas
(por omissão, de bicicleta, 105 / 75 / 50 % do FTP), quantas voltas e se a
primeira é para aquecer. Cada bloco começa e acaba **onde o terreno muda** — sobe
forte em cada subida e recupera nas descidas — e o jogo acerta o bloco pelo sítio
onde estás na rota (se o GPS te desviar, o treino volta a acertar). No fim, 5 min
a arrefecer. No remo, que é plano, é um alvo por volta.

**N× uma subida** (🔁 na lista dos 🏁 Segmentos, nas subidas): sobe a fundo, desce
e volta ao início a recuperar, N vezes. A rota «Subida à Graça (sobe e volta)»
fica nas tuas rotas e serve para as vezes seguintes. O 🗓 Treinador sugere-o nas
sessões-chave.

### A análise das subidas

No fim de um treino no terreno (ou de um N× subida), o resultado da volta começa
com **cada subida, repetição a repetição**: tempo, watts, W/kg, batimentos e a
percentagem do limiar contra o **alvo** (na corrida, o ritmo), a média, a **vez
anterior** e uma frase — «📈 mais forte», «≈ igual» ou «📉 mais lento» (o mesmo
tempo com menos batimentos também é estar mais forte). E o **lugar na tua
categoria** com a melhor repetição, com ▲ ou ▼ face à vez anterior. Cada repetição
também aparece nas mensagens, à passagem.

- Uma subida só se mede se se entrar nela pelo princípio; o aquecimento não conta.
- Em **📊 Estatísticas → ⛰ Subidas treinadas** vê-se a evolução de cada uma, da
  primeira à última vez (tempo, W/kg e lugar na categoria); na **📊 Tabela** de um
  segmento, o teu lugar em cada um dos teus tempos.
- As sessões em modo teclado só se comparam com outras em modo teclado (⌨).

Tudo se guarda em `~/ErgQuest/analise.json`.

## A física, em resumo

- **Bicicleta**: watts contra o peso na rampa, os pneus e o ar. Com 75 kg, 200 W dão
  34 km/h em plano, 15 km/h a 5 % e 10 km/h a 8 %. Sem pedalar, a −6 % chega-se aos 55 km/h.
  A velocidade não salta: o arranque a 250 W leva 5 s até aos 19 km/h, e a meia-volta faz-se devagar.
- **Peso**: a encomenda, os passageiros e o riquexó contam no mundo **e no rolo**, que
  recebe o peso a mais como declive (na medida da dificuldade).
- **Cadência**: com aparelhos, a que o sensor mede. No modo teclado sai da velocidade e da
  mudança: ~88 rpm em plano, mais baixa nas rampas fortes; acima dos 70 km/h, a descer,
  as pernas já não acompanham e vai-se a rolar. No remo, as remadas por minuto sobem com
  os watts. A cadência não muda a velocidade por si: quem empurra são os watts.
- **Vento, chuva e corrente**: ver «Vento, chuva e corrente do Tejo».
- **Corrida** e **remo**: ver as secções seguintes.

## Corrida

- **Velocidade**: vem da passadeira (ou do footpod). Se não houver nenhuma
  ligada (ou no modo teclado), o jogo liga a **passadeira manual**: indicas no
  jogo a velocidade e a inclinação que puseste na tua passadeira (+/− para
  ±0,5 km/h, [ e ] para ±0,5 %, ou os botões em baixo).
- **Rampas**: se a rua sobe mais do que a inclinação da passadeira, no mundo
  vais mais devagar, e a descer vais mais depressa. É o mesmo esforço pelo custo
  de correr em rampa (a subir, Minetti; a descer, o que se mede em corredores: o melhor
  é a −9 %, e a −18 % já custa o mesmo que em plano, porque as pernas travam). O jogo sugere a inclinação a pôr na passadeira:
  o declive da rua vezes a dificuldade, de 0 a 15 %.
- **No ecrã**: ritmo /km, velocidade, declive, FC, passos/min, passadeira (km/h e
  %), distância, tempo e subida.
- Corre-se pelas ruas, escadinhas e caminhos pedonais (a rede da corrida).
- **Caminho**: como na bicicleta, ← ↑ → escolhem o próximo cruzamento e ↓ dá
  meia-volta (volta livre); com GPS segue-se a rota (G desliga-o).
- **Pedidos**: 💊 entregas expresso de farmácias e floristas.
- O `.fit` é de corrida em passadeira, com a posição no mundo. O XP vai para a
  corrida (rTSS com o teu ritmo de limiar).

## Remo

- **Partida**: numa doca ou num cais do Tejo (Cais do Sodré, Terreiro do Paço,
  Santa Apolónia, Alcântara, Belém, Algés, Paço de Arcos, Cacilhas, Parque das
  Nações, Montijo). As docas abrem com as zonas do rio do nível de remo.
- **Velocidade**: os watts do remo movem o barco (P = 2,8·v³, como no
  Concept2). O barco tem massa: embala aos poucos, desliza quando paras de remar, e
  carregado leva mais tempo a embalar e a parar. No rio não há declive.
- As docas ficam na água, à beira do cais: é aí que se começa, recolhe e entrega.
- Rema-se pelas faixas de remo, marcadas com uma linha de boias, e nos cruzamentos
  das faixas escolhe-se com as setas.
- **No ecrã**: watts, ritmo /500 m, remadas/min, FC, suavidade, km/h, distância,
  tempo e TSS.
- **Pedidos**: ⚓ carga entre docas e para barcos ao largo. Conta também a **suavidade**
  das remadas (a consistência da potência).
- O `.fit` é de remo indoor, com a posição no rio. O XP vai para o remo.

## Entregas (o telemóvel)

À esquerda, por baixo dos dados, está o **telemóvel de pedidos**.

- **Ofertas**: há sempre um pedido para cada zona de treino, de Z2 a Z6 (ver a seguir). Quando
  aceitas um, entra outro dessa zona. 🍲 é comida de um
  restaurante e 📦 uma encomenda de uma loja. Cada pedido mostra a recolha → a
  entrega, os km até à recolha mais os km da entrega, a subida e o prazo.
- **Onde**: os estabelecimentos têm nomes inventados, mas estão sempre no mesmo
  restaurante ou café real do mapa. Cada bairro (1,5 km) tem os seus. Começa-se com
  um de cada tipo por bairro e abrem mais a cada 5 entregas desse tipo e a cada 10
  níveis. Quando não há lojas livres por perto, pede alguém da rua (ou de um barco). As moradas
  de entrega ficam em ruas de zonas abertas.
- **Prazo pessoal**, em duas partes: até à recolha vais com calma (o prazo é largo: serve de
  aquecimento ou de recuperação); **o relógio do esforço começa quando recolhes**. É o tempo que
  **tu** levas nesse caminho, com as rampas, o peso, o vento e a corrente, no fundo da zona pedida
  (no nível 1) ou mais perto do meio dela (nos níveis altos). Chegar tarde à recolha desconta.
- **Aceitar** (no telemóvel ou no resumo): o GPS leva-te à recolha (coluna laranja no
  mundo e ponto laranja no mapa). Ao chegar recolhes, e o GPS passa para a entrega
  (coluna verde).
- **Comida**: arrefece desde a recolha, tão depressa como o esforço pede (um pedido de VO2máx
  arrefece umas quatro vezes mais depressa do que um de resistência), e o termómetro está no telemóvel.
  **Encomendas**: o peso vai na bicicleta e nota-se nas subidas.
- **Estrelas** (1–5): a pontualidade, mais a temperatura na comida ou o estado da
  encomenda. Cada estrela dá XP no fim da volta. A comida bem avaliada (4,7 ou
  mais) pode trazer **gorjeta** (ver «Gorjetas e avaliação de estafeta»). Um quinto das
  estrelas vem do tempo passado na zona.
- **Pausa** (P): o prazo para e a comida arrefece só a 25 %.
- **Abandonar** desce a reputação. Terminar a volta com uma missão por acabar
  conta como abandono.
- **Os pedidos seguem-te**: à medida que andas, saem os que ficaram para trás e entram
  outros da zona onde estás. Os que ainda servem ficam, com a distância e o prazo
  acertados de onde estás agora (o prazo conta a partir do sítio onde aceitas).
- **Raio de procura**, no topo do telemóvel: 2,5, 5 ou 10 km de bicicleta; 1,5, 3 ou 6 km a
  correr; 4, 8 ou 16 km a remar. Com um raio maior há mais escolha e metade vem
  de mais longe. A escolha fica guardada (também em ⚙ Opções → Jogo). Um raio maior não
  abre zonas fechadas. "Procurar outros pedidos" troca a lista toda.
- O jogador (`~/ErgQuest/jogador.json`) guarda o XP, as entregas feitas por tipo,
  as últimas estrelas e os abandonos.

**Sempre dentro da área do nível.** A recolha, a entrega e todas as ruas dos dois
caminhos (até à recolha e da recolha à entrega) ficam em zonas abertas para a tua
modalidade, sem pontes nem travessias ainda fechadas. Um pedido que não cumpra
isto não aparece. O mesmo vale para os destinos do GPS: um sítio numa zona fechada
é recusado.

### Um pedido para cada zona de treino

A cor e o número de cada pedido dizem que esforço ele treina, contado do **teu** limiar (FTP na
bicicleta e no remo, ritmo de limiar na corrida). O telemóvel mostra logo os watts ou o ritmo.

| Zona | Watts (bicicleta e remo) | Ritmo (corrida) | Quanto dura o esforço |
| :--- | :--- | :--- | :--- |
| **Z2** Resistência | 55–75 % | 78–88 % da velocidade de limiar | 8 a 25 min |
| **Z3** Tempo | 75–90 % | 88–95 % | 6 a 16 min |
| **Z4** Limiar | 90–105 % | 95–103 % | 3,5 a 10 min |
| **Z5** VO2máx | 105–120 % | 103–112 % | 2 a 4,5 min |
| **Z6** Anaeróbia | 120–160 % | 112–140 % | 30 a 80 s |

Quanto mais duro o esforço, **mais curta a distância, mais apertado o prazo e mais depressa
arrefece a comida**. As teclas **1 a 5** abrem os pedidos de Z2 a Z6. Os de Z5 e Z6 fazem-se
sozinhos, sem outras entregas ao mesmo tempo.

Depois da recolha, uma barra mostra se vais **na zona**, se tens de ir mais forte ou mais calmo, e
a parte do esforço já feita na zona. As descidas em que não dá para fazer força não contam contra
ti. Com 60 % do esforço na zona tens tudo: até **+60 XP** e as estrelas todas. Quem vai uma zona
abaixo ainda pode entregar, mas perde XP e estrelas. Se as zonas não te parecem certas, acerta os
limiares (📈).

### Vento, chuva e corrente do Tejo

Em **⚙ Opções → Jogo → Vento e corrente** (ligado por omissão). O painel de cima mostra o vento
com uma seta, vista por ti (para cima: pelas costas), e quanto está contra ou a favor.

- **Vento**: com o tempo «real», é o de Lisboa naquele momento (Open-Meteo, precisa de Internet);
  com os outros tempos, um vento típico de cada um. Nas ruas abriga-se; nas pontes e no rio sente-se
  mais. Muda a velocidade e **sente-se no rolo** (até 4 % de declive a mais ou a menos).
- **Chuva**: os pneus rolam um pouco pior.
- **Corrente do Tejo**: segue a maré, com duas cheias e duas vazantes por dia, e marés vivas e
  mortas. É mais forte a meio do rio. É um cálculo aproximado: **não serve para navegar**.
- **Mais XP com mau tempo**: até +35 % num pedido feito com chuva e vento forte.

Os prazos já contam com tudo isto. Nos desafios, corridas, grupos, recintos e na volta guiada não
há vento nem corrente, para ser igual para todos.

### Turnos de estafeta (🕐)

No topo do telemóvel, **🕐 Fazer um turno**: escolhes **30, 60 ou 90 minutos** e o que queres
treinar (um pouco de tudo, resistência, limiar, VO2máx ou sprints). O jogo aceita os pedidos por
ti, uns a seguir aos outros:

- começa e acaba com pedidos em Z2, para aquecer e voltar à calma;
- o caminho até cada recolha é a recuperação (1,5 a 3 min, conforme a zona);
- o último pedido escolhe-se para acabar perto da hora (uns minutos antes ou depois).

No fim há um **resumo**: pedidos, estrelas, tempo em cada zona e até +3 XP por minuto de turno.
Acabar antes da hora não dá esse XP, mas o que já entregaste conta. Os turnos ficam em
`~/ErgQuest/turnos.json`.

### Clientes habituais e histórias (🤝 📖)

- **Clientes**: as lojas, as docas e as pessoas lembram-se de ti. Com trabalhos de 4 ★ ou mais
  passas a conhecido (2), habitual (5), amigo da casa (12) e da família (25). Dá +5 a +20 % no XP das
  estrelas, mais gorjetas, e chamam-te mais vezes. Abandonar um pedido afasta-te.
- **Histórias**: há seis, duas por desporto, em quatro capítulos. Cada capítulo é um pedido numa
  zona de esforço diferente e aparece na rua, como surpresa. **O seguinte só chega noutro dia.** Com
  menos de 3 ★ o capítulo repete-se. Acabar uma história dá +300 XP.

Vê-se tudo em **🏅 Conquistas → Clientes** e **Histórias**; fica em `~/ErgQuest/clientes.json`.

### O resumo de um pedido

Clica num pedido — **na lista, no ponto do mapa ou na pessoa que está na rua** — para o
veres antes de aceitar:

- **De quem é**: o restaurante, a loja, a doca, a pessoa ou o passageiro do táxi, e a rua.
- **Altimetria**, com um **separador branco na origem do pedido**: a laranja o caminho de
  onde estás até lá, a cinzento-azulado o que vem depois. Por baixo, os km, a subida e a
  rampa mais dura (100 m seguidos) de cada parte.
- **XP**: quanto podes ganhar, separado em esforço, 5 estrelas, tempo na zona, mau tempo e
  bónus de surpresa. É uma
  estimativa à intensidade do teu nível; o XP do esforço conta-se no fim, pelo que fizeste.
- O prazo, o peso e, se não puderes aceitar agora, porquê.

Enquanto está aberto, os números acertam-se à medida que andas.

### Os pedidos na rua e na água

Quem fez o pedido está lá: o empregado com a ementa à porta do restaurante, o passageiro
de braço no ar com a mala, a pessoa no pontão da doca. Vês o nome por cima e podes clicar.
De mais longe vê-se a coluna de luz (branca nas entregas, lilás nos serviços).

### Surpresas

Há pedidos que **não aparecem no telemóvel nem no mapa**: só se veem quando passas por
eles, com um anel dourado. A rulote sem estafeta, o colega com o pneu furado, um táxi
chamado à beira da estrada; no rio, um pescador sem gasóleo, um veleiro à deriva, uma boia
com carga. Aparecem de vez em quando (a cada 1,5–3,5 km de bicicleta, 0,6–1,4 km a correr,
1–2,2 km a remar), e se seguires em frente ficam para trás.

Dão **XP a dobrar**: o que o pedido já dava, mais um bónus do mesmo valor com 5 estrelas
(menos, com menos estrelas). Não há surpresas durante um treino, um desafio ou a volta guiada.

## Serviços: táxi, recados, perseguições e salvamentos

No telemóvel, por baixo das entregas, há **serviços** (um de cada tipo à tua
volta; as perseguições e os salvamentos só de vez em quando). Faz-se um de cada vez, e não ao mesmo tempo que uma entrega. Tudo fica
dentro da área do nível, como as entregas.

- **🛺 Táxi** (bicicleta a partir do nível 8: **riquexó**; remo a partir do nível
  12: **bote-táxi**; a licença pede também **Robustez 0,30**, do ginásio). Ao aceitar, trocas de veículo: o riquexó pesa 65 kg e tem
  mais arrasto, e o bote-táxi é mais pesado do que o barco de sempre. Vais buscar
  1–2 passageiros (até 4 no bote) e levá-los a um sítio conhecido (praça,
  miradouro, doca). O peso dos passageiros e da bagagem soma-se. As estrelas são
  pela pontualidade (80 %) e por não te arrastares mais devagar do que a pé nas
  subidas com gente a bordo (20 %). A viagem treina Z2, Z3 ou Z4, conforme o tamanho. **Travagens e curvas não contam**: num rolo não
  dá para simular.
- **📝 Recado urgente**: ir dizer (ou levar) uma coisa a alguém, já. Vais com calma ter com quem
  o pede e daí é um esforço curto em **Z4, Z5 ou Z6** até à outra pessoa.
- **📝 Recado** (bicicleta e corrida, em Z2 ou Z3): um vizinho pede para passares por 2–3 lojas
  e levares tudo a casa dele. **A ordem é tua**: o GPS leva-te à loja mais perto,
  mas se passares por outra também conta. Cada compra pesa; o que levas de casa
  (livros para a biblioteca, um casaco para a lavandaria) pesa até o deixares. Casa
  no fim (antes disso, o telemóvel avisa que faltam lojas). Estrelas pela
  pontualidade.
- **🚨 Perseguição — apanhar o ladrão** (bicicleta e corrida): um ladrão foge para um sítio a 2,5–5 km
  (1,5–3,5 km a correr), ao teu ritmo de limiar (92–102 %, a subir com o nível), e
  faz **arrancadas**, avisadas 5 s antes ("⚠ O ladrão vai arrancar!"; na passadeira
  manual carregas tu no **+**). Vês o ladrão no mundo (vermelho) e no mapa. O
  telemóvel mostra a diferença em metros. Apanhas-o se chegares a menos de 6 m. Ele
  foge se chegar ao destino ou se a diferença passar de 300 m (ou 200 m mais do que
  tinha ao começar), mas só depois de 1,5 min de perseguição. A descer, também ele
  trava (no máximo 54 km/h de bicicleta e 23 km/h a correr). Estrelas pela rapidez: 5
  se o apanhas na primeira metade da fuga, 4 até três quartos, 3 depois disso.
- **🛟 Salvar uma vida** (remo): alguém caiu ao rio a 400–1500 m. Tens de lá chegar
  **antes do barco dos bombeiros**: o prazo é o tempo do caminho ao teu limiar (do
  limiar no nível 1 a 108 % no nível 40) e mais 20 s, e conta de onde estás quando
  aceitas. A pessoa agarra-se ao barco (+75 kg de arrasto) e levas-la à doca mais
  perto. Se não chegares a tempo, os bombeiros tratam dela (a pessoa fica bem; o
  esforço conta na mesma). Estrelas: 70 % pela folga com que chegas (20 % de folga é
  perfeito) e 30 % pela pontualidade até à doca.

**Raros, porque pedem tudo.** Perseguições e salvamentos aparecem em cerca de uma
procura em cada três (no modo `--tudo-aberto`, sempre). Servem também para
**avaliar a capacidade aeróbia**: quando acabam (apanhado ou não, a tempo ou não),
o melhor esforço de 5 min desse bocado (ou de 2,5–5 min, corrigido para 5) dá uma
estimativa do **VO2máx** (ml/kg/min):

| Desporto | Estimativa |
| :--- | :--- |
| Bicicleta | 16,6 + 8,87 × potência de 5 min por kg |
| Remo | 14,4 × potência de 5 min por kg + 3,5 (custo de O2 com 20 % de eficiência) |
| Corrida | ACSM, segundo a segundo: 3,5 + 0,2 × v + 0,9 × v × declive (v em m/min) |

Só conta como avaliação **válida** se o esforço foi máximo (acima de 103 % do
limiar nesses minutos); se não, fica como «pelo menos». No modo teclado e com
aparelhos simulados fica marcada **⌨ simulada** e não entra na tendência. O valor
aparece numa mensagem, no resultado da volta e em **📊 Estatísticas**; fica guardado
em `aerobia.json`. É uma estimativa (não substitui um teste de laboratório), mas
serve para ver a evolução.

Os serviços também contam para o XP e aparecem nas Atividades.

## Gorjetas e avaliação de estafeta (⭐ 💶)

Como numa app de entregas, **o estafeta também é avaliado**. Cada entrega, táxi,
recado ou salvamento acabado recebe uma avaliação de 1 a 5, com
décimas: a pontualidade, a comida quente, a encomenda inteira, não te arrastares
nas subidas com passageiros, a remada suave. A tua **avaliação de estafeta** é a
média das últimas 100 («⭐ 4,86»). Vês-la no ecrã inicial, no telemóvel durante
a volta, no resultado (com a mudança desde o início da volta) e em 📊 Estatísticas.

**Gorjetas** são XP a mais, dadas pelo cliente:

- Só na **🍲 comida**, no **🛺 táxi** (riquexó e bote-táxi), nos **🛶 passeios**
  de barco (pessoas a bordo, no remo) e nos **📝 recados**. As encomendas, a carga
  no rio, as perseguições e os salvamentos não dão gorjeta.
- Só com uma avaliação de **4,7 ou mais**, e **nem sempre**: a probabilidade vai de
  35 % (4,7) a 65 % (5,0), e sobe 10 pontos se a tua avaliação de estafeta for de
  4,9 ou mais.
- O valor vai de **6 a 30 XP**: comida 6, recado 8, táxi e passeio 10, mais 1,5 por km, e
  até 30 % a mais com as avaliações mais altas. Nas datas especiais vem **a dobrar**
  (ver abaixo).
- Quando chega aparece «💶 Gorjeta! +12 XP · «Ainda vinha a escaldar, obrigado!»».
  No fim da volta, o resultado lista as gorjetas («💶 Gorjetas») e o XP entra no
  desporto da volta.
- Nos desafios contra bots não há clientes, e por isso não há avaliação nem gorjeta.

| Ficheiro | O que guarda |
| :-- | :-- |
| `avaliacoes.json` | as últimas 500 avaliações (tipo, nota, gorjeta) e o total das gorjetas |

## NPCs: a cidade com gente

À tua volta andam **ciclistas, corredores e barcos** (14 por omissão; **⚙ Opções →
Jogo → NPCs à volta**, 0 desliga). Cada um tem aparelhos simulados: um limiar, uma
potência que oscila como a de uma pessoa (força nas rampas, deixa correr nas
descidas e trava a partir dos 38 km/h), FC e cadência. A velocidade sai da mesma
física que a tua. Andam só pelas ruas do desporto deles (o remo no rio) e **só na
área aberta pelo teu nível**. Aparecem a 100–700 m de ti e somem-se a mais de 1,2 km.

- No mundo: cada um com a sua cor e o nome por cima (a menos de 120 m). No mapa:
  pontos cinzentos.
- Debaixo do nome da rua: o NPC mais perto (a menos de 80 m), com a potência, a
  velocidade e a FC dele.
- **Acenos**: de vez em quando (no máximo a cada 4 min), um NPC da tua modalidade
  mesmo à tua frente pára e **acena** («👋 tem um recado»): o recado dele passa a
  ser o primeiro do telemóvel («👋 Recado de Rui»). Aceita com o número, ou segue:
  ao fim de 60 s, ele continua o caminho. Só acenam quando não tens entregas nem
  serviços nem treino em curso.

## Trânsito, faixas e movimento

Lisboa no jogo é um mundo **perfeito para quem pedala, corre e rema**:

- **Sempre à direita.** Tu, os NPCs, o ladrão das perseguições e o rival dos
  segmentos andam do lado direito da rua (e os barcos do lado direito do rio). Quem
  vem mais depressa passa pela esquerda e volta à direita quando já tem espaço à
  frente; todos se desviam para não passarem uns por cima dos outros. Onde há carros estacionados, a faixa
  começa ao lado deles. Isto é só o que se vê: o caminho, a distância e o `.fit` são
  os mesmos.
- **Carros a circular** (⚙ Opções → Jogo → **Trânsito**: normal, pouco ou sem
  carros; quantos são depende também da qualidade dos gráficos — 6 na muito baixa,
  até 36 na alta). Andam pela direita, só nas ruas para carros e respeitando os
  sentidos únicos, e **cedem sempre**:
  - ao ultrapassar, deixam **1,5 m** de distância lateral; se a rua não dá (ou vem
    alguém de frente, ou estás a chegar a um cruzamento), **esperam atrás**, à tua
    velocidade;
  - num cruzamento, **param** se houver um atleta a chegar ou a atravessar — se vais
    virar à esquerda e vem um carro, o carro pára e passas tu;
  - entre eles, um de cada vez em cada cruzamento e nas curvas apertadas; nunca se
    tocam.
  Nos recintos (velódromos, crits, pistas) não há trânsito.
- **A câmara mostra o declive**: numa subida fica mais baixa e olha para cima, a
  ver a rua a subir; numa descida fica mais alta e olha para baixo. O ciclista (e,
  menos, o corredor) inclina com a rua.
- **O corpo ao ritmo dos aparelhos**: as pernas do ciclista seguem a **cadência**
  (0 com a bicicleta a rodar = deixa de pedalar), as do corredor os **passos por
  minuto** e os remos as **remadas por minuto** (a passagem na água é rápida e o
  regresso devagar). Sem dados de cadência, o jogo usa um movimento normal para a
  velocidade (a andar devagar, o corredor caminha). Os NPCs fazem o mesmo com a
  cadência simulada deles.
- **Corpos de gente**: os atletas têm corpo arredondado, com braços e pernas
  articulados (anca, joelho, tornozelo, ombro, cotovelo), mãos, cabeça com cabelo ou
  capacete e roupa de desporto. Na bicicleta os pés vão presos aos pedais e as mãos
  no guiador; a correr, o joelho dobra no balanço, os braços vão ao contrário das
  pernas e o corpo sobe e desce a cada passo; no remo, o banco desliza e a remada
  segue a ordem certa (pernas, costas, braços; e ao contrário no regresso), com as
  mãos nos punhos dos remos. Os NPCs variam no tom de pele e na cor do cabelo, e os
  passageiros do riquexó vão sentados.

## Vida na cidade: elétricos, ascensores, cacilheiros e gente a pé

A cidade anda à tua volta, com as linhas verdadeiras:

- **Elétricos** nas suas linhas: o **28E** (Martim Moniz – Campo de Ourique, pela
  Graça, Sé, Chiado e Estrela), o **12E** (a volta da Sé e do Martim Moniz), o
  **15E** articulado (Praça da Figueira – Algés, pela marginal), o **18E**, o **24E** e
  o **25E**; e o **Metro Sul do Tejo** (Cacilhas – Corroios e Cacilhas – Universidade).
  Andam nos carris, com as catenárias por cima, param nas paragens e esperam uns
  minutos no fim da linha. Os remodelados levam a vara ao fio; os articulados e o
  metro têm várias secções que dobram nas curvas.
- **Ascensores** da **Glória**, da **Bica**, do **Lavra** e da **Graça**: dois carros
  no mesmo cabo, um a subir e o outro a descer.
- **Cacilheiros** nas carreiras do Tejo: Cacilhas, Seixal e Montijo – Cais do Sodré,
  Barreiro – Terreiro do Paço, Trafaria e Porto Brandão – Belém. Veem-se de longe
  (até 4 km) e apitam à partida.
- **Gente a pé** nos passeios, cada um do seu lado direito, que atravessa nas
  passadeiras (ou nos cruzamentos) só quando não vem ninguém, e desiste e volta para
  trás se esperar demasiado. Quantos são depende da qualidade dos gráficos (nenhum na
  muito baixa, até 48 na alta); há menos à noite e com chuva.

As regras são as do trânsito: **quem pedala, corre e rema manda**. Um elétrico, um
ascensor ou um cacilheiro **para** antes de um atleta no caminho (o elétrico toca o
**sino**, o cacilheiro dá espaço largo aos remadores) e espera enquanto vais ao lado
dele; os carros esperam atrás dos elétricos e não entram nas ruas estreitas com carris
(lá só cabe o elétrico); tu e os NPCs contornam os elétricos parados e quem atravessa.
Nada toca em nada. Nos recintos não há nada disto.

## Som

Todo o som é **feito pelo próprio jogo** (não há ficheiros de som). Começa com o
primeiro clique ou a primeira tecla (os browsers não deixam tocar antes) e cala-se
quando mudas de separador ou de janela. Cada parte tem o seu volume em ⚙ Opções →
**Som** (o volume geral a 0 desliga tudo).

- **Ambiente** — o que há à tua volta: o murmúrio da cidade (mais forte onde há
  carros, mais baixo nos jardins e à noite), o rio quando estás perto da água, a
  chuva (com o tempo real ou escolhido), **pássaros** nos jardins e nos parques de
  dia, **gaivotas** perto do Tejo e das docas, **grilos** nos jardins à noite e os
  **sinos** das igrejas a dar as horas pelo relógio do computador (uma badalada à
  meia hora). Nos recintos cobertos não há sons da cidade.
- **Atleta** — o teu movimento:
  - o **vento**, que cresce com a velocidade (e vem às rajadas);
  - na bicicleta, os **pneus** — lisos no asfalto, a **trepidar na calçada** (mais
    depressa quanto mais depressa vais), a crepitar na terra —, a **corrente**, que
    pulsa com as pedaladas, a **roda livre** a estalar quando deixas de pedalar e o
    clique das **mudanças**;
  - a correr, os **passos** ao ritmo da passada (secos na calçada, abafados na terra
    e na pista);
  - no remo, a **pá a entrar na água** no ataque, a saída no fim da passagem, o
    remo na forqueta, o **banco a deslizar** no regresso e a água no casco.
- **Trânsito** — os carros, os elétricos e os cacilheiros mais perto (até 4): motor e
  pneus (nos elétricos, o zumbido do motor e as rodas nos carris; nos cacilheiros, o
  diesel e a água), mais alto quanto mais perto, do lado em que estão e mais agudos
  quando se aproximam (efeito Doppler); o **sino** do elétrico e o **apito** do
  cacilheiro.
- **Avisos** — um sinal curto com as mensagens: a curva a seguir, pedidos no
  telemóvel, recolhas, entregas, início e fim de segmento, recordes, voltas, a
  contagem e a partida das corridas, alertas (o ladrão vai arrancar, fora da rota).

## Ginásio e Robustez (🏋)

O ginásio não existe no mundo e **nunca dá watts nem nível**: dá **Robustez**
(de 0 a 1), que vale para as três modalidades.

| Robustez | O que dá |
| :--- | :--- |
| qualquer | XP × 0,85 (sem ginásio) até × 1,15 (Robustez 1); carga das encomendas de 2 até 10 kg |
| 0,30 | licença do riquexó (com nível 8 de ciclismo) e do bote-táxi (nível 12 de remo); passar do nível 19 |
| 0,50 | +1 pedido ao mesmo tempo; passar do nível 29 |
| 0,70 | passar do nível 39 |
| 0,85 | +2 pedidos ao mesmo tempo |

**Como se calcula**: das sessões de ginásio dos últimos **28 dias** com **20 min ou
mais**. 60 % é o volume (8 sessões enchem) e 40 % a regularidade (quantas das 4
semanas tiveram ginásio). Uma sessão **com FC** vale 1; **sem FC** vale 0,7 (não se
pode verificar). Sem ginásio, a Robustez desce sozinha e ao fim de 28 dias é 0.

Três maneiras de registar uma sessão (todas ficam nas **Atividades** com um `.fit`
de treino de força, e a carga entra no gráfico de **Forma**):

- **⏺ Gravar agora**: liga a cinta de FC (Polar H10) em «Ligar aparelhos», escolhe
  o tipo e carrega em começar. A FC fica gravada segundo a segundo. No fim indicas
  o esforço (RPE). A carga vem da FC de limiar (uma hora no limiar = 100). Não se
  grava ginásio a meio de uma volta, nem se começa uma volta a gravar ginásio.
- **✍ Registar à mão**: dia, hora, duração, tipo (força, funcional, core e
  mobilidade, pliometria, outro), esforço de 1 a 10 e uma nota. A carga vem do
  esforço (uma hora a 8 = 100). Até um ano para trás.
- **📥 Importar o .fit do relógio** (Garmin, Polar, Coros…): um treino de força com
  FC vale por inteiro. Também serve para importar qualquer outra atividade (fica
  nas Atividades, mas só o ginásio dá Robustez). Uma atividade que já lá esteja
  (à mesma hora) é recusada.

Apagar uma sessão nas Atividades tira-a da Robustez.

## Brick: bicicleta ↔ corrida

Na cidade, **T** (ou o botão **🔁 Trocar para corrida**) grava a parte da
bicicleta (o seu `.fit`) e começa a corrida no mesmo sítio, na rua mais próxima
onde se pode correr. O mesmo ao contrário. A passadeira manual começa parada, e o
tempo até começares a correr é a **transição** ("Transição: 1:23"), que fica no
resumo da segunda parte. O botão só aparece sem entregas nem serviços em curso.
Cada parte é uma atividade, com a etiqueta Brick 1, Brick 2…

## Desafios contra bots (⚔ → 🤖)

Sem servidor e sem outras pessoas: em **⚔ Desafios → 🤖 Contra bots** escolhes o
desafio, o desporto, a partida, quantos bots (1 a 5) e a dificuldade, e carregas em
**Começar**. A volta em curso termina e fica gravada; a nova começa parada, com
**10 s de contagem**, e no desafio o mapa abre-se todo.

| Desafio | Desportos | Ganha |
| :--- | :--- | :--- |
| **Crit** | 🚴 🏃 | quem acabar primeiro as N voltas (recinto ou um crit teu) |
| **Sprint** | 🚴 🏃 🚣 | quem chegar primeiro à meta (escolhes ou o jogo escolhe a 1–4 km); quem perde pode acabar e o tempo fica |
| **Entrega mais rápida** | 🚴 🏃 🚣 | cada um tem o seu pedido na mesma loja: o primeiro a entregar com 4,6 ou mais |
| **Táxi** | 🚴 🚣 | o mesmo táxi para todos (riquexó ou bote-táxi, sem licença no desafio): o primeiro a acabar com 4,6 ou mais |
| **Recado** | 🚴 🏃 | o mesmo recado para todos: o primeiro a acabar com 4,6 ou mais |
| **Apanhar o ladrão** | 🚴 🏃 | quem o apanhar; se fugir, quem ficou mais perto |
| **Salvar uma vida** | 🚣 | quem chegar primeiro à pessoa na água; se os bombeiros chegarem antes, quem estava mais perto |
| **Na tua rota** | 🚴 🏃 🚣 | quem acabar primeiro uma das tuas rotas (🗺); quem perde pode acabar e o tempo fica |

**Na tua rota** só aparece quando tens rotas guardadas nesse desporto (também se
abre com **🤖** na lista das rotas). Começam todos no início da rota e o GPS segue-a
até ao fim, mesmo numa volta fechada que acaba junto à partida. Os bots doseiam o
esforço pela duração: numa rota de 5 min vão bem acima do limiar (até 115 %),
numa de 1 h ao limiar, e numa mais longa abaixo dele. O teu tempo conta também
como uma volta à rota (recorde e fantasma).

Se ninguém chega a 4,6, ganha a melhor avaliação. Se terminares a volta a meio,
ganha o bot que ia à frente.

Os **bots** têm a **tua forma** (FTP, ritmo de limiar, FTP de remo e peso) vezes a
dificuldade — **fácil 88 %, igual 100 %, difícil 108 %** — com ±4 % de bot para
bot e pequenas variações de ritmo. Andam pelas mesmas ruas, param nas recolhas
e nos passageiros, levam o mesmo peso e, a descer, também travam. Aparecem no
mundo com 🤖 no nome, e o painel do desafio mostra onde vai cada um. Na
perseguição e no salvamento, o esforço também dá a avaliação aeróbia.

**XP**: ganhar dá 80 (+10 por cada bot além do primeiro, até 120); acabar dá 15;
no máximo **200 XP por dia** em desafios contra bots — os mapas abrem-se a jogar,
não a ganhar a bots. O histórico (classificação, tempos, os teus dados) fica em
**🏁 Histórico (bots)** e em `desafios-bots.json`.

## Volta a Lisboa (🏆)

Uma **prova por etapas** contra um pelotão de 7 bots, sempre os mesmos do
princípio ao fim. Abre-se no ecrã inicial (**🏆 Volta a Lisboa**), uma por desporto.

- **Criar**: 3, 4 ou 5 etapas, a dificuldade (fácil, igual a ti, difícil) e o
  ritmo (uma etapa por dia, ou dia sim, dia não). O jogo traça as etapas nas ruas
  de Lisboa (no remo, no rio): **contrarrelógio** (~8 min), **plana** (~22 min),
  **montanha** com chegada em alto (~22 min; no remo, uma etapa **de fundo** de
  ~30 min). O mapa abre-se todo, como nos desafios.
- **O pelotão**: trepadores (leves, bons a subir), roladores (pesados, bons no
  plano), um sprinter (arranca nas metas volantes e nos últimos 300 m) e
  completos, feitos à tua medida vezes a dificuldade. Cada um tem **dias bons e
  dias maus** (anunciados na partida). Na bicicleta andam em **pelotão**: quem vai
  na roda poupa, e tu também ganhas o vácuo se fores na roda deles.
- **Cada etapa** é num dia diferente: 10 s de contagem e a partida com todos. Na
  plana e na montanha há metas volantes e prémios de montanha (o contrarrelógio
  não tem). Quem passa primeiro em cada um aparece nas mensagens. A etapa acaba
  quando chegas à meta; quem ainda não chegou acaba depois. Se saíres antes da
  meta, a etapa não conta e podes repeti-la.
- **Classificações**: a **🟡 geral** por tempo (só conta quem acabou todas as
  etapas), com bonificações — 10, 6 e 4 s aos três primeiros de cada etapa (não
  no contrarrelógio) e 3, 2 e 1 s nas metas volantes; a **⛰ montanha** pelos pontos
  dos prémios de montanha; os **⚡ pontos** pelas metas volantes e pelas chegadas.
  Os tabuleiros mostram a geral, a montanha, os pontos, o resultado de cada
  etapa e o pelotão. Vestir uma camisola, ou perdê-la, aparece nas mensagens.
- **XP**: cada etapa dá o XP dos desafios contra bots; acabar a Volta dá +50 XP e
  ganhar a geral +100 (fora do limite diário).
- **O 🗓 Treinador** põe as etapas no plano como provas, com abertura na véspera e
  recuperação entre elas (ver «Treinador»).
- **Abandonar a Volta** fecha-a; as Voltas acabadas ou abandonadas ficam no
  histórico (lugar na geral, camisolas, quem ganhou).

### A corrida em direto

- **O painel** mostra o teu lugar, a diferença para o da frente da corrida, com
  quem vais no grupo e a que distância vão os outros grupos, a **geral virtual**
  (quem vestia a amarela se a etapa acabasse agora) e a que distância está o
  próximo prémio de montanha e a próxima meta volante (e quem já lá passou). Por
  baixo, os três primeiros, tu e os teus vizinhos, e quem leva camisola.
- **Camisolas na estrada**: quem lidera parte vestido de 🟡 amarelo, de ⚡ verde
  (pontos) ou de ⛰ vermelho (montanha) — os bots e tu. Cada um leva só uma: a
  seguinte passa ao segundo dessa classificação.
- **Tática**: os trepadores **atacam** nos prémios de montanha (e pagam um pouco a
  seguir), o sprinter guarda-se na roda até aos últimos 300 m e, nas etapas planas
  e de fundo, quem está mais atrás na geral tenta uma **fuga**. Os ataques e as
  fugas aparecem nas mensagens.
- **Pódio**: no fim de cada etapa, os três primeiros, a geral e quem veste cada
  camisola.

A Volta em curso e o histórico guardam-se em `~/ErgQuest/volta.json`.

## Estatísticas (📊)

No ecrã inicial e na barra da volta. Por desporto: o nível e o XP até ao seguinte,
os totais (sessões, km, horas, subida, TSS) dos últimos 7 e 28 dias e de sempre, a
mais longa, e os **km por semana** das últimas 12 semanas. E ainda: a **capacidade
aeróbia** (a melhor avaliação válida, a última e a tendência), as **entregas e
trabalhos** por tipo (com a média de estrelas e os abandonos), os **serviços**
(táxis, recados, ladrões apanhados ou que fugiram, vidas salvas), os **desafios
contra bots** (vitórias e pódios por tipo), os **recordes** (segmentos, voltas
recorde dos recintos, corridas contra NPCs), a **categoria** de cada desporto (e o
que falta para a seguinte) e a **Robustez** do ginásio.

## Conquistas, missões e zonas (🏅)

No ecrã inicial e na barra da volta (🏅). Tudo se conta a partir das atividades
gravadas; o XP chega no fim da volta, ao desporto dessa volta, e vê-se no
resultado («🏅 Conquistas desta volta»).

- **🎯 Missões** — 3 por dia e 3 por semana, sorteadas pela data (as mesmas o dia
  todo; as da semana mudam à segunda-feira) e à medida dos desportos que fizeste
  nos últimos 28 dias e do teu nível: pedalar, correr ou remar *n* km, subir *n* m,
  minutos de exercício, entregas (e de ★★★★★), táxis e recados, ganhar desafios
  contra bots, bater recordes em segmentos, treinar em *n* dias, fazer 2 desportos,
  passar por 3 zonas, e (na semana) apanhar um ladrão ou salvar uma vida. O dia não
  repete o que a semana já pede. **+30 XP** cada uma do dia e **+120 XP** cada uma
  da semana; a meio da volta aparece «✅ Missão cumprida» quando chegas lá.
- **🏅 Medalhas** — 23 conquistas com bronze, prata e ouro: Estafeta (entregas),
  Cinco estrelas, Taxista, Moço de recados, Mão da lei (ladrões), Nadador-salvador
  (vidas), Rolante / Fundista / Remador do Tejo (km de cada desporto), Trepador
  (subida), Volta longa, Rei dos bots, Sem medo (vitórias contra bots difíceis),
  Caçador de recordes, Brick, Ginásio, Regularidade (semanas seguidas com 3 ou mais
  sessões), Madrugador (antes das 7 h), Explorador (zonas visitadas) e Pulmão de
  aço (VO2máx estimado), Turno cumprido, Da casa (clientes habituais) e Contador de
  histórias. Cada escalão dá XP uma vez: **+25** (bronze), **+60**
  (prata), **+150** (ouro).
- **🗺 Zonas** — cada zona do mapa (9 de terra, 7 do rio) conquista-se com
  entregas e serviços feitos lá dentro e quilómetros lá dentro (terra: 10 e 25 km;
  rio: 6 e 12 km). Uma zona conquistada dá **+100 XP**, uma vez.

| Ficheiro | O que guarda |
| :-- | :-- |
| `conquistas.json` | quando cada medalha, missão e zona foi ganha (para não dar o XP duas vezes) |

## Datas especiais (📅)

Há dias em que **o XP vem a dobrar ou a triplicar** e as gorjetas a dobrar. Conta
o dia em que a volta começa. O ecrã inicial avisa («🎅 Hoje é Natal: XP ×3 ·
gorjetas ×2»), o telemóvel mostra o selo, e o resultado diz quanto XP veio do dia.
Todo o XP da volta é multiplicado (entregas, serviços, distância, missões,
medalhas e zonas). Só a gorjeta é que tem o seu próprio multiplicador.

| Dias | XP | Gorjetas |
| :-- | :-: | :-: |
| 🎄 24/12 Consoada · 🎅 25/12 Natal · 🎆 31/12 Passagem de Ano · 🥂 1/1 Ano Novo | ×3 | ×2 |
| Feriados nacionais do país da cidade (Portugal: os 13 — Sexta-feira Santa, Páscoa, 25 de Abril, 1.º de Maio, Corpo de Deus, 10 de Junho, 15 de Agosto, 5 de Outubro, 1 de Novembro, 1 e 8 de Dezembro…) | ×2 | ×2 |
| Datas festivas: Dia de Reis, Dia dos Namorados, Carnaval, Dia Mundial da Bicicleta (3/6), Santo António (13/6), Halloween, São Martinho | ×2 | ×2 |
| **Dias surpresa**: cerca de 20 por ano, sorteados pela data (o mesmo para toda a gente). Só se sabem no próprio dia | ×2 | ×2 |

A Páscoa, a Sexta-feira Santa, o Carnaval e o Corpo de Deus mudam todos os anos e
são calculados. Os feriados do Reino Unido e dos Estados Unidos já estão prontos
para quando houver Londres e Nova Iorque.

Nesses dias há também o **desafio do dia** nas 🏅 Conquistas: «faz 5 entregas ou
serviços hoje», por **+50 XP**, também multiplicado. Em 🏅 → Missões estão as
próximas datas especiais e a tua avaliação de estafeta.

## Testes com os aparelhos (🧪)

Para os testes com o rolo, a banda, a Domyos, a passadeira e os comandos. No ecrã
inicial, **🧪 Testes**:

- **A lista** — os passos por aparelho, pela ordem certa, cada um com *como se
  faz* e *o que deve acontecer*. Os marcados com 📊 verificam-se sozinhos pelos
  dados do diagnóstico (o rolo manda dados sem falhas, recebe o declive, chega aos
  alvos do ERG em menos de 10 s; a banda manda os intervalos RR e aguenta 10
  minutos sem falhas; a Domyos conta as remadas e os watts sobem com o nível…). Os
  outros — o que sentes e o que o aparelho mostra — confirmas tu, com uma nota
  (por exemplo os watts do jogo e os do ecrã da Domyos). Estados: *feito*, *falta
  confirmares* (os dados dizem que sim), *falhou* e *por fazer*. Um resultado mau
  depois de um bom não apaga o bom (fica no histórico do passo).
- **O diagnóstico** — nas opções (⚙ → Aparelhos → **Diagnóstico**) cada volta com
  aparelhos grava sozinha; ou **⏺ Gravar agora** a qualquer momento (também com o
  banco de testes). Grava as mensagens de cada aparelho, o que o jogo lhes pede
  (ERG, declive, nível — e os bytes enviados), um segundo de cada vez o que o jogo
  fez com as leituras, e no fim um **relatório**: notificações por segundo e
  falhas de cada aparelho, comandos aceites ou recusados, o tempo do rolo a chegar
  a cada alvo do ERG e o erro depois, os watts e as remadas em cada nível da
  Domyos, a FC e os intervalos RR, as mensagens que não se perceberam.
- **⬇ .zip** — cada gravação dá um .zip pronto a enviar; **⬇ Tudo num .zip** junta
  a lista (com as notas) e as últimas gravações. No .zip os endereços Bluetooth e os
  números ANT+ passam a «aparelho-1», «aparelho-2»…, o sufixo de série do nome do
  aparelho sai, e as páginas ANT+ de identificação (fabricante, modelo, número de
  série) não vão.

| Ficheiro | O que guarda |
| :-- | :-- |
| `diagnostico/AAAAMMDD-HHMMSS/` | `eventos.log`, `aparelhos.json`, `notificacoes.csv`, `leituras.csv`, `comandos.csv`, `jogo.csv`, `relatorio.txt` e `relatorio.json` |
| `diagnostico/diagnostico-AAAAMMDD-HHMMSS.zip` | a mesma gravação, sem identificações, para enviar |
| `testes.json` | o estado da lista: o que passou, o que confirmaste e as notas |

## Online: quem está perto, conversas e desafios (⚔)

> **Para mais tarde.** O jogo fica, por agora, offline (desafios contra bots). O
> código do servidor online está feito e testado e fica para quando houver um único
> servidor para tudo.


O jogo corre sempre no teu computador; o **servidor online** só junta os atletas.
Corre-o num computador da tua rede (ou num servidor) com **`servidor-online.bat`**
(ou `py -m ergquest.server [--port 8790] [--pasta PASTA]`; guarda tudo em
`~/ErgQuest-servidor/hub.json`). No jogo: **⚔ Desafios → 🔌 Ligação**, escreve o
endereço (por exemplo `192.168.1.20`, a porta 8790 é a de omissão) e o teu nome.

- **👥 Perto de ti (1 km)** — no painel da direita, durante a volta: quem está na
  mesma cidade a menos de 1 km, com o desporto, o nível, a distância, se está numa
  missão ou num desafio, e se está **aberto ou fechado a desafios (⚔) e a
  conversas (💬)** (apagado = fechado). Clica no nome: **⚔ Desafiar** (só no mesmo
  desporto e se estiver aberto) ou **💬 Conversar**. Os outros atletas aparecem no
  mundo com 🌐 no nome.
- **Conversas** — uma janela no canto; a conversa fica guardada no servidor para os
  dois e no teu computador (`conversas.json`). Só se fala com quem está aberto a
  conversas (e com as tuas abertas). Abrir/fechar a desafios e a conversas é no
  separador 🔌 Ligação, e vê-se na lista dos outros.
- **Desafios** — sempre **marcados**, a começar pelo menos **2 minutos** depois:
  - **ao momento**: só com quem está perto (mesma cidade, 1 km), no mesmo desporto,
    a começar nos próximos 15 min;
  - **agendados**: com qualquer atleta do jogo, de qualquer cidade e nível (procura
    pelo nome), até 30 dias antes;
  - **1 contra 1** ou **em grupo** (até 12; convidas, e se for **aberto** qualquer
    atleta da cidade pode entrar, no separador 🌐 Abertos);
  - há **sempre um vencedor** (se só um aparece, ganha esse).
- **Tipos**:
  - **Crit** — N voltas (1–50) a um recinto da cidade (crits, velódromos, pistas) ou
    a um **crit teu**: em 🔁 Os meus crits escolhes um sítio e o comprimento da volta
    e o jogo fecha um circuito em ruas reais ali perto (sempre o mesmo), que fica
    guardado (`crits.json`) para os próximos desafios. Ganha quem acabar primeiro.
  - **Sprint** — da partida a um ponto do mapa: ganha quem chegar primeiro e o
    desafio oficial acaba aí; quem perde pode continuar até ao fim e o tempo fica
    guardado na classificação («depois do fim»), para análise.
  - **Entrega mais rápida** — o jogo escolhe uma loja (restaurante, loja, doca)
    perto da partida e a morada. O primeiro a chegar à loja fica com o pedido e tem
    de o entregar com **4,6 ou mais** de avaliação (a avaliação de 1 a 5 da entrega:
    pontualidade, temperatura, carga, suavidade); se ficar abaixo, ganha o seguinte
    que chegou à loja.
- **Na partida** — o aviso «⚔ Sprint com … começa daqui a 1:20 · Entrar» aparece
  nos 10 minutos antes (ou em 📅 Os meus → Ir para a partida). Entrar termina e grava
  a volta em curso e leva-te à partida, parado até à hora (contagem nos últimos
  10 s). **No desafio o mapa abre-se todo** (quem é desafiado pode não ter lá
  chegado), não há pedidos, pausa nem troca, e terminar a volta conta como
  desistência. A caixa ⚔ no painel mostra o tempo, as voltas, o destino e, no fim,
  a classificação. No modo teclado o tempo fica marcado com ⌨.
- **XP** — o vencedor recebe 100 XP (mais 20 por cada adversário além do primeiro,
  até 200) e quem vai até ao fim recebe 20, na modalidade do desafio, e conta para
  abrir mapas. Mas **só 200 XP de desafios contam por dia**: os mapas abrem-se
  sobretudo a jogar (entregas, serviços, treinos), e só com desafios levaria muito
  tempo.
- **Histórico** — 🏁 Histórico guarda cada desafio: a classificação (tempos,
  avaliações, quem desistiu, quem acabou depois do fim), os eventos (voltas,
  chegadas, recolha, entrega) e os teus dados (distância, minutos, subida, potência
  média, TSS, voltas, a atividade gravada). Fica também no teu computador
  (`desafios.json`).

## O mundo

- Ruas: o grafo de Lisboa (`data/lisboa-metro.json.gz`), com a altitude de cada
  rua a seguir o perfil medido e a acertar nas interseções. Dentro da cidade de
  Lisboa as cotas vêm do chão e não dos telhados (`tools/regrade_city.py`): a
  Baixa pombalina é plana (Rua Augusta ≈ 2 %) e as calçadas continuam íngremes
  (Lavra ≈ 17 %, Bica ≈ 14 %, Glória ≈ 12 %). Os recordes dos segmentos feitos
  antes desta correção foram feitos com rampas diferentes nalgumas ruas.
- Relevo: `data/lisboa-terreno.bin.gz`, grelha de 60 m feita a partir do
  Copernicus DEM 30 m (`tools/build_terrain.py`). Debaixo das ruas o terreno é
  rebaixado para não as tapar.
- Edifícios e árvores são gerados ao longo das ruas: nas zonas densas (Baixa,
  Avenidas) quarteirões contínuos de 3 a 7 pisos com fachadas de cores lisboetas e
  telhados de telha; nas vilas casas baixas soltas; no campo árvores. São sempre
  os mesmos para a mesma rua.
- Gráficos: three.js (MIT), incluído em `ergquest/play/static/`. As fotografias de
  materiais e folhas (`static/tex/`) são do Poly Haven (CC0) e do ez-tree (MIT); ver
  `data/LICENCA.md`.
