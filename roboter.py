"""KERN-DATEI · Der Roboter fuer Coding-Agents (Claude Code, Codex, Cursor ...) und fuer das Terminal.

Ein Agent ruft das direkt in seinem Terminal auf - kein MCP, kein Extra-Server. Alles laeuft ueber
BabyROS (Zenoh) zum Harness, mit denselben Regeln wie ein Team-Programm (Bewegung nur in einer vor Ort
freigegebenen Arbeitssitzung; Stop geht immer).

  roboter skills [suchwort]                 Skills mit Beschreibung und Angaben
  roboter call <skill> [name=wert ...]      Skill aufrufen, z. B.  roboter call greifer.setzen arm=follower prozent=100
  roboter call <skill> '{"arm": "follower"}'   (Angaben auch als JSON)
  roboter zustand                           Arme, Sitzung, Kameras
  roboter bild [arm] [kamera] [--platz N] [--datei pfad.jpg]
                                            speichert ein Kamerabild; der Agent kann die Datei ansehen
  roboter gelenke [arm]                     Gelenkstellung j1..j6
  roboter themen [muster]                   aktive BabyROS-Themen und -Dienste
  roboter hoeren <thema> [--anzahl N]       Nachrichten eines Themas ausgeben
  roboter stop [arm]                        Arm ablegen (ohne arm: alle, Not-Ablage)
  roboter lauf <skript.py> [...]            eigenes Programm/Knoten starten (richtiges Python, Programmordner im Pfad)

Starten: Windows  roboter.cmd ...   macOS/Linux/Git-Bash  ./roboter ...   (nimmt die .venv dieses Ordners)
Ausgabe ist JSON (gut fuer Agents). Exit-Code 1 bei Fehlern.
"""
import json, os, sys, time

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)

import rf_babyros  # noqa: E402


def ausgeben(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=1, default=str))


def werte(teile):
    """['arm=follower', 'prozent=100'] oder ['{"arm": "follower"}'] -> dict"""
    if len(teile) == 1 and teile[0].lstrip().startswith("{"):
        return json.loads(teile[0])
    args = {}
    for t in teile:
        if "=" not in t:
            raise SystemExit(f"Angabe {t!r}: bitte name=wert")
        k, v = t.split("=", 1)
        try:
            args[k] = json.loads(v)
        except ValueError:
            args[k] = v
    return args


def schalter(teile, name, standard=None):
    if name in teile:
        i = teile.index(name)
        wert = teile[i + 1] if i + 1 < len(teile) else None
        del teile[i:i + 2]
        return wert
    return standard


def ein_arm(ros, arm):
    if arm:
        return arm
    arme = [a["arm"] for a in ros.call("arme.liste")]
    if len(arme) != 1:
        raise SystemExit(f"Bitte den Arm angeben: {arme}")
    return arme[0]


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "hilfe", "help"):
        print(__doc__)
        return 0
    befehl, rest = argv[0], list(argv[1:])
    if befehl == "lauf":                      # ohne Verbindung: das Skript verbindet sich selbst
        if not rest:
            raise SystemExit("roboter lauf <skript.py>")
        import subprocess
        env = dict(os.environ, PYTHONPATH=HIER + os.pathsep + os.environ.get("PYTHONPATH", ""), PYTHONUNBUFFERED="1")
        return subprocess.call([sys.executable, "-u", *rest], env=env)
    ros = rf_babyros.RosClient("agent-cli", timeout=float(os.environ.get("RF_TIMEOUT", "120")))
    try:
        if befehl == "skills":
            such = (rest[0] if rest else "").lower()
            ausgeben([{"name": s["name"], "beschreibung": s["description"],
                       "angaben": list(s["input_schema"]["properties"]), "pflicht": s["input_schema"]["required"]}
                      for s in ros.tools() if such in (s["name"] + s["description"]).lower()])
        elif befehl == "call":
            if not rest:
                raise SystemExit("roboter call <skill> [name=wert ...]")
            ausgeben(ros.call(rest[0], **werte(rest[1:])))
        elif befehl == "zustand":
            ausgeben({"arme": ros.call("arme.liste"), "kamera_plaetze": ros.call("kamera.plaetze")})
        elif befehl == "bild":
            platz = schalter(rest, "--platz")
            datei = schalter(rest, "--datei")
            if platz is not None:
                import base64
                jpg = base64.b64decode(ros.call("kamera.platz_bild", platz=int(platz), breite=640)["jpeg_base64"])
                name = f"platz{platz}"
            else:
                arm = ein_arm(ros, rest[0] if rest else None)
                kamera = rest[1] if len(rest) > 1 else "arm"
                jpg = ros.bild(arm, kamera)
                name = f"{arm}_{kamera}"
            datei = datei or os.path.join(os.getcwd(), "roboter_bilder", f"{name}_{time.strftime('%H%M%S')}.jpg")
            os.makedirs(os.path.dirname(os.path.abspath(datei)), exist_ok=True)
            with open(datei, "wb") as f:
                f.write(jpg)
            ausgeben({"datei": os.path.abspath(datei), "bytes": len(jpg)})
        elif befehl == "gelenke":
            arm = ein_arm(ros, rest[0] if rest else None)
            ausgeben({"arm": arm, "stellung": ros.gelenke(arm)})
        elif befehl == "themen":
            if not ros.babyros:
                raise SystemExit("BabyROS ist nicht installiert (pip install babyros)")
            ausgeben([{"art": a, "thema": t} for a, t in rf_babyros.themen(rest[0] if rest else "**")])
        elif befehl == "hoeren":
            if not rest:
                raise SystemExit("roboter hoeren <thema> [--anzahl N]")
            n = int(schalter(rest, "--anzahl", "5"))
            gesehen = []

            def zeigen(d):
                if isinstance(d, dict) and "jpeg" in d:
                    d = {**d, "jpeg": f"<JPEG {len(d['jpeg'])} Bytes>"}
                gesehen.append(d)
                print(json.dumps(d, ensure_ascii=False, default=str), flush=True)
            ros.abonnieren(rest[0], zeigen)
            ende = time.monotonic() + 30
            while len(gesehen) < n and time.monotonic() < ende:
                time.sleep(0.05)
            if not gesehen:
                raise SystemExit(f"Nichts auf {rest[0]} gehoert (roboter themen zeigt, was es gibt)")
        elif befehl == "stop":
            ausgeben(ros.call("arm.ablegen", arm=rest[0]) if rest else ros.call("notablage"))
        else:
            raise SystemExit(f"Unbekannter Befehl {befehl!r}. roboter hilfe")
    except rf_babyros.RosError as exc:
        print(json.dumps({"fehler": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    finally:
        ros.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
