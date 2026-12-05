# Treino — construtor por blocos, ERG, modo manual, métricas e layouts

Esta é a parte de **treino** do ErgQuest: treinos estruturados por blocos, como
no Zwift ou no TrainingPeaks, feitos nos aparelhos do atleta, em modo ERG ou
manual, com um ecrã de métricas configurável. Todos os treinos dão um `.fit`.

## O equipamento do atleta

| Aparelho | Controlo | ERG | Manual |
| :--- | :--- | :--- | :--- |
| Wahoo KICKR Core | rolo inteligente (FTMS por Bluetooth ou FE-C por ANT+) | o rolo impõe os watts | segues o alvo; o rolo fica livre |
| Favero Assioma Duo | pedais de potência (Bluetooth ou ANT+) | com o KICKR: o alvo é medido nos pedais (abaixo) | potência, cadência e equilíbrio em qualquer rolo |
| Rolo clássico, 5 níveis | níveis à mão, sem potência | — (não mede potência) | o ecrã diz o nível de cada bloco |
| Passadeira, 18 km/h e 10 % | sem ligação | — | o ecrã diz a velocidade e a inclinação, limitadas a 18 km/h e 10 % |
| Domyos 500B, 15 níveis | níveis por Bluetooth | **ERG por resistência** (abaixo) | o nível de cada bloco aplica-se sozinho |

Edita-se no separador **Equipamento** do construtor (`~/ErgQuest/equipamento.json`).
Um aparelho novo diz a modalidade, o tipo de controlo, os níveis (ou a velocidade
e a inclinação máximas) e se mede potência. É isso que decide os modos possíveis.

## Treinos por blocos

* Cada bloco é **aquecimento, ativo, recuperação ou arrefecimento**, com duração
  em **tempo ou distância**.
* A intensidade guarda-se em **% do limiar** (FTP no ciclismo e no remo, ritmo de
  limiar na corrida). Com dois valores (de/até) o bloco é uma **rampa**.
* Opcional por bloco: **cadência/voga**, **nível de resistência** (modo manual),
  **inclinação** (corrida), **nota** no ecrã.
* **Repetições:** «4 × [3′ a 110 % + 2′ a 55 %]».
* O mesmo treino vê-se em % do limiar, watts, ritmo, velocidade, FC ou RPE: muda
  a vista, não o treino.
* O construtor mostra o perfil colorido por zona, a duração, a carga (TSS), o IF
  e o tempo em cada zona.
* **Importar** `.zwo` (Zwift), `.mrc` e `.erg`; **exportar** os treinos de
  ciclismo por tempo nos mesmos formatos.
* Biblioteca em `~/ErgQuest/treinos/`, um JSON por treino, com quatro treinos de
  exemplo na primeira utilização.

## Remo: fórmulas da Concept2

A Domyos 500B mede o ritmo (tempo aos 500 m), não a potência. A potência e as
calorias calculam-se como no monitor da Concept2:

* potência = 2,80 / (ritmo / 500)³ (2:00/500 m ≈ 203 W);
* calorias por hora = 4 · W + 300.

Assim, um bloco de remo a 100 % de uma FTP de 200 W mostra «200 W · 2:00.4/500 m».

## ERG por potência num aparelho com níveis (Domyos 500B)

Um rolo ERG impõe os watts. A Domyos não: a potência depende do nível **e** do
esforço do atleta. O jogo fecha o ciclo assim:

1. **Começa sempre no nível 1.**
2. **Habituação:** depois de cada mudança de nível (e no início de cada bloco),
   espera o tempo de habituação (por omissão 20 s) antes de avaliar.
3. **Média, não instantâneo:** compara a potência média dos últimos 10 s com o alvo.
4. **Banda de tolerância:** se a média estiver a ±x % do limiar do alvo (por
   omissão 5 %, ou seja ±10 W com uma FTP de 200 W), não mexe.
5. **Gradual:** fora da banda, sobe ou desce 1 nível; 2 se estiver a mais de três
   bandas de distância.
6. **Aprende** que potência fazes em cada nível. Num bloco novo, salta logo para
   o nível que deve dar o alvo, no máximo 6 níveis de cada vez.
7. Se parares de remar, não mexe no nível.

A banda e a habituação escolhem-se ao começar o treino. Numa simulação do treino
«Remo por potência 5×4′» (ruído de ±8 % na remada), o salto máximo de 6 níveis
deu menos mudanças de nível e mais tempo no alvo do que um salto de 3. Ainda falta
afinar com remadas reais na tua Domyos.

Num aparelho com níveis à mão e medidor de potência, o mesmo controlador diz-te
no ecrã o nível a pôr.

## Métricas e layouts

* **Métricas disponíveis** (separador Métricas): por modalidade, ligas as que
  queres poder usar. Entre elas: potência (instantânea, 3 s, média, normalizada,
  máxima, W/kg, % da FTP, zona), FC (média, máxima, zona), cadência, voga,
  velocidade, ritmo /km e /500 m, ritmo médio, últimos 500 m, metros por remada,
  remadas, nível de resistência, inclinação, tempo, distância, calorias, carga, e
  as do treino (alvo, diferença para o alvo, falta no bloco, bloco, próximo
  bloco, tempo no alvo).
