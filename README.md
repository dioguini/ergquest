# ErgQuest

**Um mundo virtual *endless* que mistura treino e jogo indoor por ERG.**
Lisboa (e, mais tarde, Londres e Nova Iorque) com a geografia e a altimetria
reais. Por agora o foco é o jogo offline, só em Lisboa. O mesmo atleta pode:

- **Treinar**: cumprir um treino estruturado com ERG ligado ou desligado, na
  estrada virtual (escolhendo os caminhos) ou só no ecrã.
- **Jogar**: entregar comida, ajudar a polícia, fazer passeios de barco,
  aceitar recados de NPCs ou conduzir um táxi de riquexó. Dá XP e estrelas
  e desbloqueia restaurantes, esquadras e operadores fluviais.

Seja qual for a intenção, há um **efeito colateral na vida real**: a carga
entra na forma, na fadiga e no fitness (CTL/ATL/TSB).

| Documento | Conteúdo |
| :--- | :--- |
| [docs/CONCEITO.md](docs/CONCEITO.md) | O conceito original. |
| [docs/INTERPRETACAO.md](docs/INTERPRETACAO.md) | Leitura crítica: a tese, as tensões do conceito e como as resolvemos, decisões em aberto. |
| [docs/ARQUITETURA.md](docs/ARQUITETURA.md) | Cliente/servidor, rede, dados e componentes. |
| [docs/JOGO.md](docs/JOGO.md) | Como se joga: mundo aberto, uma atividade e um `.fit` por modalidade, formas de começar, rotas, recintos, modo sem ERG, comandos. |
| [docs/MUNDO.md](docs/MUNDO.md) | O mundo: mapa de terra (ciclismo e corrida) e mapa do rio (remo), níveis por modalidade, aparelhos e troca de desporto, pontes, serras, limites. |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Fases F0–F6 (foco atual: jogo offline, só Lisboa). |

## Experimentar

Python ≥ 3.11, sem dependências.

```bash
python -m ergquest.demo                          # uma manhã de trabalho em Lisboa, sem hardware
python -m unittest discover -s tests -t .        # testes
python tools/build_metro.py                      # refaz o mapa da Área Metropolitana (precisa de rede)
python tools/build_city.py                       # refaz a cidade: edifícios, uso do solo e árvores (precisa de rede)
python tools/regrade_city.py                     # cotas das ruas de Lisboa a partir do chão (depois dos dois de cima)
python tools/build_vida.py                       # refaz as linhas de elétrico, ascensores e cacilheiros (precisa de rede)
```

A demo mostra um dia na Área Metropolitana de Lisboa (`data/lisboa-metro.json.gz`).
A Ana tem ciclismo 9, corrida 4 e remo 1, e tem rolo, passadeira e banda
cardíaca, mas não tem remo:
1. **Treino** 3 × 6′ ao limiar, com ERG desligado e no mundo.
2. **Jogo**: uma entrega de comida de bicicleta.
3. **Troca** para a corrida: o jogo verifica a passadeira e o mapa passa a ter
   as zonas da corrida. Tenta remar e não pode, porque não tem remo. Faz um
   recado a pé.
4. **Jogo**: um riquexó com dois passageiros até ao Castelo.
5. **Efeito colateral**: a forma real é uma só; o XP vai para cada modalidade.
6. **Livre**: chega ao limite da zona Oeste e o GPS leva-a de volta.
7. **Experiente**: o Rui (ciclismo 20, remo 14) atravessa a ponte e o rio.

## Jogar (Windows)

