#!/usr/bin/python3
"""Carte v1.1 : contour agrandi (antenne ESP32 sur la carte, au bord), 4 trous M3, zones etendues.
Le routage de la v1 est conserve tel quel."""
import pcbnew

SRC, DST = "NAUTIX_v1.kicad_pcb", "NAUTIX_v1.1.kicad_pcb"
X0, X1, Y0, Y1, R = 0.0, 90.0, -7.8, 75.2, 2.0
HOLES = [(4.0, 71.6), (86.0, 71.6), (86.0, -3.9), (44.0, -3.9)]
mm = pcbnew.FromMM
P = lambda x, y: pcbnew.VECTOR2I(mm(x), mm(y))

b = pcbnew.LoadBoard(SRC)
COPPER = [pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu]

# --- zones pleine carte -> nouveau contour
for z in b.Zones():
    o = z.Outline()
    pts = [(round(pcbnew.ToMM(o.CVertex(i).x), 2), round(pcbnew.ToMM(o.CVertex(i).y), 2)) for i in range(o.TotalVertices())]
    if sorted(pts) == sorted([(0, 0), (90, 0), (90, 68), (0, 68)]):
        o.RemoveAllContours(); o.NewOutline()
        for (x, y) in [(X0, Y0), (X1, Y0), (X1, Y1), (X0, Y1)]:
            o.Append(mm(x), mm(y))


def keepout(pts=None, circle=None, name=""):
    z = pcbnew.ZONE(b)
    z.SetIsRuleArea(True)
    ls = pcbnew.LSET()
    for l in COPPER:
        ls.AddLayer(l)
    z.SetLayerSet(ls)
    z.SetDoNotAllowCopperPour(True); z.SetDoNotAllowTracks(True); z.SetDoNotAllowVias(True)
    z.SetDoNotAllowPads(False); z.SetDoNotAllowFootprints(False)
    z.SetZoneName(name)
    o = z.Outline(); o.NewOutline()
    if circle:
        import math
        cx, cy, r = circle
        for i in range(32):
            a = 2 * math.pi * i / 32
            o.Append(mm(cx + r * math.cos(a)), mm(cy + r * math.sin(a)))
    else:
        for (x, y) in pts:
            o.Append(mm(x), mm(y))
    b.Add(z)


# --- antenne ESP32 (module x 4,95..23,05 ; antenne y -6,79..-0,8) : aucun cuivre dessous ni autour
keepout([(X0, Y0), (38.5, Y0), (38.5, -0.2), (X0, -0.2)], name="antenne_ESP32")

# --- trous de fixation M3 (non metallises) + cercle sans cuivre pour la tete de vis
lib = "/usr/share/kicad/footprints/MountingHole.pretty"
for i, (x, y) in enumerate(HOLES, 1):
    fp = pcbnew.FootprintLoad(lib, "MountingHole_3.2mm_M3")
    fp.SetReference(f"H{i}"); fp.SetValue("M3")
    fp.SetPosition(P(x, y)); fp.Reference().SetVisible(False)
    fp.SetAttributes(fp.GetAttributes() | pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_EXCLUDE_FROM_POS_FILES)
    b.Add(fp)
    keepout(circle=(x, y, 3.6), name=f"vis_H{i}")

# --- textes
for d in b.GetDrawings():
    if d.GetClass() == "PCB_TEXT":
        t = d.GetText()
        if t == "NAUTIX by WinO  v1":
            d.SetText("NAUTIX by WinO  v1.1"); d.SetPosition(P(62, -3.9))
        elif "carte v1 -" in t:
            d.SetText(t.replace("carte v1 -", "carte v1.1 -"))

# --- contour : on deplace les bords haut/bas existants (pas de suppression, SWIG n'aime pas)
for d in b.GetDrawings():
    if d.GetLayer() != pcbnew.Edge_Cuts:
        continue
    sx, sy = pcbnew.ToMM(d.GetStart()); ex, ey = pcbnew.ToMM(d.GetEnd())
    if d.GetShape() == pcbnew.SHAPE_T_SEGMENT and abs(sx - ex) < 1e-3:      # bord vertical
        ys = sorted([sy, ey])
        top, bot = (Y0 + R, Y1 - R)
        if sy < ey:
            d.SetStart(P(sx, top)); d.SetEnd(P(ex, bot))
        else:
            d.SetStart(P(sx, bot)); d.SetEnd(P(ex, top))
    elif max(sy, ey) <= 2.0 + 1e-3:
        d.Move(P(0, Y0))
    elif min(sy, ey) >= 66.0 - 1e-3:
        d.Move(P(0, Y1 - 68.0))

filler = pcbnew.ZONE_FILLER(b)
filler.Fill(b.Zones())
b.Save(DST)
bb = b.GetBoardEdgesBoundingBox()
print("ok", pcbnew.ToMM(bb.GetWidth()), pcbnew.ToMM(bb.GetHeight()))
