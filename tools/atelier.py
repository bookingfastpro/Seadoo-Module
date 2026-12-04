#!/usr/bin/env python3
"""Atelier NautiX : preparer et verifier un boitier neuf, pas a pas, dans le navigateur.

    python tools/atelier.py            (ou double-clic sur tools/atelier.cmd sous Windows)

Ouvre http://localhost:8790 : brancher le boitier en USB, installer le logiciel,
lancer les verifications (accu, modem, SIM, reseau, internet, serveur, GPS, CAN),
imprimer l'etiquette. Chaque boitier prepare est note dans tools/etiquettes/boitiers.csv
(dossier ignore par git : les codes permettent de relier un boitier a un compte).

A lancer avec le Python de PlatformIO (il contient platformio et pyserial).
"""
import csv
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import serial  # pyserial (installe avec PlatformIO)
from serial.tools import list_ports

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FIRMWARE = os.path.join(ROOT, "firmware")
REGISTRE = os.path.join(HERE, "etiquettes", "boitiers.csv")
PAGE = os.path.join(HERE, "atelier.html")
CONFIG = os.path.join(HERE, "atelier.config.json")   # adresse Supabase + cle publique (ignore par git)
PORT_HTTP = 8790
busy = threading.Lock()   # une seule operation a la fois sur le port serie
# Messages de PlatformIO / esptool traduits pour l'ecran.
PHASES = [
    (r"Compiling|Building|Retrieving", "compilation du logiciel"),
    (r"Linking", "assemblage"),
    (r"Connecting", "connexion au boîtier"),
    (r"Chip is ", "boîtier détecté"),
    (r"Erasing|Chip erase", "effacement"),
    (r"Hash of data verified", "écriture vérifiée"),
    (r"Hard resetting", "redémarrage du boîtier"),
]


def pio_cmd():
    """Commande PlatformIO : module du Python courant, sinon pio du systeme."""
    try:
        import platformio  # noqa: F401
        return [sys.executable, "-m", "platformio"]
    except ImportError:
        pass
    for c in (shutil.which("pio"), os.path.expanduser("~/.platformio-cli/Scripts/pio.exe"),
              os.path.expanduser("~/.platformio/penv/Scripts/pio.exe"),
              os.path.expanduser("~/.platformio/penv/bin/pio")):
        if c and os.path.exists(c):
            return [c]
    return None


def ports():
    out = []
    for p in list_ports.comports():
        desc = p.description or ""
        # Cartes LilyGO : puces USB CH9102 / CH340 / CP210x
        likely = p.vid in (0x1A86, 0x10C4) or re.search(r"CH9102|CH340|CP210|USB.?Serial|USB-SERIAL", desc, re.I)
        out.append({"port": p.device, "desc": desc, "likely": bool(likely)})
    out.sort(key=lambda x: (not x["likely"], x["port"]))
    return out


