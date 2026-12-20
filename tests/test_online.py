"""O online: o servidor (quem está perto, conversas, desafios) e o jogo ligado a ele."""
import json
import tempfile
import time
import unittest
from pathlib import Path

from ergquest.bench.backend import SimBackend
from ergquest.bench.core import Bench
from ergquest.play.game import Game
from ergquest.play.online import DAILY_XP, OnlineClient, OnlineError, server_url
from ergquest.server.http import serve_hub
from ergquest.server.hub import Hub, HubError

try:                                                       # pytest (pacote) ou unittest discover (pasta)
    from .test_play import world
except ImportError:
    from test_play import world

T0 = 1_000_000.0


class Clock:
    def __init__(self):
        self.t = T0

    def __call__(self):
        return self.t


def spot(hub, pid, tok, x=0.0, y=0.0, sport="bike", city="lisboa", **kw):
    return hub.presence(pid, tok, {"sport": sport, "city": city, "x": x, "y": y, "z": 0, "level": 1, **kw})


class HubTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.hub = Hub(clock=self.clock)
        self.p = {}
        for name in ("Ana", "Bruno", "Carla"):
            r = self.hub.hello(None, None, name)
            self.p[name] = (r["id"], r["token"])

    def at(self, name, **kw):
        return spot(self.hub, *self.p[name], **kw)

    def id(self, name):
        return self.p[name][0]

    def sprint(self, invite=("Bruno",), mode="1v1", **kw):
        spec = {"kind": "sprint", "mode": mode, "when": "agora", "invite": [self.id(n) for n in invite],
                "config": {"start": {"name": "A"}, "finish": {"name": "B"}}, **kw}
        return self.hub.create(*self.p["Ana"], spec)

    def go(self, c, names=("Ana", "Bruno")):
        for n in names[1:]:
            self.hub.respond(*self.p[n], c["id"], True)
        self.clock.t = c["start_at"] + 1
        for n in names:
            self.at(n)
        return self.hub.challenges[c["id"]]

    def test_identity(self):
        with self.assertRaises(HubError):
            self.hub.hello(None, None, "ana")                   # nomes únicos (sem contar maiúsculas)
        with self.assertRaises(HubError):
            self.hub.presence(self.id("Ana"), "errado", {})
        r = self.hub.hello(self.id("Ana"), self.p["Ana"][1], "Ana Sofia")
        self.assertIsNone(r["token"])
        self.assertEqual(self.hub.players[self.id("Ana")]["name"], "Ana Sofia")

    def test_nearby_is_same_city_within_1km_and_online(self):
        self.at("Ana", x=0, y=0)
        self.at("Bruno", x=600, y=600)                          # 849 m
        self.at("Carla", x=900, y=900)                          # 1273 m
        near = self.at("Ana", x=0, y=0)["nearby"]
        self.assertEqual([b["name"] for b in near], ["Bruno"])
        self.assertEqual(near[0]["d_m"], 849)
        self.assertTrue(near[0]["open_challenges"] and near[0]["open_chat"] and near[0]["same_sport"])
        self.at("Bruno", x=10, y=0, sport="run", open_challenges=False)
        b = self.at("Ana")["nearby"][0]
        self.assertFalse(b["open_challenges"])
        self.assertFalse(b["same_sport"])
        self.clock.t += 30                                       # sem notícias há 30 s: já não está online
        self.assertEqual(self.at("Ana")["nearby"], [])
        self.at("Bruno", x=10, y=0, city="porto")
        self.assertEqual(self.at("Ana")["nearby"], [])

    def test_chat_is_kept_for_both_and_respects_closed(self):
        self.hub.send(*self.p["Ana"], self.id("Bruno"), "Olá!")
        self.clock.t += 1
        self.hub.send(*self.p["Bruno"], self.id("Ana"), "Viva")
        self.assertEqual([m["text"] for m in self.hub.conversation(*self.p["Ana"], self.id("Bruno"))], ["Olá!", "Viva"])
        msgs = self.at("Bruno", after=0)["messages"]
        self.assertEqual(len(msgs), 2)
        self.assertEqual(self.at("Bruno", after=msgs[0]["at"])["messages"][0]["text"], "Viva")
        self.at("Carla", open_chat=False)
        with self.assertRaises(HubError):
            self.hub.send(*self.p["Ana"], self.id("Carla"), "?")

    def test_create_rules(self):
        self.at("Ana")
        self.at("Bruno", x=100)
        with self.assertRaises(HubError):                        # pelo menos 2 min
            self.sprint(start_at=T0 + 60)
        with self.assertRaises(HubError):                        # 1 contra 1: um adversário
            self.sprint(invite=("Bruno", "Carla"))
        with self.assertRaises(HubError):                        # ao momento: a Carla não está perto
            self.sprint(invite=("Carla",))
        self.at("Bruno", x=100, sport="run")
        with self.assertRaises(HubError):                        # ao momento: o mesmo desporto
            self.sprint()
        self.at("Bruno", x=100, open_challenges=False)
        with self.assertRaises(HubError):
            self.sprint()
        self.at("Bruno", x=100, open_challenges=True)
        c = self.sprint()
        self.assertEqual(c["status"], "agendado")
        self.assertGreaterEqual(c["start_at"], T0 + 120 - 1)
        # agendado: qualquer atleta, de qualquer sítio e desporto
        c2 = self.hub.create(*self.p["Ana"], {"kind": "crit", "mode": "1v1", "when": "agendado", "start_at": T0 + 86400,
                                              "invite": [self.id("Carla")], "sport": "bike",
                                              "config": {"laps": 5, "venue": "cr-parque"}})
        self.assertEqual(c2["when"], "agendado")
        with self.assertRaises(HubError):
            self.hub.create(*self.p["Ana"], {"kind": "crit", "when": "agendado", "start_at": T0 + 600,
                                             "invite": [self.id("Carla")], "config": {"laps": 0, "venue": "x"}})

    def test_sprint_first_wins_and_late_time_is_kept(self):
        self.at("Ana")
        self.at("Bruno", x=50)
        c = self.sprint()
        self.assertEqual(self.hub.listing(*self.p["Bruno"])["invites"][0]["id"], c["id"])
        live = self.go(c)
        self.assertEqual(live["status"], "a_decorrer")
        self.assertEqual(self.at("Ana")["live"]["riders"][0]["name"], "Bruno")
        self.hub.event(*self.p["Bruno"], c["id"], {"type": "chegou", "t": 95.0})
        r = self.hub.challenges[c["id"]]["result"]
        self.assertEqual(r["winner_name"], "Bruno")
        self.assertEqual(r["xp"], {self.id("Bruno"): 100, self.id("Ana"): 20})
        self.hub.event(*self.p["Ana"], c["id"], {"type": "chegou", "t": 120.5})   # depois do fim: fica guardado
        row = self.hub.challenges[c["id"]]["result"]["ranking"][1]
        self.assertEqual((row["name"], row["t"], row["late"]), ("Ana", 120.5, True))
        hist = self.hub.listing(*self.p["Ana"])["history"]
        self.assertEqual(hist[0]["id"], c["id"])
        self.assertIn(c["id"], self.at("Ana")["finished"])

    def test_crit_waits_for_everyone_or_the_grace(self):
        self.at("Ana")
        self.at("Bruno", x=50)
        self.at("Carla", x=80)
        c = self.hub.create(*self.p["Ana"], {"kind": "crit", "mode": "grupo", "when": "agora",
                                             "invite": [self.id("Bruno"), self.id("Carla")],
                                             "config": {"laps": 3, "venue": "cr-parque"}})
        self.go(c, ("Ana", "Bruno", "Carla"))
        self.hub.event(*self.p["Carla"], c["id"], {"type": "fim", "t": 300})
        self.assertEqual(self.hub.challenges[c["id"]]["status"], "a_decorrer")       # os outros ainda correm
        self.hub.event(*self.p["Ana"], c["id"], {"type": "fim", "t": 320})
        self.hub.event(*self.p["Bruno"], c["id"], {"type": "desistiu"})
        r = self.hub.challenges[c["id"]]["result"]
        self.assertEqual([x["name"] for x in r["ranking"]], ["Carla", "Ana", "Bruno"])
        self.assertEqual(r["xp"][self.id("Carla")], 120)                              # 100 + 20 por cada extra
        self.assertEqual(r["xp"][self.id("Bruno")], 0)
        self.assertTrue(r["ranking"][2]["out"])

    def test_delivery_below_46_gives_the_win_to_the_next(self):
        self.at("Ana")
        self.at("Bruno", x=50)
        c = self.hub.create(*self.p["Ana"], {"kind": "entrega", "mode": "1v1", "when": "agora", "invite": [self.id("Bruno")],
                                             "config": {"start": {"name": "A"}, "shop": {"name": "Loja"}}})
        self.go(c)
        first = self.hub.event(*self.p["Bruno"], c["id"], {"type": "recolha"})
        second = self.hub.event(*self.p["Ana"], c["id"], {"type": "recolha"})
        self.assertTrue(first["granted"])
        self.assertFalse(second["granted"])
        with self.assertRaises(HubError):
            self.hub.event(*self.p["Ana"], c["id"], {"type": "entregue", "rating": 5})
        self.hub.event(*self.p["Bruno"], c["id"], {"type": "entregue", "rating": 4.4})
        r = self.hub.challenges[c["id"]]["result"]
        self.assertEqual(r["winner_name"], "Ana")
        self.assertIn("4,6", r["reason"])
        self.assertEqual(r["xp"][self.id("Bruno")], 0)

    def test_delivery_good_rating_wins(self):
        self.at("Ana")
        self.at("Bruno", x=50)
        c = self.hub.create(*self.p["Ana"], {"kind": "entrega", "mode": "1v1", "when": "agora", "invite": [self.id("Bruno")],
                                             "config": {"start": {"name": "A"}, "shop": {"name": "Loja"}}})
        self.go(c)
        self.hub.event(*self.p["Ana"], c["id"], {"type": "recolha"})
        self.hub.event(*self.p["Ana"], c["id"], {"type": "entregue", "rating": 4.8})
        self.assertEqual(self.hub.challenges[c["id"]]["result"]["winner_name"], "Ana")

    def test_cancel_and_no_show(self):
        self.at("Ana")
        self.at("Bruno", x=50)
        c = self.sprint()
        self.hub.respond(*self.p["Bruno"], c["id"], False)                           # recusar um 1v1 cancela
        self.assertEqual(self.hub.challenges[c["id"]]["status"], "cancelado")
        c = self.sprint()
        self.clock.t = c["start_at"] + 1
        self.at("Ana")
        self.assertEqual(self.hub.challenges[c["id"]]["status"], "cancelado")         # ninguém aceitou a tempo
        self.at("Bruno", x=50)
        c = self.sprint(start_at=self.clock.t + 130)
        self.hub.respond(*self.p["Bruno"], c["id"], True)
        self.clock.t = c["start_at"] + 1
        self.at("Ana")                                                               # o Bruno não aparece
        self.clock.t += 200
        self.at("Ana")
        r = self.hub.challenges[c["id"]]["result"]
        self.assertEqual(r["winner_name"], "Ana")
        self.assertEqual(r["xp"][self.id("Bruno")], 0)

    def test_open_group_join(self):
        self.at("Ana")
        c = self.hub.create(*self.p["Ana"], {"kind": "sprint", "mode": "grupo", "open": True, "when": "agendado",
                                             "start_at": T0 + 3600, "config": {"start": {"name": "A"}, "finish": {"name": "B"}}})
        self.at("Carla")
        self.assertEqual(self.hub.listing(*self.p["Carla"])["open"][0]["id"], c["id"])
        self.hub.join(*self.p["Carla"], c["id"])
        self.assertEqual(self.hub.listing(*self.p["Carla"])["mine"][0]["id"], c["id"])

    def test_saves_and_loads_without_positions(self):
        with tempfile.TemporaryDirectory() as tmp:
            hub = Hub(tmp, clock=self.clock)
            r = hub.hello(None, None, "Dora")
            spot(hub, r["id"], r["token"], x=5, y=6)
            hub.save()
            data = json.loads((Path(tmp) / "hub.json").read_text(encoding="utf-8"))
            self.assertNotIn("x", data["players"][r["id"]])
            self.assertNotIn(r["token"], json.dumps(data))                            # só o hash do segredo
            again = Hub(tmp, clock=self.clock)
            self.assertEqual(again.hello(r["id"], r["token"], "Dora")["id"], r["id"])


class ClientTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.hub = Hub(clock=self.clock)
        self.httpd = serve_hub(self.hub, port=0, host="127.0.0.1")
        self.url = f"127.0.0.1:{self.httpd.server_address[1]}"
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    def client(self, name):
        c = OnlineClient(Path(self.tmp.name) / name, clock=self.clock)
        c.connect(self.url, name)
        return c

    def test_server_url(self):
        self.assertEqual(server_url("192.168.1.20"), "http://192.168.1.20:8790")
        self.assertEqual(server_url("https://eq.example.pt:443/"), "https://eq.example.pt:443")
        with self.assertRaises(OnlineError):
            server_url(" ")

    def test_chat_copy_and_daily_xp_cap(self):
        a, b = self.client("Ana"), self.client("Bruno")
        here = {"sport": "bike", "city": "lisboa", "x": 0.0, "y": 0.0}
        a.sync(here)
        b.sync(here)
        self.assertEqual([p["name"] for p in a.sync(here)["nearby"]], ["Bruno"])
        a.send(b.me, "Olá")
        b.sync(here)
        self.assertEqual(b.unread(), {a.me: 1})
        self.assertEqual(json.loads((Path(self.tmp.name) / "Bruno" / "conversas.json").read_text(encoding="utf-8"))[a.me][0]["text"], "Olá")
        b.conversation(a.me)
        self.assertEqual(b.unread(), {})
        # três vitórias no mesmo dia: só 200 XP contam
        given = []
        for i in range(3):
            c = a.create({"kind": "sprint", "mode": "1v1", "when": "agora", "invite": [b.me],
                          "config": {"start": {"name": "A"}, "finish": {"name": "B"}}})
            b.act("responder", c["id"], accept=True)
            self.clock.t = c["start_at"] + 1
            a.sync(here)
            b.sync(here)
            a.queue(c["id"], {"type": "chegou", "t": 60})
            a.sync(here)
            a.sync(here)
            given += [xp for _, xp in a.xp_to_apply()]
        self.assertEqual(given, [100, 100, 0])
        self.assertEqual(a.view()["xp_today"], DAILY_XP)
        self.assertEqual(len(a.history["challenges"]), 3)
        self.assertEqual(a.xp_to_apply(), [])                                         # cada desafio só uma vez


