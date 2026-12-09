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

- **HUD**: watts, velocidade, declive, FC, cadência, declive no rolo, distância,
  tempo, subida acumulada.
- **Mapa** (rodado para a frente) e **altitude dos próximos 2 km**.
- **GPS**: escolher um destino; o caminho mais rápido aparece a azul no chão e no
  mapa. Fora da rota ou depois de uma meia-volta, recalcula.
- O rolo recebe o declive no máximo a cada 2 s e só quando muda ≥ 0,3 %.
- **Terminar e gravar**: escreve o `.fit` em `~/ErgQuest/atividades/` (com posição
  GPS, altitude, declive e dados dos pedais) e soma o XP ao jogador
  (`~/ErgQuest/jogador.json`).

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