def registre():
    if not os.path.exists(REGISTRE):
        return []
    with open(REGISTRE, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return list(reversed(rows))


def noter(ident, verdict=""):
    """Ajoute ou met a jour le boitier dans le registre."""
    os.makedirs(os.path.dirname(REGISTRE), exist_ok=True)
    rows = list(reversed(registre()))
    today = datetime.date.today().isoformat()
    for r in rows:
        if r["serie"] == ident["serial"]:
            r.update({"code": ident["code"], "logiciel": ident["fw"], "date": today})
            if verdict:
                r["verifications"] = verdict
            break
    else:
        rows.append({"serie": ident["serial"], "code": ident["code"], "logiciel": ident["fw"],
                     "date": today, "verifications": verdict})
    with open(REGISTRE, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["serie", "code", "logiciel", "date", "verifications"])
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in w.fieldnames})


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    # --- utilitaires ---
    def send_json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def sse_start(self):
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("cache-control", "no-cache")
        self.end_headers()

    def sse(self, event, data):
        try:
            self.wfile.write(f"event: {event}\ndata: {json.dumps(data)}\n\n".encode())
            self.wfile.flush()
            return True
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return False

    # --- routes ---
    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path in ("/", "/index.html"):
            with open(PAGE, "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("content-type", "text/html; charset=utf-8")
            self.send_header("cache-control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        elif u.path == "/api/ports":
            self.send_json({"ports": ports(), "pio": pio_cmd() is not None})
        elif u.path == "/api/config":
            cfg = {}
            if os.path.exists(CONFIG):
                with open(CONFIG, encoding="utf-8") as f:
                    cfg = json.load(f)
            self.send_json(cfg)
        elif u.path == "/api/registre":
            self.send_json({"rows": registre()})
        elif u.path == "/api/flash":
            self.flash(q.get("port", ""), q.get("erase") == "1")
        elif u.path == "/api/test":
            self.test(q.get("port", ""), q.get("run", "1") == "1")
        else:
            self.send_error(404)

    def flash(self, port, erase):
        self.sse_start()
        cmd = pio_cmd()
        if not cmd:
            self.sse("fail", {"msg": "PlatformIO introuvable : lancer l'atelier avec le Python de PlatformIO (atelier.cmd)."})
            return
        if not busy.acquire(blocking=False):
            self.sse("fail", {"msg": "Une autre opération est en cours."})
            return
        try:
            steps = []
            if erase:
                steps.append(("Effacement complet de la mémoire", cmd + ["run", "-e", "production", "-t", "erase", "--upload-port", port]))
            steps.append(("Compilation et installation", cmd + ["run", "-e", "production", "-t", "upload", "--upload-port", port]))
            for label, c in steps:
                self.sse("phase", {"label": label})
                p = subprocess.Popen(c, cwd=FIRMWARE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, encoding="utf-8", errors="replace", bufsize=1)
                tail = []
                for line in p.stdout:
                    line = line.rstrip()
                    tail = (tail + [line])[-12:]
                    m = re.search(r"Writing at 0x[0-9a-f]+\.\.\. \((\d+) ?%\)", line)
                    if m:
                        self.sse("progress", {"pct": int(m.group(1))})
                    else:
                        for pat, fr in PHASES:
                            if re.search(pat, line):
                                self.sse("log", {"line": fr})
                                break
                p.wait()
                if p.returncode != 0:
                    hint = "Port occupé (fermer le moniteur série) ou boîtier non détecté : rebrancher le câble." \
                        if any("could not open port" in t or "Failed to connect" in t for t in tail) else ""
                    self.sse("fail", {"msg": hint or "Échec de l'installation.", "tail": tail})
                    return
            self.sse("done", {})
        finally:
            busy.release()

    def test(self, port, run):
        """Redemarre le boitier en mode atelier, lit son identite puis (run) lance l'autotest."""
        self.sse_start()
        if not busy.acquire(blocking=False):
            self.sse("fail", {"msg": "Une autre opération est en cours."})
            return
        try:
            try:
                s = serial.Serial(port, 115200, timeout=0.1)
            except serial.SerialException as e:
                self.sse("fail", {"msg": f"Port {port} inaccessible : {e}"})
                return
            with s:
                s.dtr = False
                s.rts = True          # reset, comme le bouton
                time.sleep(0.2)
                s.rts = False
                buf, ident, results = "", None, {}
                t0 = time.time()
                deadline = t0 + 12
                sent_test = False
                while time.time() < deadline:
                    if not ident and time.time() - t0 < 4:
                        s.write(b"ATELIER\n")       # a repeter : le boitier ecoute 1,2 s apres son demarrage
                    chunk = s.read(512).decode("utf-8", "replace")
                    if not chunk:
                        continue
                    buf += chunk
                    while "\n" in buf:
                        line, buf = buf.split("\n", 1)
                        line = line.strip()
                        if not line:
                            continue
                        if line.startswith("#ATELIER "):
                            ident = json.loads(line[9:])
                            noter(ident)
                            if not self.sse("ident", ident):
                                return
                            if not run:
                                self.sse("done", {})
                                return   # pas de REBOOT : l'installation suit (sinon 3 min plus tard)
                            s.write(b"TEST\n")
                            sent_test = True
                            deadline = time.time() + 300   # reseau 90 s + GPS 60 s + marges
                        elif line.startswith("#T "):
                            r = json.loads(line[3:])
                            results[r["step"]] = r["state"]
                            if not self.sse("check", r):
                                return
                        elif line == "#FIN":
                            bad = [k for k, v in results.items() if v == "fail"]
                            warn = [k for k, v in results.items() if v == "warn"]
                            verdict = ("échec : " + ", ".join(bad)) if bad else ("ok, à surveiller : " + ", ".join(warn)) if warn else "ok"
                            noter(ident, verdict)
                            s.write(b"REBOOT\n")   # le boitier reprend son fonctionnement normal
                            self.sse("done", {"verdict": verdict})
                            return
                        elif not line.startswith("ets ") and not line.startswith("rst:"):
                            if not self.sse("log", {"line": line[:200]}):
                                return
                if not ident:
                    self.sse("fail", {"msg": "Le boîtier ne répond pas en mode atelier : installer d'abord le logiciel (étape 2), puis réessayer."})
                elif sent_test:
                    self.sse("fail", {"msg": "Vérifications interrompues (plus de réponse du boîtier)."})
        finally:
            busy.release()


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", PORT_HTTP), Handler)
    url = f"http://localhost:{PORT_HTTP}/"
    print(f"Atelier NautiX : {url}  (Ctrl+C pour quitter)")
    if "--no-browser" not in sys.argv:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
