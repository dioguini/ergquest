"""O treinador: fases, a semana, o ajuste à carga do jogo e os treinos gerados."""
import json
import tempfile
import unittest
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

from ergquest.bench.backend import SimBackend
from ergquest.bench.core import Bench
from ergquest.play.game import Game
from ergquest.play.server import serve
from ergquest.training import coach as C
from ergquest.training.blocks import Block, Context, Repeat, Workout, estimate
from ergquest.training.library import Library
from tests.test_play import world

MON = date(2026, 12, 14)                       # uma segunda-feira
DAYS = {0: 60, 1: 60, 2: 45, 3: 60, 4: 0, 5: 120, 6: 90}


def act(items, d, tss, kind="entregas", sport="bike"):
    items.append({"start": datetime(d.year, d.month, d.day, 10).timestamp(), "tss": tss, "kind": kind, "sport": sport})


def history(weeks=9, tss=60):
    """Umas semanas regulares de treino antes de MON (ter, qui, sáb)."""
    items = []
    for i in range(weeks * 7):
        d = MON - timedelta(days=weeks * 7 - i)
        if d.weekday() in (1, 3, 5):
            act(items, d, tss, "treino")
    return items


class PhasesTest(unittest.TestCase):
    def test_validation(self):
        for bad in ({"sport": "nadar"}, {"days": {0: 400}}, {"days": {k: 0 for k in range(7)}}, {"gym_per_week": 9},
                    {"goal_date": "amanhã"}, {"start_ctl": 500}, {"days": {9: 60}}):
            with self.assertRaises(ValueError, msg=bad):
                C.Settings.from_dict({**C.Settings().to_dict(), **bad})
        s = C.Settings.from_dict({"sport": "run", "sports": ["bike"], "days": {"0": "30"}})
        self.assertEqual(s.sports, ["bike", "run"])               # a principal entra sempre
        self.assertEqual(s.days[0], 30)

    def test_phases_count_back_from_the_goal(self):
        s = C.Settings(goal_date="2027-03-20", goal_name="Granfondo", started="2026-11-02")
        goal_monday = C.monday_of(date(2027, 3, 20))
        got = [C.phase_of(s, goal_monday - timedelta(days=7 * w))[0] for w in range(0, 14)]
        self.assertEqual(got[:4], ["prova", "afinacao", "pico", "pico"])
        self.assertEqual(got[4], "leve")
        self.assertEqual(got[5:8], ["construcao"] * 3)
        self.assertEqual(got[8], "leve")
        self.assertEqual(got[12:14], ["leve", "base"])
        # passada a prova: volta ao 3 + 1 sem prova
        self.assertIn(C.phase_of(s, goal_monday + timedelta(days=7))[0], ("base", "construcao", "leve"))

    def test_without_goal_three_plus_one(self):
        s = C.Settings(started=MON.isoformat())
        got = [C.phase_of(s, MON + timedelta(days=7 * w))[0] for w in range(12)]
        self.assertEqual(got[3], "leve")
        self.assertEqual(got[7], "leve")
        self.assertEqual(got[:3], ["base"] * 3)
        self.assertEqual(got[8:11], ["construcao"] * 3)

    def test_target_ramps_and_respects_time(self):
        self.assertGreater(C.week_target("construcao", 50, 600), C.week_target("base", 50, 600))
        self.assertLess(C.week_target("leve", 50, 600), 7 * 50)
        self.assertLessEqual(C.week_target("construcao", 100, 180), 180 / 60 * 0.75 ** 2 * 100)


