# Jogar — o mundo 3D

## Arrancar

- Windows: duplo clique em **`jogar.bat`** (usa o `.venv` se existir).
  Sem aparelhos: **`jogar-simulado.bat`**. Para experimentar tudo (todas as zonas,
  velódromos, crits e pistas abertos, seja qual for o nível): **`jogar-tudo-aberto.bat`**.
- Linha de comandos: `py -m ergquest.play [--sim] [--tudo-aberto] [--port 8788] [--casa PASTA] [--sem-browser]`.

Abre `http://127.0.0.1:8788/` no browser. Tudo corre no computador: o servidor
só aceita ligações locais.

## Ecrã inicial

- **Modalidade**: 🚴 Ciclismo, 🏃 Corrida ou 🚣 Remo. Cada uma tem o seu nível,
  as suas zonas abertas e os seus pedidos.
- **Nível e XP** de ciclismo e a próxima zona que abre.
- **Aparelhos**: o que está ligado (potência, FC, rolo). O botão "Aparelhos" abre
  o banco de testes, onde se procuram e ligam o rolo, a banda e os pedais (Bluetooth
  ou ANT+). A potência vem dos pedais quando os há; senão, do rolo.
- **Partida**: sítios de Lisboa para o mundo aberto, ou um **recinto** (velódromo,
  crit coberto, crit de rua, pista de atletismo — ver abaixo). Os que ficam em zonas
  ainda fechadas aparecem bloqueados, com o nível em que abrem.
- **Modo**: *aparelhos* (a potência real move o ciclista e o rolo recebe o declive)
  ou *teclado* (potência virtual, para experimentar).
- **Dificuldade**: a parte do declive real que o rolo sente (como no Zwift).

## Opções (⚙)

No ecrã inicial (**⚙ Opções**) ou durante a volta (botão ⚙ ou tecla **O**). As
mudanças só ficam com **Guardar**; **Repor este separador** volta aos valores por
omissão. Ficam em `~/ErgQuest/opcoes.json` (só o que mudaste).

| Separador | O quê |
| :--- | :--- |
| **Perfil** | peso, FTP de bicicleta, ritmo de limiar a correr (`4:45`), FTP no remo, FC de limiar — o mesmo perfil dos treinos (`atleta.json`); conta a partir da volta seguinte |
| **Jogo** | dificuldade proposta ao começar, câmara (perto / normal / longe), duração dos avisos, largura do mapa, a que distância aparecem os cartões do cruzamento, passo da potência no modo teclado |
| **Aparelhos** | de quanto em quanto tempo e a partir de que mudança o rolo recebe o declive; velocidade inicial da passadeira manual; inclinação máxima da tua passadeira (o jogo nunca sugere mais) |
| **Teclas** | todas as teclas do jogo: carrega no botão e depois na tecla nova (Esc cancela); uma tecla não pode servir duas ações |
| **Comando** | o que faz cada botão dos comandos da Zwift (Click, Play, Ride): virar, meia-volta, GPS, pausa, mais/menos, escolher e aceitar pedidos, ou nada |
| **Ligações** | enviar as atividades para o intervals.icu, Strava, TrainingPeaks e Garmin Connect — **desligados** e ainda bloqueados: o envio chega numa próxima versão |

## Durante a volta

| Tecla | O quê |
| :--- | :--- |
| ← ↑ → | volta livre: escolher o caminho no próximo cruzamento (quando quiseres) |
| ↓ | volta livre: meia-volta já |
| G | GPS: desligar (passa a volta livre) / voltar a seguir a missão |
| + / − | bicicleta com rolo: mudança mais dura / mais leve · modo teclado: potência · passadeira manual: velocidade · Domyos: nível |
| 1 · 2 · 3 | aceitar o pedido com esse número |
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

## Corrida

- **Velocidade**: vem da passadeira (ou do footpod). Se não houver nenhuma
  ligada (ou no modo teclado), o jogo liga a **passadeira manual**: indicas no
  jogo a velocidade e a inclinação que puseste na tua passadeira (+/− para
  ±0,5 km/h, [ e ] para ±0,5 %, ou os botões em baixo).
- **Rampas**: se a rua sobe mais do que a inclinação da passadeira, no mundo
  vais mais devagar, e a descer vais mais depressa. É o mesmo esforço pelo custo
  de correr em rampa (Minetti). O jogo sugere a inclinação a pôr na passadeira:
  o declive da rua vezes a dificuldade, de 0 a 15 %.
- **No ecrã**: ritmo /km, velocidade, declive, FC, passos/min, passadeira (km/h e
  %), distância, tempo e subida.
