# Instalar o ErgQuest no Windows

Não é preciso Python nem PyCharm: o instalador traz tudo (o jogo, os mapas de
Lisboa, o Bluetooth e o ANT+).

## Descarregar

1. Abre <https://github.com/dioguini/ergquest/releases/tag/instalador>
   (a release **"ErgQuest para Windows (última versão)"**).
2. Descarrega **`ErgQuest-Setup.exe`**.

A GitHub compila um instalador novo sempre que há uma versão nova do jogo
(workflow `.github/workflows/instalador-windows.yml`: corre os testes, gera o
`.exe`, verifica que arranca e que tem o Bluetooth e o ANT+, e publica-o).
Também fica em *Actions → Instalador Windows → Artifacts*.

## Instalar

1. Corre o `ErgQuest-Setup.exe`. Como o instalador ainda não tem assinatura
   digital, o Windows pode mostrar "O Windows protegeu o seu PC": carrega em
   **Mais informações → Executar mesmo assim**.
2. Não pede administrador: instala em `%LOCALAPPDATA%\Programs\ErgQuest`.
3. Fica no menu Iniciar (e, se quiseres, no ambiente de trabalho):

| Atalho | O quê |
| :--- | :--- |
| **ErgQuest** | o jogo, com os teus aparelhos |
| **ErgQuest (sem aparelhos, simulado)** | aparelhos simulados, para experimentar |
| **ErgQuest (tudo aberto, modo de teste)** | todas as zonas, velódromos, crits e pistas abertos |
| **Desinstalar o ErgQuest** | remove o programa |

Abre-se uma janela de consola (o servidor do jogo) e o jogo no browser. Para
terminar, fecha essa janela.

## Os teus dados

O jogador, os treinos, o equipamento e as atividades (`.fit`) ficam em
`%USERPROFILE%\ErgQuest` — os mesmos de quando se jogava com o `jogar.bat`.
Desinstalar **não** os apaga; instalar uma versão nova por cima mantém-nos.

## Aparelhos

- **Bluetooth** (KICKR, Polar H10, Assioma, Domyos): funciona logo.
- **ANT+**: a antena USB precisa, uma vez, do controlador WinUSB (Zadig) — ver
  [BANCADA.md](BANCADA.md), secção ANT+.

## Atualizar

Descarrega o `ErgQuest-Setup.exe` mais recente e instala por cima.

## Compilar no próprio PC (opcional)

`packaging\compilar-instalador.bat` (precisa do Python e do
[Inno Setup 6](https://jrsoftware.org/isinfo.php)) gera `dist\ErgQuest-Setup.exe`.
O `.exe` aceita `--sim`, `--tudo-aberto`, `--port`, `--casa PASTA`, `--sem-browser`,
`--versao` e `--diagnostico` (diz se tem o Bluetooth, o ANT+ e os mapas).
