# ErgQuest — Como se joga

Decisões de jogo do atleta (dezembro de 2026). Complementam
[INTERPRETACAO.md](INTERPRETACAO.md) e [MUNDO.md](MUNDO.md).

## 1. Mundo aberto, atividade contínua

- **Mapa aberto:** entra-se no mapa e anda-se (corre-se, pedala-se, rema-se) sem
  obrigação de destino. Tudo conta: **é sempre uma atividade**, com carga, XP e
  desbloqueios.
- **Uma modalidade = uma atividade = um `.fit`:** trocar de desporto fecha a
  atividade em curso, escreve o seu `.fit` e abre uma nova. Exemplo: bicicleta e
  depois corrida dão dois ficheiros.
- **O `.fit`:** cada ficheiro leva desporto e subdesporto (ciclismo virtual,
  ciclismo indoor sem mundo, corrida em passadeira, remo indoor, treino de força),
  as amostras de 1 Hz (potência, FC, cadência, velocidade, distância, altitude,
  declive e posição GPS no mundo), uma volta, a sessão e a atividade. É validado
  com o SDK oficial da Garmin.
- **Direção:** as setas do teclado ou um comando da Zwift (Click, Play ou Ride),
  ligado por Bluetooth na página dos aparelhos. O que cada botão faz escolhe-se em
  **⚙ Opções → Comando**; por omissão:

| Ação | Teclado | Comando |
| :--- | :--- | :--- |
| esquerda / em frente / direita no próximo cruzamento | ← ↑ → | ← ↑ → (Play esquerdo, Ride) |
| meia-volta já | ↓ | ↓ |
| GPS: desligar / seguir a missão | G | B |
| pausa | P | Z |
| mais: mudança mais dura · potência (modo teclado) · velocidade (passadeira manual) · nível (Domyos) | + | Click +, mudança +, alavanca direita |
| menos | − | Click −, mudança −, alavanca esquerda |
| telemóvel: escolher o pedido seguinte / aceitar o escolhido | 1 … 9 | Y / A |
| brick: gravar e trocar bicicleta ↔ corrida | T | (escolhe-se nas opções) |

  Protocolo em `devices/zwift.py`: o jogo escreve «RideOn», o comando responde e
  manda os botões (mensagens 0x37 Click, 0x07 Play, 0x23 Ride). Mensagens que não
  se percebem ficam registadas no banco de testes, para afinar com capturas.
- **Mudanças virtuais** (bicicleta com rolo, sem ERG): 24 mudanças; a 12 é o
  declive da estrada e cada uma acima (abaixo) soma (tira) 0,5 % ao declive que o
  rolo sente (**⚙ Opções → Aparelhos**). A velocidade no mundo vem sempre dos watts.

- **Brick:** a troca bicicleta ↔ corrida (**T**) é o caso normal da regra acima:
  fecha o `.fit` da bicicleta e abre o da corrida no mesmo sítio. O tempo até se
  começar a correr é a transição, guardada no resumo.
- **Serviços:** além das entregas, táxi (riquexó / bote-táxi), recados com várias
  lojas e perseguições — ver `docs/JOGAR.md`. No táxi não há pontuação de
  travagens nem curvas (num rolo não se simulam).

- **Ginásio:** não existe no mundo e não dá nível nem watts; dá **Robustez**
  (`game/strength.py`, `play/gym.py`). Cada sessão é um `.fit` de treino de força
  (gravado com a cinta de FC, registado à mão ou importado do relógio).
- **NPCs:** ciclistas, corredores e barcos com aparelhos simulados (`play/npcs.py`),
  só dentro da área aberta pelo nível; alguns acenam com recados.
- **Treinador:** o plano semanal (`training/coach.py`) — fases, meta de TSS, os
  dias com longa, sessões-chave, recuperação e jogo livre em Z2 — ajusta-se todos
  os dias à carga real (do jogo e dos treinos): um fim de semana a jogar muda o
  treino de segunda. Ver `docs/JOGAR.md`.
- **Segmentos:** troços fixos de Lisboa com recordes pessoais e fantasma
  (`play/segments.py`); nos recintos, a volta recorde também corre como fantasma.

Código: `game/activity.py`, `shared/fit.py`, `game/controls.py`, `play/quests.py`, `play/gym.py`, `play/npcs.py`, `play/segments.py`, `training/coach.py`.

## 2. Começar uma sessão

