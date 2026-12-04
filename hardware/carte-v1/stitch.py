#!/usr/bin/python3
# Ajoute des vias de masse (couture) sur une grille, la ou il y a de la place, puis remplit les plans.
import pcbnew, sys, math

b = pcbnew.LoadBoard(sys.argv[1])
gnd = b.GetNetsByName()["GND"]
mm = pcbnew.FromMM
VD, VH, CL = 0.6, 0.3, 0.25   # diametre via, percage, marge
W, H = 90.0, 68.0
step = float(sys.argv[3]) if len(sys.argv) > 3 else 2.5

segs = []
for t in b.GetTracks():
    if t.GetNetname() == "GND":
        continue
    if t.Type() == pcbnew.PCB_VIA_T:
        p = t.GetPosition(); r = pcbnew.ToMM(t.GetWidth()) / 2
        segs.append((pcbnew.ToMM(p.x), pcbnew.ToMM(p.y), pcbnew.ToMM(p.x), pcbnew.ToMM(p.y), r))
    else:
        s, e = t.GetStart(), t.GetEnd()
        segs.append((pcbnew.ToMM(s.x), pcbnew.ToMM(s.y), pcbnew.ToMM(e.x), pcbnew.ToMM(e.y), pcbnew.ToMM(t.GetWidth()) / 2))
boxes = []  # rectangles des pads et zones interdites (tous pads, GND compris : pas de via dans les pads)
for m in b.GetFootprints():
    for p in m.Pads():
        bb = p.GetBoundingBox()
        boxes.append((pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetTop()), pcbnew.ToMM(bb.GetRight()), pcbnew.ToMM(bb.GetBottom())))
    ref = m.GetReference()
    if ref in ("U1", "U2", "J5", "J6", "J4", "J2", "J3", "U3"):  # pas de via sous ces boitiers (contacts dessous / cartes)
        bb = m.GetBoundingBox(False, False) if ref != "U2" else m.GetBoundingBox(False, False)
        if ref == "U2":
            boxes.append((5.0, 0.0, 23.0, 19.5))
        else:
            bb = m.GetCourtyard(pcbnew.F_CrtYd).BBox() if not m.GetCourtyard(pcbnew.F_CrtYd).IsEmpty() else bb
            boxes.append((pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetTop()), pcbnew.ToMM(bb.GetRight()), pcbnew.ToMM(bb.GetBottom())))


def dseg(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    L = dx * dx + dy * dy
    u = 0 if L == 0 else max(0, min(1, ((px - x1) * dx + (py - y1) * dy) / L))
    return math.hypot(px - (x1 + u * dx), py - (y1 + u * dy))


added = []
y = 1.5
while y < H - 1.2:
    x = 1.5
    while x < W - 1.2:
        ok = True
        rv = VD / 2 + CL
        for (l, t, r_, bo) in boxes:
            if l - rv < x < r_ + rv and t - rv < y < bo + rv:
                ok = False; break
        if ok:
            for (x1, y1, x2, y2, hw) in segs:
                if dseg(x, y, x1, y1, x2, y2) < hw + rv:
                    ok = False; break
        if ok:
            for (ax, ay) in added:
                if math.hypot(ax - x, ay - y) < step * 0.9:
                    ok = False; break
        if ok:
            v = pcbnew.PCB_VIA(b)
            v.SetPosition(pcbnew.VECTOR2I(mm(x), mm(y))); v.SetWidth(mm(VD)); v.SetDrill(mm(VH))
            v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu); v.SetNet(gnd)
            b.Add(v); added.append((x, y))
        x += step
    y += step
pcbnew.ZONE_FILLER(b).Fill(b.Zones())
pcbnew.SaveBoard(sys.argv[2], b)
print("vias de masse ajoutes:", len(added))
