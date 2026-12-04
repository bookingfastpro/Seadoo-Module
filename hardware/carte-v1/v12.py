#!/usr/bin/python3
"""Carte v1.2 : embase Deutsch DT13-6P soudée sur la carte (bord du bas), à partir de la v1.1.
Cotes de l'embase tirées du modèle 3D TE (c-dt13-6p-99-3d.stp) :
  repère embase : z = axe d'accouplement (0 = face avant, -39,5 = arrière), y vertical (0 = axe), x le long de la paroi
  queues de broches (Ø1,56) : x = -2,40 / 2,04 / 6,49 ; z = -30,10 (broches 4,5,6) et -36,45 (broches 3,2,1)
      broche 1 : x -2,40 z -36,45   broche 2 : x 2,04 z -36,45   broche 3 : x 6,49 z -36,45
      broche 6 : x -2,40 z -30,10   broche 5 : x 2,04 z -30,10   broche 4 : x 6,49 z -30,10
  plots de fixation (vis #4 Plastite par-dessous) : (x -8,83 z -35,43) (x 12,92 z -35,43) (x 2,04 z -24,00)
  plan de pose sur la carte : y = -17,86 ; face d'appui de la collerette (côté paroi) : z = -14,61
  collerette : x -20,89..21,91, y ±17,63 ; trous de paroi #6 : x -15,94 et 16,95 (entraxe 32,89), y 0
"""
import math
import pcbnew

SRC, DST = "NAUTIX_v1.1.kicad_pcb", "NAUTIX_v1.2.kicad_pcb"
Y0_OLD, Y1_OLD, Y1 = -7.8, 75.2, 93.0
XC = 24.0                    # position (x carte) de la broche centrale (x embase 2,04)
Z_EDGE = -15.0               # le bord de carte correspond à z = -15 (0,5 mm devant la face d'appui à -14,61... côté intérieur)
mm = pcbnew.FromMM
P = lambda x, y: pcbnew.VECTOR2I(mm(x), mm(y))


def to_board(cx, cz):
    return XC + (cx - 2.04), Y1 + (cz - Z_EDGE)


b = pcbnew.LoadBoard(SRC)
COPPER = [pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu]
net = lambda n: b.FindNet(n)

# --- zones pleine carte -> nouveau contour ; on retire H1 et sa zone
for z in b.Zones():
    o = z.Outline()
    pts = [(round(pcbnew.ToMM(o.CVertex(i).x), 2), round(pcbnew.ToMM(o.CVertex(i).y), 2)) for i in range(o.TotalVertices())]
    if not z.GetIsRuleArea() and sorted(pts) == sorted([(0, Y0_OLD), (90, Y0_OLD), (90, Y1_OLD), (0, Y1_OLD)]):
        o.RemoveAllContours(); o.NewOutline()
        for (x, y) in [(0, Y0_OLD), (90, Y0_OLD), (90, Y1), (0, Y1)]:
            o.Append(mm(x), mm(y))
    if z.GetIsRuleArea() and z.GetZoneName() == "vis_H1":
        z.SetDoNotAllowTracks(False); z.SetDoNotAllowVias(False); z.SetDoNotAllowCopperPour(False)
        o.RemoveAllContours(); o.NewOutline()
        for (x, y) in [(-5, -5), (-4.9, -5), (-4.9, -4.9)]:      # zone neutralisée hors carte
            o.Append(mm(x), mm(y))


def rule_area(pts, layers, name, tracks=True, vias=True, pour=True):
    z = pcbnew.ZONE(b)
    z.SetIsRuleArea(True)
    ls = pcbnew.LSET()
    for l in layers:
        ls.AddLayer(l)
    z.SetLayerSet(ls)
    z.SetDoNotAllowCopperPour(pour); z.SetDoNotAllowTracks(tracks); z.SetDoNotAllowVias(vias)
    z.SetDoNotAllowPads(False); z.SetDoNotAllowFootprints(False)
    z.SetZoneName(name)
    o = z.Outline(); o.NewOutline()
    for (x, y) in pts:
        o.Append(mm(x), mm(y))
    b.Add(z)


def circle(cx, cy, r, n=32):
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n)]


h1 = b.FindFootprintByReference("H1")
h1.SetPosition(P(86.0, 89.2)); h1.SetReference("H5")
rule_area(circle(86.0, 89.2, 3.6), COPPER, "vis_H5")

# --- empreinte DT13-6P
fp = pcbnew.FOOTPRINT(b)
fp.SetReference("J7"); fp.SetValue("DT13-6P")
fp.SetFPID(pcbnew.LIB_ID("NAUTIX", "TE_DT13-6P_RA"))
fp.SetAttributes(pcbnew.FP_THROUGH_HOLE | pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_EXCLUDE_FROM_POS_FILES)
fp.SetPosition(P(XC, Y1))
b.Add(fp)
PINS = {1: (-2.40, -36.45), 2: (2.04, -36.45), 3: (6.49, -36.45), 4: (6.49, -30.10), 5: (2.04, -30.10), 6: (-2.40, -30.10)}
NETS = {1: "CANH", 2: "CANL", 3: "GND", 5: "VIN_12V"}
for n, (cx, cz) in PINS.items():
    pad = pcbnew.PAD(fp)
    pad.SetNumber(str(n)); pad.SetAttribute(pcbnew.PAD_ATTRIB_PTH)
    pad.SetShape(pcbnew.PAD_SHAPE_RECT if n == 1 else pcbnew.PAD_SHAPE_CIRCLE)
    pad.SetSize(P(3.0, 3.0)); pad.SetDrillSize(P(1.9, 1.9))
    pad.SetLayerSet(pad.PTHMask())
    pad.SetPosition(P(*to_board(cx, cz))); pad.SetLocalCoord()
    if n in NETS:
        pad.SetNet(net(NETS[n]))
    fp.Add(pad)