* **Layouts** (separador Layouts): até 5 páginas por modalidade, cada uma numa
  grelha 2×2, 3×2, 4×2, 3×3 ou 4×3, com uma métrica por quadrado. Durante o
  treino mudas de página com ◀ ▶. Guarda-se em `~/ErgQuest/layouts.json`;
  «Repor o de origem» volta ao layout inicial.

## Pedais de potência (Favero Assioma Duo)

* **Ligação:** por Bluetooth (serviço de potência normalizado) ou por ANT+ (perfil
  de potência). Os pedais acordam quando pedalas. O KICKR também emite como medidor
  de potência por ANT+; se o canal de potência o apanhar, abre-se outro que o
  exclui, e é esse que encontra os pedais.
* **Pedais parados:** se o contador de pedaladas (Bluetooth) ou de eventos (ANT+)
  não mudar em 3 s, a potência e a cadência passam a 0, como manda a norma ANT+.
* **Os dois caminhos ao mesmo tempo:** conta o ANT+; o Bluetooth fica de reserva e
  entra se o ANT+ se calar mais de 5 s.
* **Prioridade:** com os pedais ligados, a potência e a cadência vêm deles, não do
  rolo. É essa a potência que conta para o alvo, a carga (TSS) e o `.fit`.
* **Dados dos pedais:** equilíbrio esquerda/direita (instantâneo e médio). Por ANT+
  vêm também a eficácia de binário e a suavidade da pedalada de cada perna; por
  Bluetooth os Assioma não as enviam. Ficam no `.fit` (Strava, Garmin Connect e
  TrainingPeaks mostram-nas) e há uma página de layout só para elas.
* **Calibração (zero):** botão «Calibrar (zero)» no cartão dos pedais (Bluetooth)
  ou no separador ANT+. Pedivela na vertical e sem pés nos pedais. A Favero
  aconselha fazê-la antes de cada treino. O resultado (e o desvio medido) aparece
  no registo.
* **Comprimento da pedivela:** lido dos pedais ao ligar por Bluetooth. Muda-se na
  app da Favero.
* **ERG com KICKR e pedais:** o rolo e os pedais medem em sítios diferentes e
  diferem uns watts. Com «Alvo medido nos pedais» ligado (por omissão), o jogo
  compara as médias dos últimos 30 s e corrige o comando enviado ao rolo, até
  ±15 %. Num bloco novo aplica logo a correção; depois ajusta no máximo 5 W de
  cada vez. Assim são os pedais a marcar o alvo. O separador Treino mostra quantos
  watts a mais o rolo lê por cada 100 W dos pedais.

## Fazer um treino (banco de testes, separador «Treino»)

1. Liga os aparelhos no separador **Aparelhos** (ou a antena ANT+).
2. No separador **Treino**, escolhe o treino, o aparelho e o modo. No ERG da
   Domyos escolhes também a banda e a habituação.
3. **Começar treino.** O ecrã mostra o alvo (com a cor de dentro, abaixo ou
   acima), as indicações, a página do layout, o perfil com o progresso e, no ERG
   por resistência, o nível atual, o que aprendeu e as últimas mudanças.
4. **Terminar e gravar** (ou deixar acabar). O `.fit` fica em `~/ErgQuest/atividades/`.

Só contam os aparelhos da modalidade do treino e a banda cardíaca. Num treino de
remo, a potência do KICKR ligado ao lado não entra.

## Código

| Módulo | O quê |
| :--- | :--- |
| `training/blocks.py` | Blocos, repetições, treino, conversão % ↔ watts/ritmo/FC/RPE, estimativa, treinos de exemplo. |
| `training/formats.py` | Importar/exportar `.zwo`, `.mrc`, `.erg` (XML lido com segurança). |
| `training/library.py` | Biblioteca de treinos em disco. |
| `training/rowing.py` | Fórmulas da Concept2. |
| `training/equipment.py`, `athlete.py` | Equipamento e limiares do atleta. |
| `training/resistance_erg.py` | ERG por resistência. |
| `training/session.py` | Execução: alvo, comandos para o aparelho e indicações. |
| `training/live.py` | Treino em direto: leituras, estatísticas, vista do layout, `.fit`. |
| `training/metrics.py`, `layouts.py` | Catálogo de métricas e layouts. |
| `devices/domyos.py` | Protocolo Bluetooth da Domyos 500B (estado, níveis). A distância calcula-se pelo ritmo (`devices/adapters.py`). |
| `devices/stall.py` | Pedais ou rolo parados: potência e cadência a 0 ao fim de 3 s. |
| `devices/pedals.py` | Pedais de potência: equilíbrio, eficácia, suavidade, calibração, pedivela, equalização com o rolo. |
| `bench/training.py`, `bench/treinos.html` | Separador Treino e página do construtor. |
