# Banco de testes de aparelhos — guia para Windows

O banco de testes é uma página no teu browser, servida por um pequeno
programa no teu PC. Serve para:
- ligar o **Wahoo KICKR Core**, a **Polar H10** e o **remo Domyos 500B**;
- ver os dados em direto;
- testar o ERG e o declive do rolo;
- gravar capturas do remo, para eu descodificar o protocolo dele;
- experimentar a **passadeira manual**.

Tudo o que acontece fica gravado numa pasta, que me envias no fim.

## 1. Preparar (uma vez)

1. **Python:** instala o Python 3.11 a 3.14 de <https://www.python.org/downloads/>.
   No instalador, marca **"Add python.exe to PATH"**.
2. **Código:** descarrega o ZIP do ramo e descompacta-o numa pasta, por exemplo
   `Documentos\ergquest`:
   <https://github.com/dioguini/ergquest/archive/refs/heads/claude/brave-wright-f72154.zip>
3. **Bluetooth:** confirma que o Bluetooth do PC está ligado. É preciso Bluetooth 4.0 (BLE) ou mais
   recente; quase todos os portáteis têm. **Não emparelhes** os aparelhos nas definições do Windows:
   o programa liga-se diretamente.
4. **KICKR Core:** atualiza o firmware na app Wahoo, para garantir que fala FTMS.

### Ambiente virtual (recomendado)
Na pasta do projeto, no PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-bench.txt
```

Se o PowerShell recusar o `Activate.ps1` ("execução de scripts desativada"), corre uma vez
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` e tenta de novo. Os `.bat` usam o `.venv`
sozinhos, mesmo sem o ativar.

## 2. Abrir

- **`bancada.bat`** (duplo clique): instala ou atualiza as bibliotecas (Bluetooth e
  ANT+) e abre a página no browser. A primeira linha diz que Python está a usar:
  deve ser `.venv\Scripts\python.exe`. Se disser `py`, o `.venv` não está nesta pasta.
- **`bancada-simulada.bat`**: abre a mesma página com aparelhos simulados. Serve para
  conheceres a página sem pedalar.

A janela preta tem de ficar aberta enquanto testas. Fechá-la termina o programa.

> Antes de começar, **fecha as outras apps** ligadas aos aparelhos (Zwift, Wahoo,
> Polar Beat, Decathlon e-connected) e desliga o Bluetooth do telemóvel, se
> estiver ligado a algum deles. Cada aparelho aceita poucas ligações ao mesmo tempo.

## 3. O que testar

### A. Aparelhos (separador "Aparelhos")
1. Carrega em **Procurar**. Pedala um pouco no KICKR, mexe o remo, e veste a
   H10 com os elétrodos húmidos, para que todos acordem.
2. Cada aparelho deve aparecer reconhecido:
   - KICKR → **rolo**;
   - H10 → **banda cardíaca**;
   - Domyos → **Domyos (protocolo próprio)**, ou **remo** se afinal falar FTMS.
3. Liga os três. Abre **"características"** em cada um: essa lista também me ajuda.

### B. KICKR Core (separadores "Em direto" e "Rolo")
1. Pedala livremente. Em **Em direto** devem aparecer potência, cadência e velocidade.
2. **ERG:** no separador **Rolo**, aplica 150 W, depois 200 W e 250 W. Em cada um:
   - pedala 1 minuto;
   - muda de cadência (por exemplo, 80 e depois 95 rpm);
   - a potência deve manter-se perto do alvo.
3. **Declive:** aplica 0 %, 4 %, 8 % e 12 %. A resistência deve subir de forma
   clara, mantendo a mudança.
4. Em **Respostas do rolo** deve aparecer "OK" para cada comando. Se aparecer
   outro código, anota-o.

### C. Polar H10
- Em **Em direto** deve aparecer a frequência cardíaca, e em **Por aparelho** os
  intervalos RR (`rr_ms`).
- Compara com o relógio, se tiveres.

### D. Remo Domyos 500B (separador "Captura") — o mais importante
O programa já fala com a Domyos pelo protocolo conhecido destes remos (arranque,
consulta do estado a cada 0,5 s e níveis 1–15). Esta captura confirma-o no teu
remo: se os valores do visor baterem certo com os do programa, está feito.
No separador **Aparelhos**, o cartão do remo mostra o nível; muda-o no visor ou
pelo programa e vê se acompanha.

**Distância:** o programa já não usa a distância que a Domyos manda. Calcula-a
pelo ritmo (500 m ÷ ritmo × tempo), só enquanto remas. A do remo fica gravada ao
lado, para comparar com o visor. As remadas e as calorias contam desde que ligas,
mesmo que o contador do remo recomece.