class GameOnlineTest(unittest.TestCase):
    """Dois jogos ligados ao mesmo servidor: um sprint e uma entrega do princípio ao fim."""

    def setUp(self):
        self.clock = Clock()
        self.hub = Hub(clock=self.clock)
        self.httpd = serve_hub(self.hub, port=0, host="127.0.0.1")
        url = f"127.0.0.1:{self.httpd.server_address[1]}"
        self.tmp = tempfile.TemporaryDirectory()
        self.games, self.benches = [], []
        for name in ("Ana", "Bruno"):
            home = Path(self.tmp.name) / name
            bench = Bench(lambda log: SimBackend(log, period=3600), str(home), home=str(home))
            g = Game(bench, home, world=world(), clock=self.clock)
            g.close()
            g.online = OnlineClient(home, clock=self.clock)
            g.online_connect({"server": url, "name": name})
            g.start("Rossio", "teclado", sport="bike")
            self.games.append(g)
            self.benches.append(bench)

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        for b in self.benches:
            b.backend.close()
            b.recorder.close()
        self.tmp.cleanup()

    def race(self, d, watts=(320, 160), until=None):
        A, B = self.games
        for g in self.games + self.games:                   # duas rondas: na primeira o Bruno ainda não tinha posição
            g.online_step()
        self.assertEqual([p["name"] for p in A.online_view()["nearby"]], ["Bruno"])
        c = A.online_create({**d, "mode": "1v1", "when": "agora", "in_min": 2, "invite": [B.online.me]})
        B.online_step()
        self.assertEqual(B.online_view()["invites"], 1)
        B.online.act("responder", c["id"], accept=True)
        for g in self.games:
            g.online_step()
            self.assertIsNotNone(g.online_view()["next"])
            g.challenge_enter(c["id"])
        self.assertTrue(A.challenge.frozen(A.online.server_now()))
        A.virtual_w, B.virtual_w = watts
        k = 0
        while self.clock.t < c["start_at"] + 3600:
            self.clock.t += 0.25
            k += 1
            for g in self.games:
                g.tick(self.clock.t)
            if k % 4 == 0:
                for g in self.games:
                    g.online_step()
            if self.hub.challenges[c["id"]]["status"] == "terminado" and (until is None or until()):
                break
        for g in self.games:
            g.online_step()
        return c, self.hub.challenges[c["id"]]

    def test_sprint(self):
        A, B = self.games
        c, h = self.race({"kind": "sprint", "start": "Rossio", "finish": "Praça do Comércio"},
                         until=lambda: B.challenge.phase == "acabou")
        r = h["result"]
        self.assertEqual(r["winner_name"], "Ana")
        self.assertEqual(r["ranking"][1]["name"], "Bruno")
        self.assertTrue(r["ranking"][1]["late"])                                       # o Bruno acabou a rota
        self.assertGreater(r["ranking"][1]["t"], r["ranking"][0]["t"])
        xp_before = A.player.xp["bike"]
        res = A.stop()
        self.assertTrue(res["challenge"]["won"])
        self.assertGreaterEqual(A.player.xp["bike"], xp_before)                          # o XP do desafio não se perde no fim da volta
        mine = A.online.history["mine"][c["id"]]
        self.assertTrue(mine["keyboard"])
        self.assertAlmostEqual(mine["finish_t"], r["ranking"][0]["t"], delta=1)
        self.assertIn(c["id"], A.online.cfg["applied"])

    def test_delivery(self):
        A, B = self.games
        c, h = self.race({"kind": "entrega", "start": "Rossio"},             # espera pela resposta à recolha do Bruno
                         until=lambda: B.challenge.phase not in ("loja", "recolha"))
        r = h["result"]
        self.assertEqual(r["winner_name"], "Ana")
        self.assertGreaterEqual(r["ranking"][0]["rating"], 4.6)
        self.assertEqual(h["holder"], A.online.me)
        self.assertEqual(B.challenge.phase, "fora")                                     # chegou à loja depois

    def test_own_crit_and_stop_counts_as_giving_up(self):
        A, B = self.games
        crit = A.crit_save({"place": "Marquês de Pombal", "lap_m": 1200, "name": "Volta do Marquês", "sport": "bike"})
        self.assertTrue(crit["id"].startswith("meu-"))
        self.assertGreater(crit["real_m"], 600)
        for g in self.games:
            g.online_step()
        c = A.online_create({"kind": "crit", "crit": crit["id"], "laps": 2, "mode": "1v1", "when": "agora",
                             "invite": [B.online.me]})
        B.online_step()
        B.online.act("responder", c["id"], accept=True)
        for g in self.games:
            g.online_step()
            g.challenge_enter(c["id"])
        self.assertEqual(B.ride.circuit.id, crit["id"])                                 # o crit da Ana, no jogo do Bruno
        self.clock.t = c["start_at"] + 5
        for g in self.games:
            g.tick(self.clock.t)
            g.online_step()
        with self.assertRaises(ValueError):
            B.pause(True)                                                                 # num desafio não há pausa
        B.stop()
        A.online_step()
        B.online_step()
        r = self.hub.challenges[c["id"]]["result"]
        self.assertEqual(r["winner_name"], "Ana")
        self.assertEqual(r["reason"], "os outros desistiram")


if __name__ == "__main__":
    unittest.main()
