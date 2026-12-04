#!/usr/bin/python3
import pcbnew, sys
b = pcbnew.LoadBoard(sys.argv[1]); mm = pcbnew.FromMM; N = b.GetNetsByName()
def V(x, y): return pcbnew.VECTOR2I(mm(x), mm(y))
def near(p, x, y): return abs(pcbnew.ToMM(p.x) - x) < 0.02 and abs(pcbnew.ToMM(p.y) - y) < 0.02
for t in list(b.GetTracks()):
    if t.GetNetname() == "USB_DP" and t.Type() != pcbnew.PCB_VIA_T:
        s, e = t.GetStart(), t.GetEnd()
        if (near(s, 8.59, 42.75) and near(e, 8.59, 43.75)) or (near(s, 7.64, 43.75) and near(e, 8.59, 43.75)):
            b.Remove(t)
def tr(net, pts, w, lay=pcbnew.F_Cu):
    for (a, c) in zip(pts, pts[1:]):
        t = pcbnew.PCB_TRACK(b); t.SetStart(V(*a)); t.SetEnd(V(*c)); t.SetWidth(mm(w)); t.SetLayer(lay); t.SetNet(N[net]); b.Add(t)
def via(net, x, y, d, h):
    v = pcbnew.PCB_VIA(b); v.SetPosition(V(x, y)); v.SetWidth(mm(d)); v.SetDrill(mm(h)); v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu); v.SetNet(N[net]); b.Add(v)
# D+ : nouveau pont A6-B6 en x = 9.45
tr("USB_DP", [(7.64, 43.75), (9.45, 43.75), (9.45, 42.75), (9.14, 42.75)], 0.18)
# D- : A7 et B7 relies sous le connecteur (2 vias + couche 4)
tr("USB_DN", [(7.64, 43.25), (4.9, 43.25)], 0.18)
tr("USB_DN", [(7.64, 42.25), (4.9, 42.25)], 0.18)
via("USB_DN", 4.9, 43.25, 0.45, 0.2); via("USB_DN", 4.9, 42.25, 0.45, 0.2)
tr("USB_DN", [(4.9, 42.25), (4.9, 43.25)], 0.18, pcbnew.B_Cu)
# VBUS : A4/B9 -> via a droite ; A9/B4 -> via sous le connecteur ; liaison en couche 3 ; D5 par la couche 4
tr("VBUS", [(7.64, 40.55), (8.85, 40.5)], 0.3)
via("VBUS", 8.85, 40.5, 0.6, 0.3)
tr("VBUS", [(7.64, 45.45), (7.2, 45.45), (5.6, 44.5)], 0.25)
via("VBUS", 5.6, 44.5, 0.6, 0.3)
tr("VBUS", [(8.85, 40.5), (5.6, 43.7), (5.6, 44.5)], 0.4, pcbnew.In2_Cu)
tr("VBUS", [(6.35, 34.5), (5.0, 34.5)], 0.4)
via("VBUS", 5.0, 34.5, 0.6, 0.3)
tr("VBUS", [(5.0, 34.5), (5.0, 36.2), (8.6, 36.2), (8.85, 40.5)], 0.4, pcbnew.B_Cu)
pcbnew.ZONE_FILLER(b).Fill(b.Zones()); pcbnew.SaveBoard(sys.argv[2], b)
