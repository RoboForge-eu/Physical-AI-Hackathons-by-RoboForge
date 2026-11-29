"""KERN-DATEI · BabyROS (Zenoh) als Rueckgrat zwischen Harness, Teams und Coding-Agents.

Aufbau (wie ROS, nur Python):

  Harness (ros.py)  ── Dienste ──►  roboforge/dienst/<skill>      z. B. roboforge/dienst/arm/ablegen
                    ── Themen ───►  roboforge/zustand                Arme, Status, Sitzung (1 Hz)
                                    roboforge/arm/<arm>/gelenke      Gelenkstellung j1..j6 (10 Hz)
                                    roboforge/arm/<arm>/kamera/<k>   JPEG-Bild (5 Hz)
                                    roboforge/platz/<nr>/kamera      freie Kameras, z. B. OAK-D Lite (5 Hz)
  Teams, Agents     ◄── RosClient (hier) oder eigene babyros.node.* Knoten unter team/<team>/...

Sicherheit:
  - Zenoh lauscht nur auf diesem Rechner (tcp/127.0.0.1:7447), keine automatische Suche im Netz
    (multicast aus). Andere Teams im selben WLAN sehen diesen Roboter nicht.
  - Alle Aufrufe ueber BabyROS zaehlen als "agent": Bewegungen nur in einer vor Ort freigegebenen
    Arbeitssitzung, Befehle der App (station.*, sitzung.freigeben ...) sind gesperrt.
  - Stop geht immer: Dienst roboforge/dienst/arm/ablegen oder roboforge/dienst/notablage.

Die Web-App (plattform/) spricht weiter ueber die lokale Harness-Schnittstelle (kern_api.py) mit dem
Harness: sie ist die Bedienung des Menschen vor Ort. Ohne BabyROS (z. B. Python 3.13) faellt RosClient
auf diese Schnittstelle zurueck.
"""
import base64, json, os, sys, threading, time
from concurrent.futures import ThreadPoolExecutor

PORT = int(os.environ.get("RF_BABYROS_PORT", "7447"))
WURZEL = "roboforge"
QUELLE = "agent"            # Rechte aller BabyROS-Aufrufe (siehe ki/skills.py)
_lock = threading.Lock()
_rolle = None


from ros_client import RosError, RosNotConnected      # dieselben Fehler wie die lokale Schnittstelle  # noqa: E402


def verfuegbar():
    try:
        import babyros, zenoh  # noqa: F401
        return True
    except Exception:
        return False


def _leiser():
    """BabyROS schreibt viel ins Terminal (loguru). Nur Fehler zeigen."""
    try:
        from loguru import logger
        logger.remove()
        if sys.stderr is not None:
            logger.add(sys.stderr, level=os.environ.get("RF_BABYROS_LOG", "ERROR"))
    except Exception:
        pass


def konfigurieren(harness=False):
    """Zenoh-Sitzung dieses Prozesses einstellen (vor dem ersten Knoten aufrufen; mehrfach ok).
    Harness: lauscht auf 127.0.0.1:PORT. Alle anderen: verbinden sich dorthin."""
    global _rolle
    import zenoh
    from babyros import node
    with _lock:
        if _rolle is not None:
            return
        _leiser()
        c = zenoh.Config()
        c.insert_json5("mode", '"peer"')
        eigen = f"tcp/127.0.0.1:{PORT}" if harness else "tcp/127.0.0.1:0"
        c.insert_json5("listen/endpoints", json.dumps([eigen]))
        c.insert_json5("connect/endpoints", json.dumps([] if harness else [f"tcp/127.0.0.1:{PORT}"]))
        c.insert_json5("scouting/multicast/enabled", "false")
        c.insert_json5("timestamping/enabled", "true")
        node.SessionManager.set_session_config(c)
        _rolle = "harness" if harness else "knoten"


def thema(*teile):
    return "/".join(str(t).strip("/") for t in teile if str(t))


def dienst_thema(skill):
    """'arm.ablegen' -> 'roboforge/dienst/arm/ablegen'"""
    return thema(WURZEL, "dienst", *skill.split("."))


def json_sicher(obj):
    """BabyROS schickt dicts als JSON. Alles andere (Zahlen aus numpy, Pfade ...) wird Text."""
    return json.loads(json.dumps(obj, default=str))


def _server_klasse():
    """Server, der jede Anfrage in einem eigenen Thread beantwortet. Der normale babyros.node.Server
    arbeitet Anfragen nacheinander ab: ein Modell, das 15 s faehrt, wuerde alle anderen Aufrufe aufhalten."""
    from babyros import node
    pool = ThreadPoolExecutor(max_workers=16, thread_name_prefix="babyros-dienst")

    class ParallelServer(node.Server):
        def _handle_request(self, query):
            try:
                daten = None
                if query.payload is not None:
                    daten = self._codec.decode(query.payload.to_bytes(), query.attachment.to_bytes())
            except Exception as exc:
                query.reply_err(f"Anfrage nicht lesbar: {exc}".encode())
                return

            def antworten():
                try:
                    payload, anhang = self._codec.encode(self._callback(daten))
                    query.reply(self._topic, payload, attachment=anhang)
                except Exception as exc:
                    query.reply_err(str(exc).encode())
                finally:
                    try:
                        query.drop()
                    except Exception:
                        pass
            pool.submit(antworten)

    return ParallelServer