**Instalador:** `ErgQuest-Setup.exe` na release
[instalador](https://github.com/dioguini/ergquest/releases/tag/instalador) — sem Python
nem PyCharm; ver [docs/INSTALAR.md](docs/INSTALAR.md). A partir do código: duplo clique em **`jogar.bat`** (ou `py -m ergquest.play`). Abre o jogo no browser,
para bicicleta, corrida (passadeira) ou remo (no Tejo):
Lisboa em 3D, com o relevo real, as ruas do mapa e quarteirões gerados ao longo das
ruas. No ecrã inicial liga-se os aparelhos ("Aparelhos"), escolhe-se a partida e a
dificuldade do declive no rolo, e pedala-se: o rolo sente as subidas, as setas
escolhem o caminho nos cruzamentos (↓ dá meia-volta), o GPS leva a um destino, e
no telemóvel aceitam-se entregas (recolher num restaurante, entregar a tempo e com
a comida quente). Também há recintos fechados: velódromos, crits cobertos e de rua
e pistas de atletismo, com as voltas contadas. "Terminar e gravar" escreve o `.fit` e dá o XP.
Para experimentar tudo sem esperar pelo nível: `jogar-tudo-aberto.bat`. Sem aparelhos: `jogar-simulado.bat`
ou o modo **teclado** (a potência sobe e desce com + e −). Para jogar com outros
atletas (quem está perto, conversas e desafios: crit, sprint, entrega mais rápida),
um computador da rede corre `servidor-online.bat` e cada jogo liga-se em
**⚔ Desafios → Ligação**. Ver [docs/JOGAR.md](docs/JOGAR.md).

## Banco de testes de aparelhos (Windows)

Para ligar e testar os aparelhos reais (rolo, banda cardíaca, remo) sem o jogo:
duplo clique em **`bancada.bat`**. Abre uma página no browser com:
- procura e ligação Bluetooth;
- dados em direto;
- ERG e declive do rolo;
- gravação de capturas para protocolos próprios;
- passadeira manual;
- verificação por modalidade.

O guia completo está em [docs/BANCADA.md](docs/BANCADA.md). Para experimentar sem
aparelhos, usa `bancada-simulada.bat` (ou `python -m ergquest.bench --sim`).

## O que já existe

| Módulo | O quê |
| :--- | :--- |
| `ergquest/play/` | O jogo: servidor local + página 3D (three.js) — terreno, ruas, edifícios, ciclista, HUD, minimapa, altimetria, GPS, rolo por declive, `.fit` e XP. |
| `ergquest/shared/physics.py`, `load.py` | Física da bicicleta e carga (NP, TSS, rTSS, PMC). |
| `ergquest/shared/movement.py` | Esforço → movimento em bicicleta, corrida e remo, com veículos (riquexó, bote-táxi) e carga. |
| `ergquest/training/` | Treinos por blocos (construtor, repetições, rampas, `.zwo/.mrc/.erg`), ERG e modo manual em cada aparelho do atleta, ERG por resistência na Domyos 500B, fórmulas da Concept2, métricas e layouts do ecrã de treino. Ver [docs/TREINO.md](docs/TREINO.md). |
| `ergquest/training/coach.py` | O treinador: plano semanal periodizado (base, construção, pico, afinação, prova, 3 + 1), meta de TSS pela fitness, sessões-chave, longa, jogo livre em Z2 e ginásio; ajuste diário à carga real (fim de semana a jogar, forma em sobrecarga, semana acima da meta); treinos da biblioteca ou gerados. |
| `ergquest/training/thresholds.py` | Limiares automáticos: curva de potência (5 s a 60 min) e ritmo, estimativa de FTP (bicicleta e remo), ritmo de limiar e FC de limiar a partir das atividades medidas, sugestões «atualizar?» só para cima, e os testes no jogo (rampa, 20 minutos, 30 minutos a correr). |
| `ergquest/play/cidade.py` | A cidade real à volta do atleta (de `data/lisboa-cidade.bin.gz`, feito por `tools/build_city.py` a partir do Overture Maps): edifícios com planta e altura, uso do solo numa grelha de 8 m, árvores, a cidade ao longe em caixas de 50 m, e os marcos (Ponte 25 de Abril, Cristo Rei, Torre de Belém, Padrão, Arco da Rua Augusta, Santa Justa). |
| `ergquest/play/guia.py` | A primeira vez a jogar: as boas-vindas (desporto, perfil ou estimativa, aparelhos) e a volta guiada até à primeira entrega, com os passos que avançam com o que o atleta faz. |
| `ergquest/game/esforco.py` | As zonas de treino dos pedidos (Z2–Z6): intensidade, duração, prazo e tempo passado na zona, por desporto. |
| `ergquest/play/ambiente.py` | Vento, piso molhado e corrente do Tejo (maré aproximada) na física, e o XP a mais com mau tempo. |
| `ergquest/play/turnos.py` | Turnos de estafeta de 30, 60 e 90 min: a zona de cada pedido, a volta à calma e o resumo (`turnos.json`). |
| `ergquest/play/clientes.py` | Clientes habituais e histórias em capítulos, um por dia (`clientes.json`). |
| `ergquest/play/tempo.py` | O tempo real em Lisboa (Open-Meteo, com cache de 10 min) traduzido para o céu do jogo: nuvens, céu cinzento, chuva, chão molhado, nevoeiro e vento. |
| `ergquest/play/static/transito.js` | O trânsito e as faixas: carros que circulam pela direita, dão 1,5 m aos atletas, esperam atrás e param nos cruzamentos; os atletas sempre à direita, a desviar-se uns dos outros e dos carros; a cadência da animação (aparelhos ou ritmo normal). Sem three.js: testa-se em Node (`tests/transito_sim.mjs`). |
| `ergquest/play/static/vida.js` | A vida na cidade: elétricos (28E, 12E, 15E, 18E, 24E, 25E e Metro Sul do Tejo), ascensores e cacilheiros nas linhas reais, com paragens e fim de linha, que param antes dos atletas; gente a pé nos passeios, que atravessa quando não vem ninguém. Sem three.js: testa-se em Node (`tests/vida_check.mjs`). As linhas vêm de `data/lisboa-vida.json.gz`, feito por `tools/build_vida.py` a partir do Overture Maps. |
| `ergquest/play/static/veiculos.js` | Os modelos 3D dos elétricos (remodelado com vara, articulado, metro), do ascensor e do cacilheiro, e os carris com a catenária. |
| `ergquest/play/static/pose.js` | As poses dos atletas: pés nos pedais e mãos no guiador (cinemática inversa), a passada da corrida, a remada no banco deslizante, os passageiros sentados. Sem three.js. |
| `ergquest/play/static/som.js` | O som, todo sintetizado (Web Audio): ambiente (cidade, rio, chuva, pássaros, gaivotas, grilos, sinos), atleta (vento, pneus por tipo de chão, corrente, roda livre, mudanças, passos, remadas), trânsito (motor e pneus com posição e Doppler) e avisos. As regras testam-se em Node (`tests/som_check.mjs`). |
| `ergquest/play/static/imagem.js` | A imagem do estilo Realista: luz em gama alta, oclusão ambiente, brilho e cores de filme (média e alta). |
| `ergquest/play/static/fachadas.js` | As fachadas: janelas com fundo e interior, cantarias, varandas, portas e montras, em pombalino, azulejo e moderno. |
| `ergquest/play/static/arvores.js` | As árvores: tronco, ramos e folhas a partir de fotografias, três níveis de detalhe e vento. |
| `ergquest/play/static/carros.js` | O modelo do carro (carroçaria, vidros, pormenores, rodas), de perto e de longe. |
| `ergquest/play/static/corpo.js` | Os corpos dos atletas e dos peões: a forma, a roupa e os ossos. |
| `ergquest/play/static/tex/` | Fotografias de materiais e folhas (Poly Haven, CC0; ez-tree, MIT). |
| `ergquest/play/static/graficos.js` | Os gráficos do mundo: os edifícios reais com fachadas e telhados, o chão da cidade ao nível das ruas, o solo por classes, as árvores e os marcos; estilos Realista (céu e sol, sombras, neblina, reflexos, materiais PBR, calçada, passeios, marcas na estrada, candeeiros, carros e árvores), Ilustrado e Retro (pixel); qualidade automática; hora do dia (ou o sol de Lisboa à hora do relógio); tempo (nuvens, chuva com chão molhado, nevoeiro, ou o tempo real em Lisboa); detalhe que baixa com a distância e a cidade ao longe. |
| `ergquest/play/racing.py` | Vácuo (física e declive no rolo), o pelotão dos NPCs (rodar na frente, seguir a roda, W′, ataques, sprint), corridas nos velódromos e crits por categoria de W/kg com classificação, e grupos em Z2 pela cidade. |
| `ergquest/play/segments.py` | Segmentos de Lisboa traçados no mapa (Avenida da Liberdade, marginal até Belém, Castelo, Graça, Estrela, rio…), tentativas pela sequência de ruas, recordes pessoais, fantasma e diferença ao segundo; um rival NPC por segmento, cada vez mais rápido; volta recorde e fantasma nos recintos. |
| `ergquest/play/rotas.py` | Rotas próprias, de um .gpx ou desenhadas no mapa. Um .gpx é posto em cima do mapa do nível (dentro, zona fechada, fora do mapa) e encaixado nas ruas pelo corredor e pelo sentido do traçado. Os pontos desenhados ligam-se pelo caminho mais curto nas ruas abertas. Só se guarda o que cabe nas zonas abertas (`rotas.json`), e qualquer rota sai em .gpx com altitude. Cada rota corre como um segmento, com o GPS a segui-la (só conta enquanto o GPS a segue); com um treino, repete-se até ele acabar, e o Treinador sugere a rota que enche a sessão. As rotas desenhadas editam-se (mover, inserir e tirar pontos, inverter) e qualquer rota se duplica; se o caminho muda, os tempos recomeçam. |
| `ergquest/play/terreno.py` | O terreno de uma rota: troços de subida, plano e descida pelo perfil, prémios de montanha (com categoria) e metas volantes, cada um com o seu tempo; o treino que segue o terreno (um alvo por troço, volta a volta, acertado pelo sítio na rota) e N× uma subida. |
| `ergquest/play/analise.py` | A análise do treino no terreno: cada subida por repetição (tempo, potência, W/kg, FC, % do limiar) contra o alvo, a vez anterior e o lugar na categoria (`analise.json`). |
| `ergquest/play/static/paredes.js` | Nada atravessa paredes: os edifícios reais chegam-se para fora das ruas ou abrem um arco, e a câmara não entra neles (testa-se em Node, `tests/paredes_check.mjs`). |
| `ergquest/play/ranking.py` | Rankings por categoria de W/kg (E–A, por desporto), offline: uma população fixa de 200 atletas da categoria por segmento, feita com a física do jogo, para dizer onde ficarias; aviso quando se sobe de categoria (`categorias.json`). |
| `ergquest/play/volta.py` | A Volta a Lisboa: 3–5 etapas (contrarrelógio, plana, montanha ou fundo) em dias diferentes contra o mesmo pelotão de 7 bots (trepadores, roladores, sprinter, completos, com dias bons e maus e vácuo entre eles), geral por tempo com bonificações, camisolas da montanha e dos pontos, corrida em direto (grupos, diferenças, geral virtual), camisolas na estrada, táticas e pódio, histórico (`volta.json`); o Treinador põe as etapas no plano. |
| `ergquest/training/setup.py` | ERG ligado/desligado × mundo/ecrã: o que o rolo recebe; sugestão de caminhos que encaixam nos blocos. |
| `ergquest/game/missions.py` | Telemóvel de pedidos por jogador, prazos pessoais, arrefecimento da comida, estrelas, pausa, abandono. |
| `ergquest/game/errands.py` | Recados ad-hoc de NPCs: plano antes de aceitar, paragens por ordem, prazo. |
| `ergquest/game/taxi.py` | Táxi (riquexó, bote-táxi): passageiros na física, cotação, conforto, segurança, licença. |
| `ergquest/game/rowing.py`, `chase.py` | Suavidade da remada; perseguição policial. |
| `ergquest/game/strength.py`, `progression.py`, `play/gym.py`, `play/npcs.py` | Robustez (buff do ginásio: gravar com a cinta de FC, registar à mão ou importar o `.fit`); NPCs com aparelhos simulados no mundo; XP e nível **por modalidade** (ciclismo, corrida, remo); desbloqueios de zonas, cidades e estabelecimentos. |
| `ergquest/game/session.py`, `challenges.py`, `cities.py` | Modos de sessão, trocas de desporto, desafios PvP, catálogo de cidades, crits e velódromos. |
| `ergquest/world/` | O mundo real: Área Metropolitana de Lisboa (OpenStreetMap + Copernicus) → grafo jogável com 9 zonas, pontes e travessias bloqueadas por nível, rede de remo com docas, estradas de ligação nas extremidades e duas serras; GPS pela física de cada atleta, limites, meia-volta e regresso; destinos nas duas margens para experientes; mapa interativo. |
| `ergquest/devices/` | Bluetooth (FTMS, FC, potência, passada) e ANT+ (FE-C, FC, potência, passada): leitura, ERG e declive; o que cada desporto exige; verificação na troca de desporto; adaptadores para aparelhos sem FTMS (remo Domyos, passadeira manual), com os dados estimados fora dos rankings; pedais de potência (Favero Assioma Duo): equilíbrio, eficácia e suavidade, calibração e alvo do ERG medido nos pedais. |
| `ergquest/bench/` | Banco de testes de aparelhos: servidor local + página (Bluetooth real ou simulado), capturas para descodificar protocolos, construtor de treinos e separador para fazer treinos nos aparelhos ligados. |
| `ergquest/game/activity.py`, `shared/fit.py`, `shared/fitread.py`, `play/activities.py`, `play/quests.py`, `game/controls.py`, `devices/zwift.py`, `devices/manual.py` | Mundo aberto (atividades, início por ponto/aleatório/rota/rota criada), `.fit` validado pelo SDK da Garmin (escrita e leitura), histórico de atividades e gráfico de forma (CTL/ATL/TSB), serviços (táxi, recados, perseguições), brick bicicleta ↔ corrida, comandos (teclado e Zwift Click/Play/Ride, mudanças virtuais), modo sem ERG. |
| `ergquest/server/anticheat.py` | Validação da telemetria: limites humanos, coerência de sensores, bots, física. |
| `ergquest/server/hub.py`, `http.py` | O servidor online (`python -m ergquest.server`, ou `servidor-online.bat`): atletas, quem está perto (1 km), conversas guardadas para os dois, desafios marcados (crit, sprint, entrega mais rápida; 1 contra 1 ou em grupo), o relógio de cada desafio, o vencedor, a classificação e o XP. |
| `ergquest/play/online.py`, `play/desafios.py` | O jogo ligado ao servidor: presença a cada segundo, fila de eventos, cópias locais das conversas e do histórico, XP de desafios com limite diário; o desafio a decorrer (partida parada com contagem, mapa aberto, voltas, chegada, recolha e entrega com 4,6), os crits criados pelo atleta em ruas reais e a escolha da loja da entrega. |
| `ergquest/play/bots.py` | Desafios contra bots, sem servidor: crit, sprint, entrega, táxi, recado, apanhar o ladrão e salvar uma vida e na tua rota (com o esforço doseado pela duração da rota); bots com a forma do atleta vezes a dificuldade a andar pelas mesmas ruas, as regras de quem ganha, XP com limite diário e histórico (`desafios-bots.json`). |
| `ergquest/play/conquistas.py` | Conquistas (23 medalhas com bronze, prata e ouro), missões do dia e da semana sorteadas pela data e à medida do atleta, e objetivos por zona; tudo contado das atividades gravadas, com o XP dado uma vez (`conquistas.json`). |
| `ergquest/play/pedidos.py`, `static/pedidos.js` | O resumo de um pedido (altimetria com separador na origem, XP), as surpresas da rua e as figuras de quem pede, que se podem clicar. |
| `ergquest/play/gorjetas.py` | Avaliação de estafeta (média das últimas 100) e gorjetas em XP na comida, no táxi, nos passeios de barco e nos recados com 4,7 ou mais, nem sempre (`avaliacoes.json`). |
| `ergquest/play/eventos.py` | Datas especiais: Consoada, Natal, Passagem de Ano e Ano Novo (XP ×3), feriados nacionais (PT, e já GB/US), datas festivas e dias surpresa (XP ×2), sempre com gorjetas ×2; Páscoa calculada. |
| `ergquest/bench/diagnostic.py` | Modo de diagnóstico: grava as mensagens dos aparelhos, os comandos do jogo e um segundo de cada vez da volta; relatório (falhas, ERG, declive, níveis, FC/RR) e um .zip sem endereços nem números de série. |
| `ergquest/bench/testes.py` | A lista dos testes com os aparelhos reais: passos por aparelho, marcados pelos relatórios do diagnóstico ou confirmados à mão, com notas (`testes.json`). |
| `ergquest/training/aerobia.py` | Avaliação da capacidade aeróbia: o VO2máx estimado do melhor esforço de 5 min (bicicleta, remo e corrida), válido só com esforço máximo e aparelhos reais, guardado em `aerobia.json`. |

## Dados de mapa

Ruas © contribuidores do OpenStreetMap (ODbL), via Overture Maps; locais © Overture Maps Foundation; altimetria Copernicus GLO-30.
Ver [data/LICENCA.md](data/LICENCA.md).