class WeekTest(unittest.TestCase):
    def test_week_shape(self):
        s = C.Settings(days=DAYS, started="2026-09-07", gym_per_week=2)          # 14.ª semana: construção
        wk = C.plan_week(s, MON, 50)
        days = wk["days"]
        hard = [d for d in days if d.hard]
        longa = [d for d in days if d.cat == "longa"]
        self.assertEqual(len(longa), 1)
        self.assertEqual(longa[0].date.weekday(), 5)                  # sábado: o dia com mais tempo
        keys = [d for d in days if d.cat in ("limiar", "vo2", "sweetspot", "tempo")]
        self.assertGreaterEqual(len(keys), 1)
        for a in hard:
            for b in hard:
                if a is not b:
                    self.assertGreater(abs((a.date - b.date).days), 1, "dois dias duros seguidos")
        for d in days:
            self.assertLessEqual(d.minutes, max(d.available, 0) if d.cat != "prova" else 999)
            if d.available < C.MIN_SESSION:
                self.assertIsNone(d.cat)
        self.assertEqual(sum(d.gym for d in days), 2)
        for d in days:
            if d.gym and d.date.weekday() < 6:
                self.assertFalse(days[d.date.weekday() + 1].hard, "ginásio na véspera de um dia duro")
        self.assertLessEqual(abs(sum(d.tss for d in days) - wk["target"]), wk["target"] * 0.25)

    def test_race_week(self):
        s = C.Settings(days=DAYS, goal_date="2026-12-19", goal_name="Volta ao Tejo", started="2026-09-01")
        days = C.plan_week(s, MON, 60)["days"]
        race = days[5]
        self.assertEqual((race.cat, race.note), ("prova", "Volta ao Tejo"))
        self.assertEqual(days[3].cat, "abertura")                     # o último dia com tempo antes da prova
        self.assertFalse(any(d.cat in ("limiar", "vo2") for d in days))

    def test_secondary_sports_on_easy_days(self):
        s = C.Settings(days=DAYS, sports=["bike", "run"], started="2026-09-07")
        days = C.plan_week(s, MON, 50)["days"]
        for d in days:
            if d.hard:
                self.assertEqual(d.sport, "bike")
        self.assertTrue(any(d.sport == "run" and d.cat for d in days))
        self.assertFalse(any(d.sport == "run" and d.minutes > 60 for d in days))


class AdjustTest(unittest.TestCase):
    def setUp(self):
        self.s = C.Settings(days=DAYS, started="2026-10-05", gym_per_week=0)
        self.coach = C.Coach(Path(tempfile.gettempdir()) / "nao-existe.json")

    def day(self, wk, i):
        return wk["days"][i]

    def test_weekend_of_play_changes_monday(self):
        items = history()
        plain = self.coach.week(items, MON, self.s)
        monday = self.day(plain, 0)
        self.assertIn(monday["cat"], ("limiar", "vo2", "sweetspot"))
        self.assertFalse(monday["changed"])
        act(items, MON - timedelta(days=2), 150)                     # sábado e domingo a fazer entregas
        act(items, MON - timedelta(days=1), 120)
        wk = self.coach.week(items, MON, self.s)
        monday = self.day(wk, 0)
        self.assertTrue(monday["changed"])
        self.assertIn(monday["cat"], ("resistencia", "recuperacao"))
        self.assertIn("fim de semana", monday["reason"].lower())
        self.assertIn("no jogo", monday["reason"])
        self.assertEqual(monday["was"], C.CATEGORIES[plain["days"][0]["cat"]][0])

    def test_missed_sessions_are_not_crammed(self):
        items = history()
        plan = self.coach.week(items, MON, self.s)
        tue = self.coach.week(items, MON + timedelta(days=1), self.s)      # segunda ficou por fazer
        self.assertEqual(self.day(tue, 0)["status"], "falhou")
        self.assertEqual(self.day(tue, 1)["minutes"], self.day(plan, 1)["minutes"])
        self.assertEqual(self.day(tue, 1)["cat"], self.day(plan, 1)["cat"])

    def test_done_today(self):
        items = history()
        plan = self.coach.week(items, MON, self.s)
        act(items, MON, self.day(plan, 0)["tss"], "treino")
        self.assertEqual(self.day(self.coach.week(items, MON, self.s), 0)["status"], "feito")

    def test_overload_form_means_recovery(self):
        items = history()
        for k in range(3, 10):                                       # uma semana enorme até sexta
            act(items, MON - timedelta(days=k), 160, "treino")
        wk = self.coach.week(items, MON, self.s)
        self.assertLess(wk["tsb"], -30)
        self.assertEqual(self.day(wk, 0)["cat"], "recuperacao")
        self.assertIn("sobrecarga", self.day(wk, 0)["reason"])

    def test_key_moves_to_a_later_easy_day(self):
        s = C.Settings(days={0: 60, 1: 60, 2: 60, 3: 60, 4: 60, 5: 120, 6: 0}, started="2026-10-05", gym_per_week=0)
        items = history()
        base = self.coach.week(items, MON, s)
        act(items, MON - timedelta(days=2), 160)
        act(items, MON - timedelta(days=1), 130)
        wk = self.coach.week(items, MON, s)
        m = self.day(wk, 0)
        if self.day(base, 0)["cat"] in ("limiar", "vo2", "sweetspot"):
            self.assertTrue(m["changed"])
            moved = [d for d in wk["days"] if d["note"].startswith("recebe")]
            if moved:
                self.assertGreaterEqual(date.fromisoformat(moved[0]["date"]), MON + timedelta(days=2))
                self.assertIn("passa para", m["reason"])
            else:
                self.assertIn("fica de fora", m["reason"])