for i, (cx, cz) in enumerate([(-8.83, -35.43), (12.92, -35.43), (2.04, -24.00)]):
    pad = pcbnew.PAD(fp)
    pad.SetNumber(""); pad.SetAttribute(pcbnew.PAD_ATTRIB_NPTH)
    pad.SetShape(pcbnew.PAD_SHAPE_CIRCLE)
    pad.SetSize(P(3.0, 3.0)); pad.SetDrillSize(P(3.0, 3.0))
    pad.SetLayerSet(pad.UnplatedHoleMask())
    x, y = to_board(cx, cz)
    pad.SetPosition(P(x, y)); pad.SetLocalCoord()
    fp.Add(pad)
    rule_area(circle(x, y, 3.3), [pcbnew.B_Cu], f"tete_vis_J7_{i}", tracks=True, vias=True, pour=False)
    rule_area(circle(x, y, 2.2), COPPER, f"trou_J7_{i}")


def fp_rect(layer, x0, y0, x1, y1, w):
    for (a, c) in [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]:
        s = pcbnew.FP_SHAPE(fp, pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(P(*a)); s.SetEnd(P(*c)); s.SetLocalCoord(); s.SetLayer(layer); s.SetWidth(mm(w)); fp.Add(s)


bx0, by0 = to_board(-13.6, -39.5)
bx1, _ = to_board(14.6, -39.5)
fx0, fy0 = to_board(-20.89, -19.6)
fx1, _ = to_board(21.91, -19.6)
fp_rect(pcbnew.F_CrtYd, bx0, by0, bx1, Y1, 0.05)
fp_rect(pcbnew.F_Fab, fx0, fy0, fx1, Y1, 0.1)
fp_rect(pcbnew.F_SilkS, bx0, by0, bx1, fy0, 0.15)
t = pcbnew.PCB_TEXT(b)
t.SetText("DT13-6P  1:CANH 2:CANL 3:GND 5:+12V"); t.SetLayer(pcbnew.F_SilkS)
t.SetPosition(P(XC + 1, by0 - 1.4)); t.SetTextSize(P(1.0, 1.0)); t.SetTextThickness(mm(0.15))
b.Add(t)

# --- pistes : CANL sur F.Cu, CANH et +12 V sur B.Cu, masse par les plans
def track(pts, layer, w, netname):
    for a, c in zip(pts, pts[1:]):
        tr = pcbnew.PCB_TRACK(b)
        tr.SetStart(P(*a)); tr.SetEnd(P(*c)); tr.SetLayer(layer); tr.SetWidth(mm(w)); tr.SetNet(net(netname))
        b.Add(tr)


p1 = to_board(*PINS[1]); p2 = to_board(*PINS[2]); p5 = to_board(*PINS[5])
track([p2, (p2[0], 69.3), (8.0, 69.3), (5.0, 66.3), (3.5, 65.0)], pcbnew.F_Cu, 0.25, "CANL")
track([p1, (p1[0], 68.0), (8.0, 68.0), (5.6, 65.6), (5.6, 62.5), (3.5, 62.5)], pcbnew.B_Cu, 0.25, "CANH")
track([p5, (p5[0], 80.4), (1.3, 80.4), (1.3, 57.5), (3.5, 57.5)], pcbnew.B_Cu, 0.6, "VIN_12V")

# --- textes de version
for d in b.GetDrawings():
    if d.GetClass() == "PCB_TEXT":
        s = d.GetText()
        if "v1.1" in s:
            d.SetText(s.replace("v1.1", "v1.2"))

# --- contour : on descend le bord du bas
for d in b.GetDrawings():
    if d.GetLayer() != pcbnew.Edge_Cuts:
        continue
    sx, sy = pcbnew.ToMM(d.GetStart()); ex, ey = pcbnew.ToMM(d.GetEnd())
    if d.GetShape() == pcbnew.SHAPE_T_SEGMENT and abs(sx - ex) < 1e-3:
        if sy < ey:
            d.SetEnd(P(ex, Y1 - 2.0))
        else:
            d.SetStart(P(sx, Y1 - 2.0))
    elif min(sy, ey) >= Y1_OLD - 2.0 - 1e-3:
        d.Move(P(0, Y1 - Y1_OLD))

# vias de couture GND qui gênent les nouvelles pistes
DEL = [(1.5, 56.5), (1.5, 59.0), (1.5, 61.5), (1.5, 64.0), (1.5, 66.5), (5.21, 61.94), (6.5, 64.0), (6.5, 66.5), (4.0, 66.5)]
for tr in list(b.GetTracks()):
    if tr.GetClass() == "PCB_VIA":
        x, y = pcbnew.ToMM(tr.GetPosition())
        if any(abs(x - a) < 0.05 and abs(y - c) < 0.05 for a, c in DEL):
            b.Remove(tr)

b.Save(DST)
b = pcbnew.LoadBoard(DST)
pcbnew.ZONE_FILLER(b).Fill(b.Zones())
b.Save(DST)
bb = b.GetBoardEdgesBoundingBox()
print("ok", pcbnew.ToMM(bb.GetWidth()), pcbnew.ToMM(bb.GetHeight()))
for n in PINS:
    print(n, [round(v, 2) for v in to_board(*PINS[n])])
