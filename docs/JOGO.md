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
- **Direção:** as setas do teclado ou um controlador (tipo Zwift Click, Play ou
  Ride, ou um comando de jogo). Tabela de comandos em `game/controls.py`:

| Ação | Teclado | Controlador |
| :--- | :--- | :--- |
| esquerda / direita / em frente na próxima interseção | ← → ↑ | botões esquerda / direita / cima |
| meia-volta já | ↓ | botão baixo |
| regressar ao início (GPS) | Backspace | B |
| telemóvel (pedidos) | Espaço | A |
| pausa | Esc / P | Y |

  Os controladores da Zwift usam um protocolo Bluetooth próprio. Entram como mais
  uma fonte de botões, a descodificar com capturas no banco de testes.

Código: `game/activity.py`, `shared/fit.py`, `game/controls.py`.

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