Antes de começar, o atleta escolhe uma de quatro formas:

| Forma | O que acontece |
| :--- | :--- |
| **Ponto escolhido** | Marca um ponto no mapa; começa no sítio do mapa mais próximo. Se for numa zona ainda fechada para esse desporto, o jogo diz qual é e em que nível abre. |
| **Ponto aleatório** | O jogo escolhe um sítio numa zona aberta para esse desporto. |
| **Rota predefinida** | Escolhe uma rota do jogo; o GPS guia, mas as setas mandam. |
| **Rota criada no momento** | Marca vários pontos no mapa; o jogo liga-os pelo caminho mais rápido, só por zonas abertas. |

**Rotas predefinidas** (`metro.ROUTES`):

| Rota | Modalidade | Distância | Subida | Nível |
| :--- | :--- | :-: | :-: | :-: |
| Subida ao Castelo | ciclismo, corrida | ~1 km | ~90 m | 1 |
| Volta à Baixa | ciclismo, corrida | 4–5 km | ~110 m | 1 a correr, 3 a pedalar |
| Marginal até Belém | ciclismo, corrida | ~11 km | ~100 m | 3 |
| Voltas de Monsanto | ciclismo | ~7,5 km | ~190 m | 3 |
| Serra Grande | ciclismo, corrida | 40 km | 2 000 m | 6 |
| Colo da Moura | ciclismo, corrida | 8 km | 360 m | 18 |
| Volta no Tejo · Baixa | remo | ~2 km | — | 1 |
| Tejo até ao Oriente | remo | ~8,5 km | — | 3 |

A "Volta à Baixa" de bicicleta pede nível 3 porque os sentidos únicos a levam a
passar pela zona Centro.

## 3. Recintos

Nomes fictícios em sítios reais, espalhados pelas zonas para irem abrindo com o
nível (`metro.VENUES`):

| Tipo | Modalidade | Recintos (zona) | Volta |
| :--- | :--- | :--- | :-: |
| Pista de corrida coberta | corrida | Pavilhão do Terreiro (Baixa), Pista Coberta de Benfica (Centro), Pista Coberta de Almada (Margem Sul · Norte) | 200 m |
| Pista de corrida ao ar livre | corrida | Pista do Campo Grande (Centro), Pista do Jamor (Oeste), Pista da Caparica (Margem Sul · Oeste) | 400 m |
| Velódromo | ciclismo | Velódromo do Tejo (Centro), Velódromo de Alverca (Este), Velódromo da Arrábida (Margem Sul · Sul) | 250 m |
| Crit coberto | ciclismo | Pavilhão Alcântara (Centro), Arena Odivelas (Norte), Hangar do Barreiro (Margem Sul · Norte) | 900 m |
| Crit de rua | ciclismo | Circuito da Avenida, Volta ao Parque Eduardo VII (Centro) | 1,6–2,2 km |

Os desafios PvP podem ser marcados em qualquer recinto aberto para o desporto:
os velódromos com as provas oficiais de pista, e as pistas de atletismo só para
corrida.

## 4. Modo sem ERG

O atleta pode não ter equipamento que aceite ordens. Nesse caso, configura o seu
aparelho uma vez e o jogo diz-lhe, durante a sessão, o que pôr
(`devices/manual.py`):

| Aparelho | O atleta configura | O jogo indica |
| :--- | :--- | :--- |
| Passadeira | velocidade máxima; inclinação mínima e máxima | velocidade e inclinação ("inclinação 4,5 %, 12,5 km/h"); se a rampa for mais inclinada do que a passadeira permite, avisa e fica no máximo |
| Rolo sem controlo | n.º de níveis de resistência (e o declive que corresponde ao nível máximo, 12 % por omissão) | nível ("põe o rolo no nível 6 de 10") |
| Remo (ex.: Domyos 500B) | n.º de níveis de resistência; nível de cruzeiro | nível, mais alto com o barco carregado ("nível 9 de 16 — barco mais pesado") |

- **Sem insistir:** só se pede uma mudança quando ela é significativa, com uma
  margem para não saltar entre dois níveis vizinhos, e com pelo menos 15 s desde
  o último pedido.
- **Dados estimados:** sessões neste modo contam para treino, XP e desbloqueios,
  mas ficam fora de rankings e desafios.

**Domyos 500B:** falta saber quantos níveis de resistência tem o teu remo (está
no visor ou no manual). O jogo pede esse número na configuração.
