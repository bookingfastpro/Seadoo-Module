#!/usr/bin/python3
"""Routage manuel des réseaux USB autour du USB-C vertical J4 (centre 5,0 ; 43,0, rangée A x=4,135, rangée B x=5,865)."""
import pcbnew, math
b = pcbnew.LoadBoard("NAUTIX_v1.3_pre.kicad_pcb")
mm = pcbnew.FromMM
V = lambda x, y: pcbnew.VECTOR2I(mm(x), mm(y))
F, B = pcbnew.F_Cu, pcbnew.B_Cu


def track(net, layer, w, pts):
    for a, c in zip(pts, pts[1:]):
        t = pcbnew.PCB_TRACK(b); t.SetStart(V(*a)); t.SetEnd(V(*c)); t.SetWidth(mm(w)); t.SetLayer(layer)
        t.SetNet(b.FindNet(net)); b.Add(t)


def via(net, x, y, d=0.45, dr=0.2):
    v = pcbnew.PCB_VIA(b); v.SetPosition(V(x, y)); v.SetWidth(mm(d)); v.SetDrill(mm(dr))
    v.SetLayerPair(F, B); v.SetViaType(pcbnew.VIATYPE_THROUGH); v.SetNet(b.FindNet(net)); b.Add(v)


# VBUS : H dans le canal central, sortie à droite, passage en B.Cu jusqu'à D5
track("VBUS", F, 0.3, [(4.135, 41.75), (5.865, 41.75)])
track("VBUS", F, 0.3, [(4.135, 44.25), (5.865, 44.25)])
track("VBUS", F, 0.3, [(5.0, 41.75), (5.0, 44.25)])
track("VBUS", F, 0.3, [(5.865, 41.75), (7.9, 41.75), (8.4, 41.25)])
via("VBUS", 8.4, 41.25, 0.6, 0.3)
track("VBUS", B, 0.4, [(8.4, 41.25), (8.4, 36.2), (5.0, 36.2), (5.0, 34.5)])
via("VBUS", 5.0, 34.5, 0.6, 0.3)
track("VBUS", F, 0.4, [(5.0, 34.5), (6.35, 34.5)])

# USB_DP : B6 direct vers U7.5 ; A6 par via à gauche, B.Cu sous le connecteur, via sur la piste DP
track("USB_DP", F, 0.18, [(5.865, 42.75), (9.5, 42.75), (14.0, 38.25), (14.0, 35.2), (14.57, 34.63), (16.02, 34.63)])
track("USB_DP", F, 0.18, [(4.135, 43.25), (2.4, 43.25)])
via("USB_DP", 2.4, 43.25)
track("USB_DP", B, 0.18, [(2.4, 43.25), (4.0, 43.25), (4.6, 43.85), (7.6, 43.85), (8.1, 43.35), (8.1, 42.75)])
via("USB_DP", 8.1, 42.75)

# USB_DN : B7 direct vers U7.6 ; A7 par via à gauche, B.Cu, via sur la piste DN
track("USB_DN", F, 0.18, [(5.865, 43.25), (10.0, 43.25), (14.6, 38.65), (14.6, 36.4), (15.09, 35.91), (16.02, 35.91)])
track("USB_DN", F, 0.18, [(4.135, 42.75), (3.35, 42.75), (3.2, 42.6)])
via("USB_DN", 3.2, 42.6)
track("USB_DN", B, 0.18, [(3.2, 42.6), (6.25, 42.6), (6.9, 43.25)])
via("USB_DN", 6.9, 43.25)

# CC1 : A5 -> via, B.Cu le long du bord gauche, F.Cu au-dessus du connecteur vers R11
track("CC1", F, 0.18, [(4.135, 43.75), (3.35, 43.75), (3.2, 43.9)])
via("CC1", 3.2, 43.9)
track("CC1", B, 0.18, [(3.2, 43.9), (1.6, 43.9), (1.6, 38.3)])
via("CC1", 1.6, 38.3)
track("CC1", F, 0.18, [(1.6, 38.3), (8.0, 38.3), (8.0, 39.6), (8.73, 40.33), (10.0, 40.33)])

# CC2 : B5 -> via, B.Cu vers R12
track("CC2", F, 0.18, [(5.865, 42.25), (9.2, 42.25)])
via("CC2", 9.2, 42.25)
track("CC2", B, 0.18, [(9.2, 42.25), (9.2, 47.33)])
via("CC2", 9.2, 47.33)
track("CC2", F, 0.18, [(9.2, 47.33), (10.0, 47.33)])

# GND : pattes A1/A12/B1/B12 reliées au blindage
for p, q in [((4.135, 40.25), (2.85, 40.6)), ((5.865, 40.25), (7.15, 40.6)), ((4.135, 45.75), (2.85, 45.4)), ((5.865, 45.75), (7.15, 45.4))]:
    track("GND", F, 0.3, [p, q])

# via de couture GND gênante sur le trajet DN
for t in list(b.GetTracks()):
    if t.GetClass() == "PCB_VIA" and t.GetNetname() == "GND":
        x, y = pcbnew.ToMM(t.GetPosition())
        if math.hypot(x - 11.5, y - 41.5) < 0.3:
            b.Remove(t); print("via GND retirée", x, y)
b.Save("NAUTIX_v1.3_m.kicad_pcb")
b = pcbnew.LoadBoard("NAUTIX_v1.3_m.kicad_pcb")
pcbnew.ZONE_FILLER(b).Fill(b.Zones())
b.Save("NAUTIX_v1.3_m.kicad_pcb")
print("ok")