class WorkoutsTest(unittest.TestCase):
    def test_generated_fit_the_time_and_the_category(self):
        for sport in ("bike", "run", "row"):
            for cat in ("recuperacao", "resistencia", "longa", "tempo", "sweetspot", "limiar", "vo2", "abertura"):
                for minutes in (45, 60, 90):
                    w = C.generate(cat, sport, minutes, "2026-12-14")
                    w.validate()
                    est = estimate(w, Context(sport))
                    self.assertLess(abs(est["seconds"] / 60 - minutes), 0.12 * minutes, (sport, cat, minutes))
                    want = "resistencia" if cat == "longa" else cat
                    self.assertEqual(C.classify(w), want, (sport, cat, minutes, w.name))
                    self.assertTrue(w.id.startswith(C.PLAN_PREFIX))
                    self.assertEqual(w.mode, "manual" if sport == "run" else "erg")

    def test_library_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = Library(Path(tmp), seed=False)
            mine = Workout("O meu limiar", "bike", "erg", [Block("warmup", dur=600, lo=55, hi=75),
                                                           Repeat(3, [Block(dur=720, lo=98), Block("rest", dur=240, lo=55)]),
                                                           Block("cooldown", dur=300, lo=50)])
            lib.save(mine)
            coach = C.Coach(Path(tmp) / "plano.json", library=lib)
            got = coach.workout_for({"cat": "limiar", "sport": "bike", "minutes": 60, "date": "2026-12-14"},
                                    lambda sp: Context(sp))
            self.assertEqual((got["source"], got["workout"].id), ("biblioteca", mine.id))
            got = coach.workout_for({"cat": "vo2", "sport": "bike", "minutes": 60, "date": "2026-12-14"},
                                    lambda sp: Context(sp))
            self.assertEqual(got["source"], "gerado")
            self.assertIsNone(coach.workout_for({"cat": "livre", "sport": "bike", "minutes": 60}, lambda sp: Context(sp)))


class CoachInGameTest(unittest.TestCase):
    def test_plan_today_and_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            bench = Bench(lambda log: SimBackend(log, period=3600), tmp, home=tmp)
            game = Game(bench, Path(tmp), world=world())
            game._ensure_loop = lambda: None
            httpd = serve(game, 0)
            base = f"http://127.0.0.1:{httpd.server_address[1]}"

            def post(path, data):
                req = urllib.request.Request(base + path, json.dumps(data).encode(), {"Content-Type": "application/json"})
                with urllib.request.urlopen(req) as r:
                    return json.loads(r.read())["result"]
            try:
                with urllib.request.urlopen(base + "/api/jogo/plano") as r:
                    v = json.loads(r.read())
                self.assertFalse(v["configured"])
                self.assertEqual(len(v["week"]["days"]), 7)
                every = {str(i): 60 for i in range(7)}                 # todos os dias com tempo: hoje tem treino
                v = post("/api/jogo/plano", {"settings": {"sport": "bike", "sports": ["bike"], "days": every,
                                                           "free_play": False, "gym_per_week": 1}})
                self.assertTrue(v["configured"])
                self.assertTrue(json.loads((Path(tmp) / "plano.json").read_text(encoding="utf-8"))["started"])
                today = v["today"]
                self.assertIsNotNone(today["cat"])
                self.assertTrue(today.get("title"))
                r = post("/api/jogo/plano/hoje", {})
                self.assertEqual(r["sport"], "bike")
                self.assertFalse(r["free"])
                ids = [w.id for w in bench.desk.library.all()]
                self.assertIn(r["workout"], ids)
                # um treino antigo do plano sai da biblioteca quando entra o de hoje
                old = C.generate("vo2", "bike", 60, "2020-01-06")
                bench.desk.library.save(old)
                r = post("/api/jogo/plano/hoje", {})
                ids = [w.id for w in bench.desk.library.all()]
                self.assertNotIn(old.id, ids)
                st = game.start("Cais do Sodré", "teclado", 0.5, "bike", workout_id=r["workout"])
                self.assertEqual(st["training"]["name"], r["title"])
                game.stop()
                with self.assertRaises(urllib.error.HTTPError):
                    post("/api/jogo/plano", {"settings": {"days": {str(i): 0 for i in range(7)}}})
            finally:
                game.close()
                httpd.shutdown()
                httpd.server_close()
                bench.backend.close()
                bench.recorder.close()          # no Windows, um ficheiro aberto não deixa apagar a pasta


if __name__ == "__main__":
    unittest.main()
