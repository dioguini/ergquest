# Jogar — o mundo 3D

## Arrancar

- Windows: duplo clique em **`jogar.bat`** (usa o `.venv` se existir).
  Sem aparelhos: **`jogar-simulado.bat`**.
- Linha de comandos: `py -m ergquest.play [--sim] [--port 8788] [--casa PASTA] [--sem-browser]`.

Abre `http://127.0.0.1:8788/` no browser. Tudo corre no computador: o servidor
só aceita ligações locais.

## Ecrã inicial

- **Nível e XP** de ciclismo e a próxima zona que abre.
- **Aparelhos**: o que está ligado (potência, FC, rolo). O botão "Aparelhos" abre
  o banco de testes, onde se procuram e ligam o rolo, a banda e os pedais (Bluetooth
  ou ANT+). A potência vem dos pedais quando os há; senão, do rolo.
- **Partida**: sítios de Lisboa (os que ficam em zonas ainda fechadas aparecem
  bloqueados, com o nível em que abrem).
- **Modo**: *aparelhos* (a potência real move o ciclista e o rolo recebe o declive)
  ou *teclado* (potência virtual, para experimentar).
- **Dificuldade**: a parte do declive real que o rolo sente (como no Zwift).

## Durante a volta

| Tecla | O quê |
| :--- | :--- |
| ← ↑ → | escolher o caminho no próximo cruzamento |
| ↓ | meia-volta já |
| + / − (ou W / S) | potência virtual (modo teclado) |
| 1 · 2 · 3 | aceitar o pedido com esse número |
| P | pausa / continuar |

- **HUD**: watts, velocidade, declive, FC, cadência, declive no rolo, distância,
  tempo, subida acumulada.
- **Mapa** (rodado para a frente) e **altitude dos próximos 2 km**.
- **GPS**: escolher um destino; o caminho mais rápido aparece a azul no chão e no
  mapa. Fora da rota ou depois de uma meia-volta, recalcula.
- O rolo recebe o declive no máximo a cada 2 s e só quando muda ≥ 0,3 %.
- **Terminar e gravar**: escreve o `.fit` em `~/ErgQuest/atividades/` (com posição
  GPS, altitude, declive e dados dos pedais) e soma o XP ao jogador
  (`~/ErgQuest/jogador.json`).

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