- Corre-se pelas ruas, escadinhas e caminhos pedonais (a rede da corrida).
- **Caminho**: como na bicicleta, ← ↑ → escolhem o próximo cruzamento e ↓ dá
  meia-volta (volta livre); com GPS segue-se a rota (G desliga-o).
- **Pedidos**: 💊 entregas expresso de farmácias e floristas, a 0,4–3 km.
- O `.fit` é de corrida em passadeira, com a posição no mundo. O XP vai para a
  corrida (rTSS com o teu ritmo de limiar).

## Remo

- **Partida**: numa doca ou num cais do Tejo (Cais do Sodré, Terreiro do Paço,
  Santa Apolónia, Alcântara, Belém, Algés, Paço de Arcos, Cacilhas, Parque das
  Nações, Montijo). As docas abrem com as zonas do rio do nível de remo.
- **Velocidade**: os watts do remo movem o barco (P = 2,8·v³, como no
  Concept2), com a inércia do barco. No rio não há declive.
- Rema-se pelas faixas de remo, marcadas com uma linha de boias, e nos cruzamentos
  das faixas escolhe-se com as setas.
- **No ecrã**: watts, ritmo /500 m, remadas/min, FC, suavidade, km/h, distância,
  tempo e TSS.
- **Pedidos**: ⚓ carga entre docas, a 0,8–4 km. Conta também a **suavidade**
  das remadas (a consistência da potência).
- O `.fit` é de remo indoor, com a posição no rio. O XP vai para o remo.

## Entregas (o telemóvel)

À esquerda, por baixo dos dados, está o **telemóvel de pedidos**.

- **Ofertas**: até 3 pedidos de estabelecimentos perto de ti. 🍲 é comida de um
  restaurante e 📦 uma encomenda de uma loja. Cada pedido mostra a recolha → a
  entrega, os km até à recolha mais os km da entrega, a subida e o prazo.
- **Onde**: os estabelecimentos têm nomes inventados, mas estão sempre no mesmo
  restaurante ou café real do mapa. Cada bairro (1,5 km) tem os seus. Começa-se com
  um de cada tipo por bairro e abrem mais a cada 5 entregas desse tipo e a cada 10
  níveis. As moradas de entrega ficam a 1–4 km, em ruas de zonas abertas.
- **Prazo pessoal**: é o tempo que **tu** levas a fazer o caminho todo, com as
  rampas reais, à intensidade do teu nível (65 % do limiar no nível 1, a subir até
  85 %), mais uma margem que encolhe com o nível.
- **Aceitar** (botão ou tecla 1–3): o GPS leva-te à recolha (coluna laranja no
  mundo e ponto laranja no mapa). Ao chegar recolhes, e o GPS passa para a entrega
  (coluna verde).
- **Comida**: arrefece desde a recolha, e o termómetro está no telemóvel.
  **Encomendas**: o peso vai na bicicleta e nota-se nas subidas.
- **Estrelas** (1–5): a pontualidade, mais a temperatura na comida ou o estado da
  encomenda. Cada estrela dá XP no fim da volta.
- **Pausa** (P): o prazo para e a comida arrefece só a 25 %.
- **Abandonar** desce a reputação. Terminar a volta com uma missão por acabar
  conta como abandono.
- Sem missão em curso, aparecem ofertas novas quando te afastas 1,2 km ou quando
  carregas em "Procurar pedidos".
- O jogador (`~/ErgQuest/jogador.json`) guarda o XP, as entregas feitas por tipo,
  as últimas estrelas e os abandonos.

**Sempre dentro da área do nível.** A recolha, a entrega e todas as ruas dos dois
caminhos (até à recolha e da recolha à entrega) ficam em zonas abertas para a tua
modalidade, sem pontes nem travessias ainda fechadas. Um pedido que não cumpra
isto não aparece. O mesmo vale para os destinos do GPS: um sítio numa zona fechada
é recusado.

## O mundo

- Ruas: o grafo de Lisboa (`data/lisboa-metro.json.gz`), com a altitude de cada
  rua a seguir o perfil medido e a acertar nas interseções.
- Relevo: `data/lisboa-terreno.bin.gz`, grelha de 60 m feita a partir do
  Copernicus DEM 30 m (`tools/build_terrain.py`). Debaixo das ruas o terreno é
  rebaixado para não as tapar.
- Edifícios e árvores são gerados ao longo das ruas: nas zonas densas (Baixa,
  Avenidas) quarteirões contínuos de 3 a 7 pisos com fachadas de cores lisboetas e
  telhados de telha; nas vilas casas baixas soltas; no campo árvores. São sempre
  os mesmos para a mesma rua.
- Gráficos: three.js (MIT), incluído em `ergquest/play/static/`.
