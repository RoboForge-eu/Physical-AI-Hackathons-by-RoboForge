"""Example BabyROS node: finds a coloured object in the camera image and shares its position.

A node is a small program that runs next to the harness. It listens to topics, publishes its own topics and offers
services - like in ROS, just plain Python. Other programs (your orchestrator, your coding agent, other nodes) use it
without knowing how it works inside.

This node
  - listens to   roboforge/arm/<ARM>/kamera/<KAMERA>        (JPEG images from the harness, 5 per second)
  - publishes    team/<TEAM>/objekt                          {"gefunden", "x", "y", "flaeche"}  (x, y as 0..1)
  - offers       team/<TEAM>/objekt_finden                   request {"farbe": "orange"} -> same answer

Start:      ../../roboter lauf knoten/beispiel_knoten.py            (Windows: ../../roboter.cmd lauf ...)
Check:      ../../roboter themen team/**        ../../roboter hoeren team/<TEAM>/objekt
Use it:     from babyros import node; node.Client(topic="team/<TEAM>/objekt_finden", timeout=5).request({"farbe": "rot"})
            (call rf_babyros.konfigurieren() first)
Stop:       Ctrl+C

Build your own nodes like this one (detector, checker, planner ...). Keep topic names under team/<your-team>/.
This node only reads - it never moves the arm.
"""
import os, threading, time

import cv2
import numpy as np

import rf_babyros
from babyros import node

TEAM = os.path.basename(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace("_", "-")
ARM, KAMERA = "follower", "turm"          # overview camera; "arm" = wrist camera
FARBEN = {                                # HSV ranges (OpenCV: H 0..179)
    "orange": [((5, 120, 120), (22, 255, 255))],
    "rot": [((0, 120, 90), (6, 255, 255)), ((170, 120, 90), (179, 255, 255))],
    "gruen": [((40, 80, 60), (85, 255, 255))],
    "blau": [((95, 120, 60), (130, 255, 255))],
}

rf_babyros.konfigurieren()                # local only (127.0.0.1), before the first node
letztes = {"bild": None}
lock = threading.Lock()


def finden(jpeg, farbe="orange"):
    """Largest area of the colour: centre as share of the image width/height (0..1)."""
    img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return {"gefunden": False, "grund": "kein Bild"}
    hsv = cv2.cvtColor(cv2.GaussianBlur(img, (5, 5), 0), cv2.COLOR_BGR2HSV)
    maske = np.zeros(hsv.shape[:2], np.uint8)
    for lo, hi in FARBEN.get(farbe, FARBEN["orange"]):
        maske |= cv2.inRange(hsv, np.array(lo), np.array(hi))
    konturen, _ = cv2.findContours(maske, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not konturen:
        return {"gefunden": False, "farbe": farbe}
    k = max(konturen, key=cv2.contourArea)
    flaeche = cv2.contourArea(k) / (img.shape[0] * img.shape[1])
    if flaeche < 0.002:
        return {"gefunden": False, "farbe": farbe}
    m = cv2.moments(k)
    return {"gefunden": True, "farbe": farbe, "x": round(m["m10"] / m["m00"] / img.shape[1], 3),
            "y": round(m["m01"] / m["m00"] / img.shape[0], 3), "flaeche": round(flaeche, 4)}


def neues_bild(daten):                    # runs in the subscriber's own thread
    with lock:
        letztes["bild"] = bytes(daten["jpeg"])


def dienst(anfrage):                      # service: request -> answer (both dicts)
    with lock:
        jpeg = letztes["bild"]
    if jpeg is None:
        return {"gefunden": False, "grund": "noch kein Bild"}
    return finden(jpeg, (anfrage or {}).get("farbe", "orange"))


def main():
    bilder = node.Subscriber(topic=f"roboforge/arm/{ARM}/kamera/{KAMERA}", callback=neues_bild)
    pub = node.Publisher(topic=f"team/{TEAM}/objekt", compression=None)
    srv = node.Server(topic=f"team/{TEAM}/objekt_finden", callback=dienst, compression=None)
    print(f"Node running: team/{TEAM}/objekt and team/{TEAM}/objekt_finden (Ctrl+C to stop)", flush=True)
    try:
        while True:
            pub.publish(dienst({}))
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for k in (bilder, pub, srv):
            k.delete()


if __name__ == "__main__":
    main()
