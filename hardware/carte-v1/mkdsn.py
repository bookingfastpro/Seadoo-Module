#!/usr/bin/python3
# Exporte le DSN pour Freerouting avec : GND plan en In1 (couche power), 4 V en plan In2, classes de nets.
import pcbnew, re, sys
src = sys.argv[1]; dst = sys.argv[2]
b = pcbnew.LoadBoard(src)
for z in list(b.Zones()):
    keep = z.GetIsRuleArea() or (z.GetLayer() == pcbnew.In1_Cu and z.GetNetname() == "GND") or (z.GetLayer() == pcbnew.In2_Cu and z.GetNetname() == "V3V8")
    if not keep:
        b.Remove(z)
pcbnew.ExportSpecctraDSN(b, dst)
s = open(dst).read()
s = s.replace("(layer In1.Cu\n      (type signal)", "(layer In1.Cu\n      (type power)")
POWER = ["V3V8", "VIN_12V", "VIN_F", "VIN_P", "SW", "VLDO_IN", "V3V3", "VBUS", "SIM_VDD"]
m = re.search(r'\(class kicad_default "" (.*?)\n      \(circuit', s, re.S)
names = m.group(1).split()
keep = [n for n in names if n not in POWER]
present = [n for n in names if n in POWER]
s = s.replace(m.group(0), '(class kicad_default "" ' + " ".join(keep) + "\n      (circuit")
s = s.replace("(class Power\n", "(class Power " + " ".join(present) + "\n")
open(dst, "w").write(s)
print("power nets:", present)
