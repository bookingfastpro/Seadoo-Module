#!/usr/bin/python3
# Via de masse a cote de pads precis, avec verification de la piste et du via (toutes couches).
import pcbnew, sys, math
b = pcbnew.LoadBoard(sys.argv[1]); mm = pcbnew.FromMM
gnd = b.GetNetsByName()["GND"]
def dseg(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1; L = dx * dx + dy * dy
    u = 0 if L == 0 else max(0, min(1, ((px - x1) * dx + (py - y1) * dy) / L))
    return math.hypot(px - (x1 + u * dx), py - (y1 + u * dy))
def segseg(a, c, s, e):
    return min(min(dseg(a[0] + (c[0] - a[0]) * k / 20, a[1] + (c[1] - a[1]) * k / 20, s[0], s[1], e[0], e[1]) for k in range(21)),
               dseg(s[0], s[1], a[0], a[1], c[0], c[1]), dseg(e[0], e[1], a[0], a[1], c[0], c[1]))
items = []
for t in b.GetTracks():
    if t.GetNetname() == "GND": continue
    if t.Type() == pcbnew.PCB_VIA_T:
        p = t.GetPosition(); items.append(("all", (p.x, p.y), (p.x, p.y), t.GetWidth() / 2))
    else:
        s, e = t.GetStart(), t.GetEnd(); items.append((t.GetLayer(), (s.x, s.y), (e.x, e.y), t.GetWidth() / 2))
for m in b.GetFootprints():
    for p in m.Pads():
        if p.GetNetname() == "GND": continue
        bb = p.GetBoundingBox(); c = p.GetPosition()
        r = max(bb.GetWidth(), bb.GetHeight()) / 2
        # approx : segment le long du grand axe
        if bb.GetWidth() > bb.GetHeight():
            a = (bb.GetLeft() + bb.GetHeight() / 2, c.y); e = (bb.GetRight() - bb.GetHeight() / 2, c.y); hw = bb.GetHeight() / 2
        else:
            a = (c.x, bb.GetTop() + bb.GetWidth() / 2); e = (c.x, bb.GetBottom() - bb.GetWidth() / 2); hw = bb.GetWidth() / 2
        lay = "all" if p.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH) else pcbnew.F_Cu
        items.append((lay, a, e, hw))
CL = mm(0.18)
for arg in sys.argv[3:]:
    ref, num = arg.split(":")
    pad = [p for p in b.FindFootprintByReference(ref).Pads() if p.GetNumber() == num][0]
    c = pad.GetPosition(); done = False
    for dist in (0.8, 1.0, 1.2, 1.5, 1.8, 2.2, 2.6, 3.0, 3.5, 4.0):
        for k in range(24):
            a = k * math.pi / 12
            x, y = c.x + mm(dist) * math.cos(a), c.y + mm(dist) * math.sin(a)
            ok = True
            for (lay, s, e, hw) in items:
                if dseg(x, y, s[0], s[1], e[0], e[1]) < hw + mm(0.3) + CL: ok = False; break
                if lay in ("all", pcbnew.F_Cu) and segseg((c.x, c.y), (x, y), s, e) < hw + mm(0.15) + CL:
                    if not (dseg(c.x, c.y, s[0], s[1], e[0], e[1]) < hw + mm(0.05)): ok = False; break
            if ok:
                v = pcbnew.PCB_VIA(b); v.SetPosition(pcbnew.VECTOR2I(int(x), int(y))); v.SetWidth(mm(0.6)); v.SetDrill(mm(0.3))
                v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu); v.SetNet(gnd); b.Add(v)
                t = pcbnew.PCB_TRACK(b); t.SetStart(c); t.SetEnd(pcbnew.VECTOR2I(int(x), int(y))); t.SetWidth(mm(0.3)); t.SetLayer(pcbnew.F_Cu); t.SetNet(gnd); b.Add(t)
                items.append(("all", (x, y), (x, y), mm(0.3)))
                print("ok", arg, dist); done = True; break
        if done: break
    if not done: print("echec", arg)
pcbnew.ZONE_FILLER(b).Fill(b.Zones()); pcbnew.SaveBoard(sys.argv[2], b)
