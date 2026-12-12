"""Comandos: setas do teclado e controladores (tipo Zwift Click / Play / Ride, comandos de jogo).

Todos os comandos dão as mesmas ações; cada ação atua no `Navigator`:

| Ação | Teclado | Controlador | Efeito |
| :-- | :-- | :-- | :-- |
| esquerda | ← | botão esquerdo | vira à esquerda na próxima interseção |
| direita | → | botão direito | vira à direita na próxima interseção |
| em frente | ↑ | botão de cima | segue em frente na próxima interseção |
| meia-volta | ↓ | botão de baixo | dá meia-volta já |
| regressar | Backspace | botão B | o GPS leva-te de volta ao início |
| telemóvel | Espaço | botão A | abre/fecha os pedidos |
| pausa | Esc / P | botão Y | pausa a sessão |

No jogo 3D (`play/`), os comandos da Zwift (Click, Play, Ride) são lidos por
`devices/zwift.py` e cada botão faz a ação escolhida nas opções (`play/options.py`,
separador «Comando»); esta tabela é a do protótipo de consola.
"""
from __future__ import annotations

from enum import Enum


class Action(str, Enum):
    LEFT = "esquerda"
    RIGHT = "direita"
    STRAIGHT = "em frente"
    U_TURN = "meia-volta"
    GO_BACK = "regressar"
    PHONE = "telemóvel"
    PAUSE = "pausa"


KEYBOARD = {"ArrowLeft": Action.LEFT, "ArrowRight": Action.RIGHT, "ArrowUp": Action.STRAIGHT,
            "ArrowDown": Action.U_TURN, "Backspace": Action.GO_BACK, " ": Action.PHONE,
            "Escape": Action.PAUSE, "p": Action.PAUSE}
CONTROLLER = {"left": Action.LEFT, "right": Action.RIGHT, "up": Action.STRAIGHT, "down": Action.U_TURN,
              "b": Action.GO_BACK, "a": Action.PHONE, "y": Action.PAUSE}


def action_for(source: str, button: str) -> Action | None:
    """`source` = "teclado" ou "controlador"; `button` = tecla ou botão."""
    table = KEYBOARD if source == "teclado" else CONTROLLER
    return table.get(button) or table.get(button.lower())


def apply(action: Action, nav, home: int | None = None, mover=None) -> str:
    """Aplica uma ação de direção ao navegador; devolve o que mostrar no ecrã."""
    if action in (Action.LEFT, Action.RIGHT, Action.STRAIGHT):
        nav.press(action.value)
        return f"próxima interseção: {action.value}"
    if action is Action.U_TURN:
        nav.turn_around()
        return "meia-volta"
    if action is Action.GO_BACK:
        if home is None or mover is None:
            raise ValueError("regressar precisa do ponto de partida")
        nav.go_back(home, mover)
        return "a regressar ao início"
    return action.value
