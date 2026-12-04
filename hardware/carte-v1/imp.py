#!/usr/bin/python3
# Importe un fichier .ses (Freerouting) dans la carte : pistes et vias.
import pcbnew, sys, re

b = pcbnew.LoadBoard(sys.argv[1])
ses = open(sys.argv[2]).read()
res = re.search(r"\(resolution (\w+) (\d+)\)", ses)
unit, div = res.group(1), float(res.group(2))
scale = {"um": 1000.0, "mm": 1e6, "mil": 25400.0}[unit] / div  # -> nm


def P(x, y):
    return pcbnew.VECTOR2I(int(round(float(x) * scale)), int(round(-float(y) * scale)))


layers = {"F.Cu": pcbnew.F_Cu, "In1.Cu": pcbnew.In1_Cu, "In2.Cu": pcbnew.In2_Cu, "B.Cu": pcbnew.B_Cu}
# vias declares dans le DSN de la librairie de session : "Via[0-3]_500:250_um"
nets = b.GetNetsByName()
ntr = nvia = 0
no = ses.find("(network_out")
for m in re.finditer(r'\(net ("?)([^"\s()]+)\1\s', ses[no:]):
    name = m.group(2)
    start = no + m.end()
    # trouver la fin du bloc net (parentheses equilibrees)
    depth, i = 1, start
    while depth:
        c = ses[i]
        depth += (c == "(") - (c == ")")
        i += 1
    blk = ses[start:i]
    netinfo = nets[name] if nets.has_key(name) else None
    for w in re.finditer(r"\(path (\S+) (\d+(?:\.\d+)?)\s+([-\d.\s]+)\)", blk):
        lay, width, coords = w.group(1), float(w.group(2)), w.group(3).split()
        pts = [P(coords[k], coords[k + 1]) for k in range(0, len(coords) - 1, 2)]
        for a, c in zip(pts, pts[1:]):
            t = pcbnew.PCB_TRACK(b)
            t.SetStart(a); t.SetEnd(c); t.SetWidth(int(width * scale)); t.SetLayer(layers[lay])
            if netinfo: t.SetNet(netinfo)
            b.Add(t); ntr += 1
    for v in re.finditer(r'\(via "?Via\[0-3\]_(\d+):(\d+)_um"? ([-\d.]+) ([-\d.]+)', blk):
        d, dr, x, y = v.groups()
        via = pcbnew.PCB_VIA(b)
        via.SetPosition(P(x, y)); via.SetWidth(int(d) * 1000); via.SetDrill(int(dr) * 1000)
        via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu); via.SetViaType(pcbnew.VIATYPE_THROUGH)
        if netinfo: via.SetNet(netinfo)
        b.Add(via); nvia += 1
f = pcbnew.ZONE_FILLER(b); f.Fill(b.Zones())
pcbnew.SaveBoard(sys.argv[3], b)
print("pistes", ntr, "vias", nvia)
