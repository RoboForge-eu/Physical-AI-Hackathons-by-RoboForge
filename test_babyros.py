"""BabyROS-Bruecke (rf_babyros.py) und Agent-Werkzeug (roboter.py) ohne echten Arm.
Laeuft nur, wenn BabyROS installiert ist (Python 3.11/3.12); sonst uebersprungen."""
import base64, io, json, os, threading, time, unittest
from contextlib import redirect_stdout

os.environ.setdefault("RF_BABYROS_PORT", "7461")      # nicht der Port eines laufenden Harness

import rf_babyros
from ki.skills import Registry

JPEG = base64.b64decode("/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AVN//2Q==")


def test_registry():
    reg = Registry()
    sitzung = {"follower": False}
    reg.move_allowed = lambda skill, args, source: source == "lokal" or sitzung.get(args.get("arm"), False)
    reg.sitzung = sitzung
    b64 = base64.b64encode(JPEG).decode()
    reg.skill("zeit", "Uhrzeit")(lambda: {"zeit": time.time()})
    reg.skill("arme.liste", "Arme")(lambda: [{"arm": "follower", "kameras": ["arm"], "status": "bereit"}])
    reg.skill("kamera.plaetze", "Plaetze")(lambda: [{"platz": 0, "arm": "follower"}, {"platz": 2, "arm": None}])
    reg.skill("arm.stellung", "Stellung", {"arm": {"type": "string"}}, ["arm"])(lambda arm: {"stellung": [2047] * 6})
    reg.skill("kamera.bild", "Bild", {"arm": {}, "kamera": {}, "breite": {}}, ["arm", "kamera"])(
        lambda arm, kamera, breite=480: {"jpeg_base64": b64})
    reg.skill("kamera.platz_bild", "Platzbild", {"platz": {}, "breite": {}}, ["platz"])(
        lambda platz, breite=640: {"jpeg_base64": b64})
    reg.skill("warte", "Wartet", {"sekunden": {"type": "number"}}, ["sekunden"])(
        lambda sekunden: (time.sleep(sekunden), {"ok": True})[1])
    reg.skill("greifer.setzen", "Greifer", {"arm": {}, "prozent": {}}, ["arm", "prozent"], moves=True)(
        lambda arm, prozent: {"prozent": prozent})
    reg.skill("sitzung.freigeben", "Nur Mensch", {"arm": {}}, ["arm"], agent_ok=False)(lambda arm: {"frei": True})
    return reg


@unittest.skipUnless(rf_babyros.verfuegbar(), "BabyROS nicht installiert")
class BabyRosTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = test_registry()
        cls.knoten = rf_babyros.HarnessKnoten(cls.reg, log=lambda m: None).start()
        cls.ros = rf_babyros.RosClient("test", timeout=10)
        time.sleep(1.0)

    @classmethod
    def tearDownClass(cls):
        cls.ros.close()
        cls.knoten.beenden()

    def test_aufruf_und_fehler(self):
        self.assertEqual(self.ros.call("arme.liste")[0]["arm"], "follower")
        with self.assertRaises(rf_babyros.RosError):
            self.ros.call("gibt.es.nicht")

    def test_bewegung_nur_mit_sitzung(self):
        with self.assertRaisesRegex(rf_babyros.RosError, "Freigabe"):
            self.ros.call("greifer.setzen", arm="follower", prozent=50)
        self.reg.sitzung["follower"] = True
        try:
            self.assertEqual(self.ros.call("greifer.setzen", arm="follower", prozent=50)["prozent"], 50)
        finally:
            self.reg.sitzung["follower"] = False

    def test_menschen_befehle_gesperrt(self):
        with self.assertRaisesRegex(rf_babyros.RosError, "Mensch"):
            self.ros.call("sitzung.freigeben", arm="follower")
        namen = [s["name"] for s in self.ros.tools()]
        self.assertIn("zeit", namen)
        self.assertNotIn("sitzung.freigeben", namen)

    def test_dienst_je_skill(self):
        from babyros import node
        c = node.Client(topic=rf_babyros.dienst_thema("arm.stellung"), timeout=5, compression=None)
        try:
            a = c.request({"arm": "follower"})[0]
        finally:
            c.delete()
        self.assertEqual(a["result"]["stellung"], [2047] * 6)

    def test_parallel(self):
        t, fertig = time.time(), []
        ths = [threading.Thread(target=lambda: fertig.append(self.ros.call("warte", sekunden=1.5))) for _ in range(6)]
        for th in ths:
            th.start()
        for th in ths:
            th.join()
        self.assertEqual(len(fertig), 6)
        self.assertLess(time.time() - t, 4.0)          # nacheinander waeren es 9 s

    def test_themen(self):
        self.assertEqual(self.ros.bild("follower", "arm"), JPEG)
        self.assertEqual(self.ros.gelenke("follower"), [2047] * 6)
        z = self.ros.letzte("roboforge/zustand")
        self.assertEqual(z["arme"][0]["arm"], "follower")
        self.assertIsNotNone(self.ros.letzte("roboforge/platz/2/kamera"))

    def test_roboter_werkzeug(self):
        import roboter
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(roboter.main(["call", "greifer.setzen", "arm=follower", "prozent=10"]), 1)
            self.assertEqual(roboter.main(["call", "arm.stellung", '{"arm": "follower"}']), 0)
        self.assertIn("2047", out.getvalue())
        ziel = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", "test_roboter_bild.jpg")
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(roboter.main(["bild", "follower", "arm", "--datei", ziel]), 0)
        with open(json.loads(out.getvalue())["datei"], "rb") as f:
            self.assertEqual(f.read(), JPEG)
        os.remove(ziel)


if __name__ == "__main__":
    unittest.main()
