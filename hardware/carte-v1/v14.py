#!/usr/bin/python3
"""Carte v1.4 : antennes intégrées.
- 4G : MyAntenna ADCH002 (LCSC C22467621, 23 x 3,5 x 1,6 mm, 824-960 / 1710-2700 MHz) au bord droit, avec la
  zone sans cuivre et le réseau d'adaptation de la fiche technique (série 22 nH / 2,2 nH / 4,3 nH sur les broches 1-2-3,
  18 nH à la masse, 0 R en série, capa NC côté module).
- GPS : patch céramique 18 x 18 x 4 mm à picot (kinghelm KH-GPS181804-WY, LCSC C962215) en haut, au-dessus du plan de masse,
  alimenté par la face dessous jusqu'à la broche 79 du SIM7600.
- Retrait des U.FL J2/J3 et des réseaux R1/C8/C9/R2, H4 décalé, MDM_TXD repassé dessous pour libérer la zone du patch."""
import math
import pcbnew

SRC, DST = "NAUTIX_v1.3.kicad_pcb", "NAUTIX_v1.4.kicad_pcb"
KL = "/usr/share/kicad/footprints/"
mm = pcbnew.FromMM
V = lambda x, y: pcbnew.VECTOR2I(mm(x), mm(y))
F, B = pcbnew.F_Cu, pcbnew.B_Cu
b = pcbnew.LoadBoard(SRC)


def net(name):
    n = b.FindNet(name)
    if n is None:
        n = pcbnew.NETINFO_ITEM(b, name)
        b.Add(n)
    return n


def track(name, layer, w, pts):
    for a, c in zip(pts, pts[1:]):
        t = pcbnew.PCB_TRACK(b); t.SetStart(V(*a)); t.SetEnd(V(*c)); t.SetWidth(mm(w)); t.SetLayer(layer)
        t.SetNet(net(name)); b.Add(t)


def via(name, x, y, d=0.45, dr=0.2):
    v = pcbnew.PCB_VIA(b); v.SetPosition(V(x, y)); v.SetWidth(mm(d)); v.SetDrill(mm(dr))
    v.SetLayerPair(F, B); v.SetViaType(pcbnew.VIATYPE_THROUGH); v.SetNet(net(name)); b.Add(v)


def lib_fp(lib, name, ref, value, x, y, rot, nets):
    fp = pcbnew.FootprintLoad(KL + lib, name)
    fp.SetReference(ref); fp.SetValue(value)
    b.Add(fp)
    fp.SetPosition(V(x, y)); fp.SetOrientationDegrees(rot)
    for p in fp.Pads():
        if p.GetNumber() in nets:
            p.SetNet(net(nets[p.GetNumber()]))
    fp.Reference().SetVisible(False)
    return fp


