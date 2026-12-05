#!/usr/bin/python3
"""Carte v1.3 : USB-C vertical (SHOU HAN TYPE-C 16PLT-H6.5, LCSC C3151748) à la place du TYPE-C-31-M-12 coudé.
Empreinte reprise de la bibliothèque EasyEDA/LCSC du composant (pads 0,3 × 0,87 au pas de 0,5, deux rangées à ±0,865,
4 pattes de blindage ovales 1,1 × 1,35 trou oblong 0,6 × 0,85 à (±2,4 ; ±2,15), 2 plots Ø0,8 et Ø0,6 à ±3,75).
Étape 1 : nouvelle empreinte, suppression des pistes des réseaux USB ; le routage est refait par Freerouting (étape 2)."""
import pcbnew

SRC, DST = "NAUTIX_v1.2.kicad_pcb", "NAUTIX_v1.3_pre.kicad_pcb"
CX, CY, ROT = 5.0, 43.0, 90.0
mm = pcbnew.FromMM
P = lambda x, y: pcbnew.VECTOR2I(mm(x), mm(y))
b = pcbnew.LoadBoard(SRC)
net = lambda n: b.FindNet(n)

PADS = [  # nom, x, y (repère composant, mm)
    ("A1", -2.75, -0.865), ("A4", -1.25, -0.865), ("A5", -0.75, -0.865), ("A6", -0.25, -0.865), ("A7", 0.25, -0.865),
    ("A8", 0.75, -0.865), ("A9", 1.25, -0.865), ("A12", 2.75, -0.865),
    ("B1", 2.75, 0.865), ("B4", 1.25, 0.865), ("B5", 0.75, 0.865), ("B6", 0.25, 0.865), ("B7", -0.25, 0.865),
    ("B8", -0.75, 0.865), ("B9", -1.25, 0.865), ("B12", -2.75, 0.865)]
NETS = {"A1": "GND", "B1": "GND", "A12": "GND", "B12": "GND", "A4": "VBUS", "B4": "VBUS", "A9": "VBUS", "B9": "VBUS",
        "A5": "CC1", "B5": "CC2", "A6": "USB_DP", "B6": "USB_DP", "A7": "USB_DN", "B7": "USB_DN"}

old = b.FindFootprintByReference("J4")
fp = pcbnew.FOOTPRINT(b)
fp.SetReference("J4"); fp.SetValue("USB-C vertical")
fp.SetFPID(pcbnew.LIB_ID("NAUTIX", "USB-C-SMD_SOUHAN_TYPE-C-16PLT-H6.5"))
fp.SetAttributes(pcbnew.FP_SMD)
fp.SetPosition(P(CX, CY))
b.Add(fp)
for name, x, y in PADS:
    pad = pcbnew.PAD(fp)
    pad.SetNumber(name); pad.SetAttribute(pcbnew.PAD_ATTRIB_SMD); pad.SetShape(pcbnew.PAD_SHAPE_RECT)
    pad.SetSize(P(0.3, 0.87)); pad.SetLayerSet(pad.SMDMask())
    pad.SetPosition(P(CX + x, CY + y)); pad.SetLocalCoord()
    if name in NETS:
        pad.SetNet(net(NETS[name]))
    fp.Add(pad)
for (x, y) in [(-2.4, -2.15), (2.4, -2.15), (2.4, 2.15), (-2.4, 2.15)]:
    pad = pcbnew.PAD(fp)
    pad.SetNumber("S1"); pad.SetAttribute(pcbnew.PAD_ATTRIB_PTH); pad.SetShape(pcbnew.PAD_SHAPE_OVAL)
    pad.SetSize(P(1.35, 1.1)); pad.SetDrillShape(pcbnew.PAD_DRILL_SHAPE_OBLONG); pad.SetDrillSize(P(0.85, 0.6))
    pad.SetLayerSet(pad.PTHMask()); pad.SetPosition(P(CX + x, CY + y)); pad.SetLocalCoord(); pad.SetNet(net("GND"))
    fp.Add(pad)
for (x, d) in [(3.75, 0.8), (-3.75, 0.6)]:
    pad = pcbnew.PAD(fp)
    pad.SetNumber(""); pad.SetAttribute(pcbnew.PAD_ATTRIB_NPTH); pad.SetShape(pcbnew.PAD_SHAPE_CIRCLE)
    pad.SetSize(P(d, d)); pad.SetDrillSize(P(d, d)); pad.SetLayerSet(pad.UnplatedHoleMask())
    pad.SetPosition(P(CX + x, CY)); pad.SetLocalCoord()
    fp.Add(pad)
for layer, w, (x0, y0, x1, y1) in [(pcbnew.F_CrtYd, 0.05, (-4.75, -2.6, 4.75, 2.6)), (pcbnew.F_Fab, 0.1, (-4.47, -2.3, 4.47, 2.3)),
                                   (pcbnew.F_SilkS, 0.12, (-4.6, -2.45, 4.6, 2.45))]:
    for (a, c) in [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]:
        s = pcbnew.FP_SHAPE(fp, pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(P(CX + a[0], CY + a[1])); s.SetEnd(P(CX + c[0], CY + c[1])); s.SetLocalCoord()
        s.SetLayer(layer); s.SetWidth(mm(w)); fp.Add(s)
fp.Reference().SetVisible(False); fp.Value().SetVisible(False)
fp.SetOrientationDegrees(ROT)

# pistes des réseaux USB : on garde la liaison VBUS diode D5 -> via (5,0 ; 34,5), le reste est refait
USB = {"USB_DP", "USB_DN", "CC1", "CC2", "VBUS"}
kill = []
for t in b.GetTracks():
    if t.GetNetname() in USB:
        kill.append(t)
b.Remove(old)
for t in kill:
    b.Remove(t)
b.Save(DST)
print("ok", len(kill), "pistes retirées")