# ----------------------------------------------------------------------------------------- Harness-Seite
class HarnessKnoten:
    """Laeuft im Harness: jeder erlaubte Skill wird ein BabyROS-Dienst, Zustand und Bilder werden Themen."""

    TAKT_ZUSTAND, TAKT_GELENKE, TAKT_BILD = 1.0, 0.1, 0.2

    def __init__(self, registry, lab=None, log=print):
        self.registry, self.lab, self.log = registry, lab, log
        self.knoten, self.pubs = [], {}
        self.stop = threading.Event()

    def _aufruf(self, name, anfrage):
        anfrage = anfrage if isinstance(anfrage, dict) else {}
        args = anfrage.get("args", anfrage)            # {"args": {...}} oder direkt die Argumente
        try:
            if name == "skills.liste":
                ergebnis = self.registry.tool_schemas(source=QUELLE)
            else:
                ergebnis = self.registry.call(name, args or {}, source=QUELLE)
            return {"ok": True, "result": json_sicher(ergebnis)}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def start(self):
        from babyros import node
        konfigurieren(harness=True)
        Server = _server_klasse()
        # ein Dienst fuer alles (Name im Auftrag) ...
        self.knoten.append(Server(thema(WURZEL, "skill"), lambda a: self._aufruf(
            str((a or {}).get("name", "")), (a or {}).get("args") or {}), compression=None))
        # ... und je Skill ein eigener Dienst (sichtbar mit `babyros list`)
        for name, s in self.registry.skills.items():
            if s.agent_ok:
                self.knoten.append(Server(dienst_thema(name), lambda a, n=name: self._aufruf(n, a), compression=None))
        self.knoten.append(Server(dienst_thema("skills.liste"), lambda a: self._aufruf("skills.liste", a),
                                  compression=None))
        threading.Thread(target=self._themen, daemon=True, name="babyros-themen").start()
        self.log(f"BabyROS: {len(self.knoten)} Dienste auf tcp/127.0.0.1:{PORT}")
        return self

    def _pub(self, name):
        from babyros import node
        p = self.pubs.get(name)
        if p is None:
            p = self.pubs[name] = node.Publisher(topic=name, compression=None)
        return p

    def _lies(self, name, **args):
        try:
            return self.registry.call(name, args, source="lokal")     # nur lesende Skills
        except Exception:
            return None

    def _themen(self):
        import numpy as np
        naechst = {"zustand": 0.0, "gelenke": 0.0, "bild": 0.0}
        while not self.stop.is_set():
            jetzt = time.monotonic()
            try:
                if jetzt >= naechst["zustand"]:
                    naechst["zustand"] = jetzt + self.TAKT_ZUSTAND
                    arme = self._lies("arme.liste") or []
                    plaetze = self._lies("kamera.plaetze") or []
                    self._pub(thema(WURZEL, "zustand")).publish(json_sicher(
                        {"zeit": time.time(), "arme": arme, "kamera_plaetze": plaetze}))
                    self._arme = [a["arm"] for a in arme]
                    self._freie = [p["platz"] for p in plaetze if p.get("arm") is None]
                    self._kameras = {a["arm"]: a.get("kameras") or [] for a in arme}
                if jetzt >= naechst["gelenke"]:
                    naechst["gelenke"] = jetzt + self.TAKT_GELENKE
                    for arm in getattr(self, "_arme", []):
                        st = self._lies("arm.stellung", arm=arm)
                        if st and st.get("stellung") is not None:
                            self._pub(thema(WURZEL, "arm", arm, "gelenke")).publish(
                                json_sicher({"zeit": time.time(), "stellung": st["stellung"]}))
                if jetzt >= naechst["bild"]:
                    naechst["bild"] = jetzt + self.TAKT_BILD
                    for arm, kams in getattr(self, "_kameras", {}).items():
                        for k in kams:
                            b = self._lies("kamera.bild", arm=arm, kamera=k, breite=640)
                            if b:
                                self._pub(thema(WURZEL, "arm", arm, "kamera", k)).publish(
                                    {"jpeg": np.frombuffer(base64.b64decode(b["jpeg_base64"]), np.uint8),
                                     "zeit": np.float64(time.time())})
                    for nr in getattr(self, "_freie", []):
                        b = self._lies("kamera.platz_bild", platz=nr, breite=640)
                        if b:
                            self._pub(thema(WURZEL, "platz", nr, "kamera")).publish(
                                {"jpeg": np.frombuffer(base64.b64decode(b["jpeg_base64"]), np.uint8),
                                 "zeit": np.float64(time.time())})
            except Exception as exc:
                self.log(f"BabyROS-Themen: {exc}")
                time.sleep(1)
            self.stop.wait(0.02)

    def beenden(self):
        self.stop.set()
        for k in self.knoten + list(self.pubs.values()):
            try:
                k.delete()
            except Exception:
                pass