def outline(fp, layer, w, x0, y0, x1, y1, cx, cy):
    for (a, c) in [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]:
        s = pcbnew.FP_SHAPE(fp, pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(V(cx + a[0], cy + a[1])); s.SetEnd(V(cx + c[0], cy + c[1])); s.SetLocalCoord()
        s.SetLayer(layer); s.SetWidth(mm(w)); fp.Add(s)


# ------------------------------------------------------------------ antenne 4G ADCH002 (AE1)
AX, AY, AROT = 87.85, 32.0, 270.0
ae1 = pcbnew.FOOTPRINT(b)
ae1.SetReference("AE1"); ae1.SetValue("ADCH002 4G")
ae1.SetFPID(pcbnew.LIB_ID("NAUTIX", "ANT-SMD_L23.0-W3.5_ADCH002"))
ae1.SetAttributes(pcbnew.FP_SMD)
ae1.SetPosition(V(AX, AY))
b.Add(ae1)
for num, lx, nn in [("4", -10.4, None), ("1", -0.1, "ANT_P1"), ("2", 2.6, "ANT_P2"), ("3", 5.3, "ANT_P3"), ("5", 10.4, None)]:
    p = pcbnew.PAD(ae1); p.SetNumber(num); p.SetAttribute(pcbnew.PAD_ATTRIB_SMD); p.SetShape(pcbnew.PAD_SHAPE_RECT)
    p.SetSize(V(1.2, 3.5)); p.SetLayerSet(p.SMDMask()); p.SetPosition(V(AX + lx, AY)); p.SetLocalCoord()
    if nn:
        p.SetNet(net(nn))
    ae1.Add(p)
outline(ae1, pcbnew.F_Fab, 0.1, -11.5, -1.75, 11.5, 1.75, AX, AY)
outline(ae1, pcbnew.F_CrtYd, 0.05, -11.8, -2.0, 11.8, 2.0, AX, AY)
ae1.SetOrientationDegrees(AROT)
ae1.Reference().SetVisible(False); ae1.Value().SetVisible(False)

# zone sans cuivre (toutes couches) : pas de remplissage ni de via ; pistes et pastilles du réseau autorisées
KO = (81.0, 12.0, 90.0, 51.5)
z = pcbnew.ZONE(b)
z.SetIsRuleArea(True); z.SetZoneName("antenne_4G")
z.SetDoNotAllowCopperPour(True); z.SetDoNotAllowVias(True)
z.SetDoNotAllowTracks(False); z.SetDoNotAllowPads(False); z.SetDoNotAllowFootprints(False)
ls = pcbnew.LSET(); [ls.AddLayer(l) for l in (F, pcbnew.In1_Cu, pcbnew.In2_Cu, B)]
z.SetLayerSet(ls)
o = z.Outline(); o.NewOutline()
for (x, y) in [(KO[0], KO[1]), (KO[2], KO[1]), (KO[2], KO[3]), (KO[0], KO[3])]:
    o.Append(mm(x), mm(y))
b.Add(z)

# réseau d'adaptation (valeurs de la fiche technique MyAntenna)
L0402 = ("Inductor_SMD.pretty", "L_0402_1005Metric")
lib_fp(*L0402, "L2", "22nH", 84.0, 31.9, 0, {"1": "ANT_NODE", "2": "ANT_P1"})
lib_fp(*L0402, "L3", "2.2nH", 84.0, 34.6, 0, {"1": "ANT_NODE", "2": "ANT_P2"})
lib_fp(*L0402, "L4", "4.3nH", 84.0, 37.3, 0, {"1": "ANT_NODE", "2": "ANT_P3"})
lib_fp(*L0402, "L5", "18nH", 81.4, 33.25, 0, {"1": "GND", "2": "ANT_NODE"})
lib_fp("Resistor_SMD.pretty", "R_0402_1005Metric", "R30", "0R", 81.4, 36.0, 0, {"1": "ANT_MAIN_M", "2": "ANT_NODE"})
lib_fp("Capacitor_SMD.pretty", "C_0402_1005Metric", "C28", "NC", 79.52, 37.8, 0, {"1": "GND", "2": "ANT_MAIN_M"})

W50 = 0.36   # microstrip 50 ohms sur F.Cu au-dessus du plan GND interne (préimprégné 0,21 mm)
for nn, y in (("ANT_P1", 31.9), ("ANT_P2", 34.6), ("ANT_P3", 37.3)):
    track(nn, F, W50, [(86.6, y), (84.48, y)])
    track("ANT_NODE", F, W50, [(83.52, y), (82.6, y)])
track("ANT_NODE", F, W50, [(82.6, 31.9), (82.6, 37.3)])
track("ANT_NODE", F, W50, [(82.6, 33.25), (81.88, 33.25)])
track("ANT_NODE", F, W50, [(82.6, 36.0), (81.88, 36.0)])
track("ANT_MAIN_M", F, W50, [(80.92, 36.0), (80.0, 36.0), (80.0, 39.6), (79.1, 40.5), (77.1, 40.5)])
track("GND", F, 0.3, [(80.92, 33.25), (80.2, 33.25)])
via("GND", 80.2, 33.25)

# ------------------------------------------------------------------ patch GPS (AE2)
PX, PY, PROT = 54.8, 4.3, 180.0          # picot ; le centre du patch est 1,0 mm au-dessus (vers le haut de la carte)
ae2 = pcbnew.FOOTPRINT(b)
ae2.SetReference("AE2"); ae2.SetValue("Patch GPS 18x18x4")
ae2.SetFPID(pcbnew.LIB_ID("NAUTIX", "GPS-ANT-TH_L18.0-W18.0"))
ae2.SetAttributes(pcbnew.FP_THROUGH_HOLE)
ae2.SetPosition(V(PX, PY))
b.Add(ae2)
p = pcbnew.PAD(ae2); p.SetNumber("1"); p.SetAttribute(pcbnew.PAD_ATTRIB_PTH); p.SetShape(pcbnew.PAD_SHAPE_CIRCLE)
p.SetSize(V(1.8, 1.8)); p.SetDrillSize(V(1.1, 1.1)); p.SetLayerSet(p.PTHMask()); p.SetPosition(V(PX, PY)); p.SetLocalCoord()
p.SetNet(net("ANT_GNSS_M")); ae2.Add(p)
outline(ae2, pcbnew.F_Fab, 0.1, -9.0, -8.0, 9.0, 10.0, PX, PY)
outline(ae2, pcbnew.F_CrtYd, 0.05, -9.25, -8.25, 9.25, 10.25, PX, PY)
outline(ae2, pcbnew.F_SilkS, 0.12, -9.2, -8.2, 9.2, 10.2, PX, PY)
ae2.SetOrientationDegrees(PROT)
ae2.Reference().SetVisible(False); ae2.Value().SetVisible(False)
# alimentation : face dessous jusqu'à la broche 79 (pas de piste sous l'électrode de masse du patch)
track("ANT_GNSS_M", B, W50, [(PX, PY), (PX, 12.3), (53.5, 13.6)])
via("ANT_GNSS_M", 53.5, 13.6)
track("ANT_GNSS_M", F, W50, [(53.5, 13.6), (53.5, 14.9)])

# ------------------------------------------------------------------ MDM_TXD repassé dessous (dégage la face du patch)
via("MDM_TXD", 43.43, 10.37)
track("MDM_TXD", B, 0.18, [(43.43, 10.37), (45.6, 8.2), (45.6, 2.4), (60.5, 2.4), (62.6, 4.5), (62.6, 12.8), (62.0, 13.4)])
via("MDM_TXD", 62.0, 13.4)
track("MDM_TXD", F, 0.18, [(62.0, 13.4), (61.5, 13.9), (61.5, 14.9)])

# ------------------------------------------------------------------ H4 décalé (laisse la place au patch)
DX = -2.0
b.FindFootprintByReference("H4").Move(V(DX, 0))
for zz in b.Zones():
    if zz.GetZoneName() == "vis_H4":
        zz.Move(V(DX, 0))

# ------------------------------------------------------------------ textes
for d in b.GetDrawings():
    if isinstance(d, pcbnew.PCB_TEXT):
        t = d.GetText()
        if t.startswith("NAUTIX by WinO  v1"):
            d.SetText("NAUTIX by WinO  v1.4"); d.SetPosition(V(73.0, -5.6))
            d.SetTextSize(V(1.0, 1.0)); d.SetTextThickness(mm(0.15))
        elif t == "GPS":
            d.SetPosition(V(54.5, -6.7))
        elif t == "4G":
            d.SetPosition(V(85.5, 50.3))
        elif "carte v1.3" in t:
            d.SetText(t.replace("v1.3", "v1.4"))

# ------------------------------------------------------------------ suppressions (en dernier)
kill_fp = [b.FindFootprintByReference(r) for r in ("J2", "R1", "C8", "C9", "J3", "R2")]
OLD_TXD = {((43.43, 10.37), (58.09, 10.37)), ((58.09, 10.37), (61.5, 13.78)), ((61.5, 13.78), (61.5, 14.9))}
new_items = set()
kill_t = []
for t in b.GetTracks():
    nn = t.GetNetname()
    if t.GetClass() == "PCB_VIA":
        x, y = pcbnew.ToMM(t.GetPosition())
        if nn == "GND" and (KO[0] - 0.4 < x < KO[2] and KO[1] - 0.4 < y < KO[3] + 0.4):
            kill_t.append(t)
        continue
    s = tuple(round(v, 2) for v in pcbnew.ToMM(t.GetStart())); e = tuple(round(v, 2) for v in pcbnew.ToMM(t.GetEnd()))
    if nn in ("ANT_MAIN", "ANT_GNSS") or (nn == "ANT_GNSS_M" and abs(pcbnew.ToMM(t.GetWidth()) - 0.18) < 1e-3) \
            or (nn == "ANT_MAIN_M" and abs(pcbnew.ToMM(t.GetWidth()) - 0.18) < 1e-3) \
            or (nn == "MDM_TXD" and ((s, e) in OLD_TXD or (e, s) in OLD_TXD)):
        kill_t.append(t)
print("suppressions :", len(kill_fp), "empreintes,", len(kill_t), "pistes/vias")
for f in kill_fp:
    b.Remove(f)
for t in kill_t:
    b.Remove(t)
b.Save(DST)

b = pcbnew.LoadBoard(DST)
# vias de couture GND qui gênent les nouvelles pistes dessous / l'alimentation du patch
segs = [(pcbnew.ToMM(t.GetStart()), pcbnew.ToMM(t.GetEnd()), pcbnew.ToMM(t.GetWidth()))
        for t in b.GetTracks() if t.GetClass() == "PCB_TRACK" and t.GetNetname() in ("MDM_TXD", "ANT_GNSS_M") and t.GetLayer() == B]


def dseg(p, a, c):
    ax, ay = a; cx, cy = c; px, py = p
    L = (cx - ax) ** 2 + (cy - ay) ** 2
    u = 0 if L == 0 else max(0, min(1, ((px - ax) * (cx - ax) + (py - ay) * (cy - ay)) / L))
    return math.hypot(px - ax - u * (cx - ax), py - ay - u * (cy - ay))


bad = []
for t in b.GetTracks():
    if t.GetClass() == "PCB_VIA" and t.GetNetname() == "GND":
        x, y = pcbnew.ToMM(t.GetPosition()); r = pcbnew.ToMM(t.GetWidth()) / 2
        if any(dseg((x, y), a, c) < r + w / 2 + 0.2 for a, c, w in segs) or math.hypot(x - PX, y - PY) < 2.0:
            bad.append(t)
for t in bad:
    b.Remove(t)
print("vias GND retirées :", len(bad))
b.Save(DST)
b = pcbnew.LoadBoard(DST)
pcbnew.ZONE_FILLER(b).Fill(b.Zones())
b.Save(DST)
print("ok")
