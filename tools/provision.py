#!/usr/bin/env python3
"""Atelier : preparer un boitier NautiX neuf.

1. Flasher le logiciel universel :  cd firmware && pio run -t upload
2. Lancer :                         python tools/provision.py COM3
   Le boitier redemarre, affiche son numero de serie et son code d'appairage
   (crees a son premier demarrage) ; le script les imprime pour l'etiquette et
   les ajoute a tools/etiquettes/boitiers.csv (dossier ignore par git : les codes
   permettent de relier un boitier a un compte).
3. Allumer le boitier avec sa carte SIM : il s'enregistre seul au premier contact 4G.
   Le client l'ajoute ensuite dans l'app avec le numero et le code de l'etiquette.

Necessite pyserial (deja installe avec PlatformIO).
"""
import csv
import datetime
import os
import re
import sys
import time

import serial  # pyserial

LINE = re.compile(r"Numero de serie : (NX-[0-9A-F]{8}) \| Code d'appairage : ([A-Z0-9]{4}-[A-Z0-9]{4})")
VERSION = re.compile(r"Logiciel : version ([0-9a-f]{16})")


def read_identity(port: str, timeout_s: float = 20.0):
    with serial.Serial(port, 115200, timeout=0.2) as s:
        # Redemarrage par la ligne RTS (comme le bouton reset), sans passer en mode flash.
        s.dtr = False
        s.rts = True
        time.sleep(0.2)
        s.rts = False
        buf, ident, version = "", None, None
        end = time.time() + timeout_s
        while time.time() < end and not (ident and version):
            buf += s.read(512).decode("utf-8", "replace")
            ident = ident or LINE.search(buf)
            version = version or VERSION.search(buf)
        if not ident:
            sys.exit("Pas de numero de serie lu : le logiciel NautiX est-il flashe ? (pio run -t upload)")
        return ident.group(1), ident.group(2), version.group(1) if version else "?"


def main():
    if len(sys.argv) != 2:
        sys.exit("Usage : python tools/provision.py <port serie, ex. COM3 ou /dev/ttyUSB0>")
    serial_no, code, version = read_identity(sys.argv[1])
    folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "etiquettes")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "boitiers.csv")
    known = set()
    if os.path.exists(path):
        with open(path, newline="", encoding="utf-8") as f:
            known = {row["serie"] for row in csv.DictReader(f)}
    if serial_no not in known:
        new = not os.path.exists(path)
        with open(path, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["serie", "code", "logiciel", "date"])
            w.writerow([serial_no, code, version, datetime.date.today().isoformat()])
    print()
    print("  +------------------------------+")
    print("  |  NautiX                      |")
    print(f"  |  No de serie : {serial_no:<13}|")
    print(f"  |  Code        : {code:<13}|")
    print("  +------------------------------+")
    print()
    print("Deja dans boitiers.csv." if serial_no in known else f"Ajoute a {path}")


if __name__ == "__main__":
    main()
