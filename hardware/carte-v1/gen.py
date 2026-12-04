#!/usr/bin/python3
# Genere la carte NAUTIX (placement + nets + contour + plans) pour KiCad 7.
import sys, importlib
sys.path.insert(0, "/home/claude/pcb/nautix")
import pcbnew
import parts
importlib.reload(parts)

W, H = 90.0, 68.0
OUT = sys.argv[1] if len(sys.argv) > 1 else "/home/claude/pcb/nautix/nautix.kicad_pcb"
mm = pcbnew.FromMM


def V(x, y):
    return pcbnew.VECTOR2I(mm(x), mm(y))


b = pcbnew.BOARD()
b.SetCopperLayerCount(4)
ds = b.GetDesignSettings()
ds.SetBoardThickness(mm(1.6))
# Regles JLCPCB 4 couches (marge confortable)
ds.m_TrackMinWidth = mm(0.127)
ds.m_MinClearance = mm(0.127)
ds.m_ViasMinSize = mm(0.45)
ds.m_MinThroughDrill = mm(0.2)
ds.m_HoleToHoleMin = mm(0.25)
ds.m_CopperEdgeClearance = mm(0.3)

# Classes de nets
nc = ds.m_NetSettings
default = nc.m_DefaultNetClass
default.SetClearance(mm(0.127)); default.SetTrackWidth(mm(0.18)); default.SetViaDiameter(mm(0.45)); default.SetViaDrill(mm(0.2))
power = pcbnew.NETCLASS("Power")
power.SetClearance(mm(0.2)); power.SetTrackWidth(mm(0.6)); power.SetViaDiameter(mm(0.7)); power.SetViaDrill(mm(0.35))
nc.m_NetClasses["Power"] = power
POWER_NETS = ["V3V8", "VIN_12V", "VIN_F", "VIN_P", "SW", "VLDO_IN", "V3V3", "VBUS"]

nets = {}


def net(name):
    if name not in nets:
        n = pcbnew.NETINFO_ITEM(b, name)
        b.Add(n)
        nets[name] = n
    return nets[name]


for (ref, lib, fp, value, lcsc, x, y, rot, pads) in parts.P:
    m = pcbnew.FootprintLoad(lib, fp)
    if m is None:
        raise SystemExit("empreinte introuvable: %s %s" % (lib, fp))
    m.SetReference(ref)
    m.SetValue(value)
    m.SetFPID(pcbnew.LIB_ID(lib.split("/")[-1].replace(".pretty", ""), fp))
    if lcsc:
        try:
            m.SetField("LCSC", lcsc)
        except Exception:
            pass
    b.Add(m)
    m.SetPosition(V(x, y))
    m.SetOrientationDegrees(rot)
    known = set()
    for p in m.Pads():
        num = p.GetNumber()
        if num in pads and pads[num]:
            p.SetNet(net(pads[num]))
        known.add(num)
    missing = [k for k in pads if k not in known]
    if missing:
        print("ATTENTION %s: pads absents %s" % (ref, missing))

for n in POWER_NETS:
    if n in nets:
        nc.m_NetClassPatternAssignments if False else None
# affectation des classes par nom de net
try:
    for n in POWER_NETS:
        nc.SetNetclassPatternAssignment(n, "Power")
except Exception:
    pass

# Contour avec coins arrondis (rayon 2 mm)
r = 2.0
edge = pcbnew.Edge_Cuts


def seg(x1, y1, x2, y2):
    s = pcbnew.PCB_SHAPE(b)
    s.SetShape(pcbnew.SHAPE_T_SEGMENT)
    s.SetStart(V(x1, y1)); s.SetEnd(V(x2, y2)); s.SetLayer(edge); s.SetWidth(mm(0.1))
    b.Add(s)


def arc(cx, cy, sx, sy, deg):
    s = pcbnew.PCB_SHAPE(b)
    s.SetShape(pcbnew.SHAPE_T_ARC)
    s.SetCenter(V(cx, cy)); s.SetStart(V(sx, sy)); s.SetArcAngleAndEnd(pcbnew.EDA_ANGLE(deg, pcbnew.DEGREES_T))
    s.SetLayer(edge); s.SetWidth(mm(0.1))
    b.Add(s)


seg(r, 0, W - r, 0); seg(W, r, W, H - r); seg(W - r, H, r, H); seg(0, H - r, 0, r)
arc(W - r, r, W - r, 0, 90); arc(W - r, H - r, W, H - r, 90); arc(r, H - r, r, H, 90); arc(r, r, 0, r, 90)


def zone(netname, layer, prio=0, pts=None):
    z = pcbnew.ZONE(b)
    z.SetLayer(layer)
    z.SetNet(net(netname))
    z.SetAssignedPriority(prio)
    z.SetLocalClearance(mm(0.25))
    z.SetMinThickness(mm(0.2))
    z.SetThermalReliefGap(mm(0.3))
    z.SetThermalReliefSpokeWidth(mm(0.4))
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    o = z.Outline(); o.NewOutline()
    for (x, y) in (pts or [(0, 0), (W, 0), (W, H), (0, H)]):
        o.Append(mm(x), mm(y))
    b.Add(z)
    return z


# Plan de masse plein en couche 2, masse aussi sur 1 et 4 ; couche 3 = 4 V (modem) + 3,3 V
zone("GND", pcbnew.In1_Cu, 0)
zone("GND", pcbnew.F_Cu, 0)
zone("GND", pcbnew.B_Cu, 0)
zone("V3V8", pcbnew.In2_Cu, 1, [(44, 8), (W, 8), (W, 50.5), (53, 50.5), (53, 67.5), (30, 67.5), (30, 54), (44, 54)])  # buck -> modem
zone("V3V3", pcbnew.In2_Cu, 0)                                                   # le reste

# Zone interdite sous l'antenne de l'ESP32 (en dehors de la carte de toute facon) : rien a faire.
# Zone interdite cuivre autour de l'antenne GNSS / 4G : on laisse la masse, pistes courtes.


# Couloir sans pistes en couche 3 pour que le plan 4 V relie bien le buck au modem
ko = pcbnew.ZONE(b)
ko.SetIsRuleArea(True); ko.SetDoNotAllowTracks(True); ko.SetDoNotAllowVias(False); ko.SetDoNotAllowPads(False)
ko.SetDoNotAllowCopperPour(False); ko.SetDoNotAllowFootprints(False)
ko.SetLayer(pcbnew.In2_Cu)
o = ko.Outline(); o.NewOutline()
for (x, y) in [(40, 46), (60, 46), (60, 60), (40, 60)]:
    o.Append(mm(x), mm(y))
b.Add(ko)

pcbnew.SaveBoard(OUT, b)
print("ok", len(parts.P), "composants,", len(nets), "nets ->", OUT)
