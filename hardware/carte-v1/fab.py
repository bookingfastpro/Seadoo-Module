#!/usr/bin/python3
# Fichiers JLCPCB : BOM (Comment, Designator, Footprint, LCSC) et CPL (placement).
import sys, csv, collections
sys.path.insert(0, "/home/claude/pcb/nautix")
import pcbnew, parts

brd = sys.argv[1]; outdir = sys.argv[2]
b = pcbnew.LoadBoard(brd)
info = {p[0]: p for p in parts.P}
NOFIT = {"C8", "C9"}  # emplacements laisses vides (accord antenne)
SKIP_PREFIX = ("TP", "JP", "H", "J7")

groups = collections.OrderedDict()
cpl = []
for m in sorted(b.GetFootprints(), key=lambda f: f.GetReference()):
    ref = m.GetReference()
    if ref.startswith(SKIP_PREFIX) or ref in NOFIT:
        continue
    _, lib, fp, value, lcsc, *_ = info[ref]
    key = (value, fp, lcsc)
    groups.setdefault(key, []).append(ref)
    pos = m.GetPosition()
    cpl.append([ref, "%.3fmm" % pcbnew.ToMM(pos.x), "%.3fmm" % (-pcbnew.ToMM(pos.y)),
                "Top" if m.GetLayer() == pcbnew.F_Cu else "Bottom", "%.1f" % m.GetOrientationDegrees()])

with open(outdir + "/NAUTIX_BOM_JLCPCB.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
    for (value, fp, lcsc), refs in groups.items():
        w.writerow([value, ",".join(sorted(refs, key=lambda r: (r.rstrip("0123456789"), int("0" + r[len(r.rstrip("0123456789")):])))), fp, lcsc])
with open(outdir + "/NAUTIX_CPL_JLCPCB.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
    w.writerows(cpl)
print(len(groups), "lignes BOM,", len(cpl), "composants places")
