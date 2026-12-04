#!/usr/bin/python3
# Relie au plan de masse chaque morceau de remplissage GND (couches 1 et 4) qui n'a ni via ni pad traversant.
import pcbnew, sys, math
b = pcbnew.LoadBoard(sys.argv[1])
pcbnew.ZONE_FILLER(b).Fill(b.Zones())
gnd = b.GetNetsByName()["GND"]
mm = pcbnew.FromMM
vias = [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_VIA_T and t.GetNetname() == "GND"]
thpads = [p for m in b.GetFootprints() for p in m.Pads() if p.GetNetname() == "GND" and p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH]
added = 0
segs = []
for t in b.GetTracks():
    if t.GetNetname() == "GND": continue
    if t.Type() == pcbnew.PCB_VIA_T:
        p = t.GetPosition(); segs.append((p.x, p.y, p.x, p.y, t.GetWidth() / 2))
    else:
        s_, e_ = t.GetStart(), t.GetEnd(); segs.append((s_.x, s_.y, e_.x, e_.y, t.GetWidth() / 2))
pads_all = [p for m in b.GetFootprints() for p in m.Pads() if p.GetNetname() != "GND"]


def dseg(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1; L = dx * dx + dy * dy
    u = 0 if L == 0 else max(0, min(1, ((px - x1) * dx + (py - y1) * dy) / L))
    return math.hypot(px - (x1 + u * dx), py - (y1 + u * dy))


def clear(x, y):
    r = mm(0.3 + 0.2)
    for (x1, y1, x2, y2, hw) in segs:
        if dseg(x, y, x1, y1, x2, y2) < hw + r: return False
    for p in pads_all:
        bb = p.GetBoundingBox()
        if bb.GetLeft() - r < x < bb.GetRight() + r and bb.GetTop() - r < y < bb.GetBottom() + r: return False
    return True
for z in b.Zones():
    if z.GetNetname() != "GND" or z.GetLayer() not in (pcbnew.F_Cu, pcbnew.B_Cu):
        continue
    polys = z.GetFilledPolysList(z.GetLayer())
    for i in range(polys.OutlineCount()):
        single = pcbnew.SHAPE_POLY_SET(); single.AddOutline(polys.Outline(i))
        for h in range(polys.HoleCount(i)):
            single.AddHole(polys.Hole(i, h))
        if any(single.Contains(v.GetPosition()) for v in vias):
            continue
        bb = single.BBox()
        best = None
        # cherche un point a l'interieur avec 0.45 mm de marge (via 0.6)
        x = bb.GetLeft()
        while x < bb.GetRight() and best is None:
            y = bb.GetTop()
            while y < bb.GetBottom():
                pt = pcbnew.VECTOR2I(int(x), int(y))
                ok = single.Contains(pt)
                if ok:
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (0.7, 0.7), (-0.7, -0.7), (0.7, -0.7), (-0.7, 0.7)):
                        if not single.Contains(pcbnew.VECTOR2I(int(x + dx * mm(0.42)), int(y + dy * mm(0.42)))):
                            ok = False; break
                if ok and clear(x, y):
                    best = pt; break
                y += mm(0.2)
            x += mm(0.2)
        if best is None:
            continue
        # le point doit aussi etre libre sur l'autre couche externe et les couches internes (pistes)
        v = pcbnew.PCB_VIA(b); v.SetPosition(best); v.SetWidth(mm(0.6)); v.SetDrill(mm(0.3))
        v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu); v.SetNet(gnd); b.Add(v); vias.append(v); added += 1
pcbnew.ZONE_FILLER(b).Fill(b.Zones())
pcbnew.SaveBoard(sys.argv[2], b)
print("ilots relies:", added)