1. Liga o remo e vê em **Por aparelho** se a coluna **Notificações** sobe quando remas.
2. Carrega em **Começar a gravar**.
3. Segue esta sequência. Em cada passo carrega no botão da marca, ou escreve-a, e
   **acrescenta o que o visor do remo mostra** (tempo, distância, remadas, calorias,
   nível), por exemplo `resistência 5 · visor 1:30, 310 m, 42 remadas, 18 kcal`:

   | Marca | O que fazer | Duração |
   | :--- | :--- | :-: |
   | parado | não remar | 30 s |
   | resistência 1 | remada leve e constante | 1 min |
   | resistência 5 | remada constante | 1 min |
   | resistência 10 | remada constante | 1 min |
   | ritmo 20/min | resistência 5, 20 remadas por minuto | 1 min |
   | ritmo 28/min | resistência 5, 28 remadas por minuto | 1 min |
   | sprint 10 remadas | 10 remadas fortes | — |
   | parado | não remar | 30 s |

4. Carrega em **Parar gravação**.
5. **Se as notificações não subirem** quando remas, o remo provavelmente precisa
   de um comando para começar a enviar dados. Não te preocupes: envia-me na mesma a
   pasta e a lista de características, e eu preparo os comandos a experimentar em
   **Enviar bytes a um aparelho**.

### E. Passadeira manual (separador "Passadeira")
1. Carrega em **Ligar passadeira manual**.
2. Num treino na tua passadeira, indica aqui a mesma velocidade e inclinação,
   com as teclas ↑ ↓ ← → ou os botões.
3. Carrega em **Simular pedido do jogo** e vê se o aviso se percebe a meio de uma corrida.
4. Diz-me se é prático ou incómodo. Por exemplo: preferias teclas maiores?
   Atalhos no telemóvel? Um aviso sonoro?

### F. Verificação (separador "Verificação")
Com tudo ligado deves ver:
- **Ciclismo:** pode jogar, com ERG/declive e rankings.
- **Corrida:** pode jogar com a passadeira manual, sem rankings (estimado).
- **Remo:** pode jogar, sem rankings, até a potência estimada estar afinada.

### F2. Pedais Favero Assioma Duo
1. Pedala uns segundos para os acordar e carrega em **Procurar**. Aparecem como
   `ASSIOMA…`, reconhecidos como «medidor de potência». Liga-os.
2. No cartão dos pedais deve aparecer o **comprimento da pedivela** (o que tens na app da Favero).
3. Pedivela na vertical, sem pés nos pedais: **Calibrar (zero)**. O registo deve dizer
   «calibração (zero): feita, desvio …». Anota o desvio.
4. Em **Em direto**, a potência e a cadência devem vir dos pedais (diz por baixo) e
   aparece o **equilíbrio E/D**.
5. Com o KICKR também ligado, faz no separador **Treino** o «Limiar 4×8′» em ERG com
   «Alvo medido nos pedais» ligado. O cartão «Rolo e pedais» mostra quantos watts a
   mais (ou a menos) o KICKR lê. Diz-me o valor e se os pedais ficam no alvo.
6. Por ANT+: a antena apanha os pedais no canal de potência. Lá aparecem também a
   eficácia de binário e a suavidade da pedalada, e há um botão para calibrar.
   Se os pedais estiverem ligados pelos dois caminhos, conta o ANT+ e o Bluetooth fica
   de reserva. Ainda assim, para os testes, liga-os só por um.
7. **Para de pedalar** durante 5 s: a potência e a cadência devem cair a 0 em cerca de
   3 s (os pedais continuam a repetir o último valor; o programa percebe que pararam).

### G. ANT+ (separador "ANT+") — opcional
O KICKR Core e a Polar H10 também falam ANT+; o remo Domyos não. Para testar o ANT+:

**Preparar (uma vez):**
1. **Bibliotecas:** com o `.venv` ativo, `pip install -r requirements-bench.txt`. Já inclui
   `pyusb` e `libusb-package`.
2. **Controlador da antena (Zadig):**
   1. Liga a antena ANT+ ao USB.
   2. Descarrega o Zadig de <https://zadig.akeo.ie/> e abre-o.
   3. Em **Options**, ativa **List All Devices**.
   4. Na lista, escolhe a antena: aparece como **"ANT USBStick2"**, **"ANT USB-m Stick"** ou parecido
      (fabricante Dynastream/Garmin).
   5. No lado direito escolhe **WinUSB** e carrega em **Replace Driver** (ou *Install Driver*).

   > Isto troca o controlador da antena. Outras apps que usam o controlador da Garmin podem deixar
   > de a ver. Para voltar atrás: **Gestor de Dispositivos** → a antena → **Desinstalar dispositivo**
   > (marca "remover o controlador") → desliga e volta a ligar a antena.
**Testar:**
1. Com a antena ligada, carrega em **Ligar antena**. Os requisitos devem estar com ✔.
2. Pedala no KICKR e veste a H10. Em **Canais** devem aparecer:
   - **ANT+ FE-C <número>** (o rolo);
   - **ANT+ FC <número>** (a banda);
   - **ANT+ potência <número> (do rolo)** no canal 2: é o KICKR a emitir também potência,
     com o mesmo número. É ignorado, e abre-se o **canal 3**, que exclui o KICKR, para
     encontrar os **Assioma** (pedala para os acordar). O registo diz «a abrir o canal 3».
   - Se os pedais adormecerem e o canal fechar, o registo diz «canal 3 fechou; a procurar
     outra vez»: quando voltares a pedalar, devem reaparecer sozinhos.
