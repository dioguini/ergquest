"""ERG por resistência: imitar o modo ERG em aparelhos que só têm níveis (como a Domyos 500B).

Um rolo ERG impõe os watts. Um remo com níveis não: a potência depende do
nível E do esforço do atleta. Este controlador fecha o ciclo:

1. **Começa sempre no nível 1.**
2. **Habituação:** depois de cada mudança de nível (e no início de cada bloco)
   espera `settle_s` segundos antes de avaliar — o atleta precisa de tempo para
   se ajustar à nova resistência.
3. **Média, não instantâneo:** avalia a potência média dos últimos `window_s`
   segundos (uma remada forte não conta como tendência).
4. **Banda de tolerância:** se a média estiver a ±`tolerance_pct` % do
   limiar à volta do alvo, não mexe. Evita mudar de nível a toda a hora.
5. **Gradual:** fora da banda, sobe/desce 1 nível (2 se estiver muito longe).
6. **Aprende** que potência o atleta faz em cada nível; num bloco novo, salta
   logo para perto do nível que deve dar o alvo (no máximo `max_jump` níveis).
7. Se o atleta parar (potência quase nula), não mexe.

A saída é o nível a aplicar: por Bluetooth quando o aparelho aceita (Domyos),
ou como indicação no ecrã ("põe o nível 4") quando não aceita.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field


@dataclass
class ErgByResistance:
    levels: int                       # n.º de níveis do aparelho (Domyos 500B: 15)
    threshold_w: float                # FTP da modalidade (a banda é % disto)
    tolerance_pct: float = 5.0        # banda à volta do alvo, em % do limiar
    settle_s: float = 20.0            # habituação depois de cada mudança
    window_s: float = 10.0            # média da potência
    max_jump: int = 6                 # salto máximo ao mudar de bloco (com o que aprendeu)
    stopped_w: float = 25.0           # abaixo disto o atleta parou: não se mexe
    level: int = 1
    target_w: float | None = None
    _since: float | None = None
    _samples: deque = field(default_factory=deque)
    learned: dict[int, float] = field(default_factory=dict)       # nível → potência média observada
    log: list[tuple[float, int, str]] = field(default_factory=list)

    @property
    def band_w(self) -> float:
        return self.threshold_w * self.tolerance_pct / 100

    def set_target(self, watts: float | None, now: float) -> int | None:
        """Novo alvo (novo bloco ou rampa). Devolve um nível se convém saltar já."""
        changed = self.target_w is None or watts is None or abs((watts or 0) - (self.target_w or 0)) > self.band_w / 2
        self.target_w = watts
        if not changed:
            return None
        self._since, self._samples = now, deque()
        guess = self.predict(watts) if watts else None
        if guess is not None and guess != self.level:
            step = max(-self.max_jump, min(self.max_jump, guess - self.level))
            return self._move(self.level + step, now, "novo bloco: nível previsto")
        return None

    def predict(self, watts: float) -> int | None:
        """Nível que deve dar `watts`, a partir do que aprendeu (precisa de 2 níveis vistos)."""
        if len(self.learned) < 2:
            return None
        pts = sorted(self.learned.items())
        (l0, w0), (l1, w1) = pts[0], pts[-1]
        if w1 <= w0:
            return None
        per_level = (w1 - w0) / (l1 - l0)
        return max(1, min(self.levels, round(l0 + (watts - w0) / per_level)))

    def update(self, now: float, power_w: float | None) -> int | None:
        """Chamar a cada leitura. Devolve o novo nível quando é altura de mudar; senão None."""
        if self._since is None:
            self._since = now
        if power_w is None or self.target_w is None:
            return None
        self._samples.append((now, power_w))
        while self._samples and now - self._samples[0][0] > self.window_s:
            self._samples.popleft()
        if now - self._since < self.settle_s or now - self._samples[0][0] < self.window_s * 0.8:
            return None
        avg = sum(w for _, w in self._samples) / len(self._samples)
        if avg < self.stopped_w:
            return None
        self.learned[self.level] = round(avg, 1)
        err = avg - self.target_w
        if abs(err) <= self.band_w:
            return None
        step = 2 if abs(err) > 3 * self.band_w else 1
        new = self.level + (step if err < 0 else -step)
        return self._move(new, now, f"média {avg:.0f} W, alvo {self.target_w:.0f} W")

    def _move(self, level: int, now: float, why: str) -> int | None:
        level = max(1, min(self.levels, int(level)))
        if level == self.level:
            return None
        self.level = level
        self._since, self._samples = now, deque()
        self.log.append((now, level, why))
        return level