def harness_starten(registry, lab=None, log=print):
    """Aus ros.py: startet die BabyROS-Knoten, wenn BabyROS installiert ist. Sonst None."""
    if not verfuegbar():
        log("BabyROS nicht installiert (pip install babyros, Python 3.11/3.12) - nur lokale Schnittstelle")
        return None
    return HarnessKnoten(registry, lab, log).start()


# ------------------------------------------------------------------------------------------ Team-Seite
class RosClient:
    """Verbindung zum Harness ueber BabyROS. Gleiche Bedienung wie ros_client.RosClient:

        from rf_babyros import RosClient
        ros = RosClient("team-blue")
        ros.call("arme.liste")
        ros.call("greifer.setzen", arm="follower", prozent=100)
        ros.bild("follower", "arm")               # neuestes Bild als JPEG-Bytes (Thema, ohne Aufruf)
        ros.abonnieren("roboforge/arm/follower/gelenke", print)

    Ist BabyROS nicht installiert, geht call() ueber die lokale Harness-Schnittstelle (WebSocket).
    """

    def __init__(self, modul="team", timeout=120):
        self.modul, self.timeout = modul, timeout
        self.babyros = verfuegbar()
        self._clients, self._subs, self._letzte = {}, {}, {}
        self._lock = threading.Lock()
        self._ws = None
        if self.babyros:
            konfigurieren()
        else:
            import ros_client
            self._ws = ros_client.RosClient(modul, timeout=timeout)

    def _client(self, timeout):
        from babyros import node
        key = round(float(timeout), 1)
        with self._lock:
            c = self._clients.get(key)
            if c is None:
                c = self._clients[key] = node.Client(topic=thema(WURZEL, "skill"), timeout=key, compression=None)
            return c

    def call(self, name, /, timeout=None, **args):
        """Skill aufrufen. Fehler des Harness kommen als RosError."""
        if self._ws is not None:
            return self._ws.call(name, timeout=timeout, **args)
        t = timeout or self.timeout
        antworten = self._client(t).request({"name": name, "args": json_sicher(args), "modul": self.modul})
        if not antworten:
            raise RosNotConnected(f"Keine Antwort vom Harness auf {name} (laeuft er? BabyROS-Port {PORT})")
        a = antworten[0]
        if not isinstance(a, dict) or not a.get("ok"):
            raise RosError((a or {}).get("error") if isinstance(a, dict) else str(a))
        return a.get("result")

    def tools(self):
        return self.call("skills.liste")

    def connected(self):
        try:
            self.call("zeit", timeout=3)
            return True
        except RosError:
            return False

    # --- Themen ---
    def abonnieren(self, name, callback):
        """Thema abonnieren; callback(daten) laeuft in einem eigenen Thread."""
        if not self.babyros:
            raise RosError("Themen brauchen BabyROS (pip install babyros)")
        from babyros import node
        sub = node.Subscriber(topic=name, callback=callback)
        self._subs[name] = sub
        return sub

    def letzte(self, name, warten=2.0):
        """Neueste Nachricht eines Themas (abonniert beim ersten Mal und wartet kurz)."""
        if name not in self._subs:
            self.abonnieren(name, lambda d, n=name: self._letzte.__setitem__(n, d))
        ende = time.monotonic() + warten
        while name not in self._letzte and time.monotonic() < ende:
            time.sleep(0.02)
        return self._letzte.get(name)

    def bild(self, arm, kamera, warten=2.0):
        """Neuestes Kamerabild als JPEG-Bytes. Ohne BabyROS: ueber den Skill kamera.bild."""
        if not self.babyros:
            return base64.b64decode(self.call("kamera.bild", arm=arm, kamera=kamera, breite=640)["jpeg_base64"])
        d = self.letzte(thema(WURZEL, "arm", arm, "kamera", kamera), warten)
        if d is None:
            raise RosError(f"Kein Bild auf roboforge/arm/{arm}/kamera/{kamera}")
        return bytes(d["jpeg"])

    def gelenke(self, arm, warten=2.0):
        d = self.letzte(thema(WURZEL, "arm", arm, "gelenke"), warten) if self.babyros else self.call("arm.stellung", arm=arm)
        return (d or {}).get("stellung")

    def close(self):
        for k in list(self._clients.values()) + list(self._subs.values()):
            try:
                k.delete()
            except Exception:
                pass
        self._clients.clear()
        self._subs.clear()
        if self._ws is not None:
            self._ws.close()


def themen(muster="**", zeit=1.5):
    """Alle gerade aktiven BabyROS-Knoten: [(art, thema)], z. B. ('publisher', 'roboforge/zustand')."""
    from babyros import node
    konfigurieren()
    out = []
    for online, key in node.list_topics(key_expr=muster, watch=False, timeout=zeit):
        if online:
            teile = key.split("/", 2)
            if len(teile) == 3:
                out.append((teile[1], teile[2]))
    return sorted(set(out))