3. No separador **Rolo**, escolhe o **ANT+ FE-C** e repete o ERG (150, 200 e 250 W) e o declive
   (0, 4, 8 e 12 %).
4. **Para comparar os dois caminhos,** desliga o KICKR do Bluetooth no separador Aparelhos,
   para não estarem os dois a controlar o rolo ao mesmo tempo.
5. **Se aparecer "a antena recusou a mensagem" no registo,** anota o código e envia-mo.

### H. Treinos (separador "Treino" e página "Construtor de treinos")
1. Abre o **Construtor de treinos** (botão no fim dos separadores). Em **Limiares**,
   põe a tua FTP de ciclismo e de remo, o ritmo de limiar e a FC de limiar.
2. Em **Equipamento** confirma os teus quatro aparelhos.
3. Em **Treinos** experimenta criar um treino com blocos e uma repetição, e
   importa um `.zwo` do Zwift se tiveres algum.
4. Em **Layouts** e **Métricas** arruma o ecrã como gostas.
5. No banco de testes, separador **Treino**:
   - **KICKR em ERG:** «Limiar 4×8′» com o KICKR. A potência deve seguir os blocos sozinha.
   - **Domyos em manual:** «Remo por níveis». O nível deve mudar sozinho em cada bloco
     (confirma no visor do remo).
   - **Domyos em ERG por potência:** «Remo por potência 5×4′». Começa no nível 1;
     rema e vê se o nível sobe até a potência entrar no alvo. Experimenta a banda
     (5 % e 10 %) e a habituação (15 s e 30 s) e diz-me o que fica mais natural.
   - **Passadeira e rolo clássico:** «Corrida progressiva» e um treino manual no rolo.
     Vê se as indicações se percebem.
6. Cada treino grava um `.fit` em `C:\Users\<tu>\ErgQuest\atividades\`. Experimenta
   carregar um no Strava ou no Garmin Connect.

### I. Comandos Zwift (Click, Play, Ride) — se tiveres algum
1. Acorda o comando (carrega num botão; o LED pisca) e carrega em **Procurar**: deve
   aparecer como **comando (botões)**, com o modelo (Click, Play esquerdo/direito, Ride).
   Se a Zwift Companion ou o Zwift estiverem abertos, fecha-os: o comando só aceita
   uma ligação.
2. **Ligar**. O cartão do comando deve passar a **pronto** (respondeu ao «RideOn») e
   mostrar a bateria.
3. Carrega em **cada botão**, um de cada vez, devagar. O cartão mostra o último botão
   e no registo aparece `botão …`. Anota os que não aparecem ou aparecem trocados.
4. Se aparecer «mensagem desconhecida», não faz mal: fica na gravação e diz-me como
   o teu comando fala. Grava (separador **Captura**) enquanto carregas nos botões.
5. No jogo, os botões fazem o que estiver em **⚙ Opções → Comando**.

No modo simulado há um Click e um Ride de mentira, com botões para carregar no cartão.

## 4. O que me enviar

1. **A pasta da sessão:** `C:\Users\<tu>\ErgQuest\bancada\<data-hora>\`, comprimida em ZIP (botão direito →
   *Enviar para* → *Pasta comprimida*). Tem:
   - `eventos.log`;
   - `aparelhos.json`;
   - `notificacoes.csv`;
   - `leituras.csv`.
   Junta também um ou dois `.fit` de `ErgQuest\atividades\`.
2. **Notas tuas:** o que funcionou, o que não funcionou, o que foi confuso, e o que
   gostavas de ver na página.
3. **Fotografias do visor do remo,** se der jeito: ajudam a confirmar as unidades.

Não há dados pessoais nos ficheiros, só os nomes e endereços Bluetooth dos aparelhos e os valores medidos.

## 5. Problemas comuns

| Sintoma | O que fazer |
| :--- | :--- |
| "Não encontrei o Python" | Reinstala o Python com "Add python.exe to PATH" marcado. |
| A procura não encontra nada | Confirma o Bluetooth ligado; acorda os aparelhos; aproxima o PC. |
| Um aparelho não liga | Fecha as outras apps; desliga o Bluetooth do telemóvel; tenta de novo. |
| ERG sem efeito | Confirma "controlo concedido" no separador Rolo; atualiza o firmware do KICKR. |
| A página não abre | Abre `http://127.0.0.1:8787/` à mão no browser. |
| ANT+: "antena ANT+ não encontrada" | Confirma que está ligada e que o Zadig instalou o WinUSB nela. |
| ANT+: "a antena existe mas não abre" | Fecha Zwift, Garmin Express e outras apps que usem a antena; volta a ligar a antena. |
| ANT+: canais sempre "a procurar" | Acorda os aparelhos; aproxima a antena (uma extensão USB ajuda). |
