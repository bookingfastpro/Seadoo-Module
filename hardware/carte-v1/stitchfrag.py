#!/usr/bin/python3
import pcbnew, math, sys
b=pcbnew.LoadBoard("NAUTIX_v1.2.kicad_pcb")
mm=pcbnew.FromMM; gnd=b.FindNet("GND")
segs=[];circ=[]
for t in b.GetTracks():
    if t.GetClass()=="PCB_VIA":
        p=t.GetPosition();circ.append((pcbnew.ToMM(p.x),pcbnew.ToMM(p.y),pcbnew.ToMM(t.GetWidth())/2))
    else:
        s,e=t.GetStart(),t.GetEnd();segs.append((pcbnew.ToMM(s.x),pcbnew.ToMM(s.y),pcbnew.ToMM(e.x),pcbnew.ToMM(e.y),pcbnew.ToMM(t.GetWidth())/2))
rects=[]
for f in b.GetFootprints():
    for p in f.Pads():
        bb=p.GetBoundingBox();rects.append((pcbnew.ToMM(bb.GetX()),pcbnew.ToMM(bb.GetY()),pcbnew.ToMM(bb.GetRight()),pcbnew.ToMM(bb.GetBottom())))
rules=[]
for z in b.Zones():
    if z.GetIsRuleArea() and z.GetDoNotAllowVias():
        rules.append(z.Outline())
def dseg(px,py,x1,y1,x2,y2):
    dx,dy=x2-x1,y2-y1;L=dx*dx+dy*dy
    t=0 if L==0 else max(0,min(1,((px-x1)*dx+(py-y1)*dy)/L))
    return math.hypot(px-x1-t*dx,py-y1-t*dy)
def ok(x,y):
    r=0.3+0.25
    for s in segs:
        if dseg(x,y,*s[:4])-s[4]<r: return False
    for c in circ:
        if math.hypot(x-c[0],y-c[1])-c[2]<r+0.6: return False
    for q in rects:
        dx=max(q[0]-x,0,x-q[2]);dy=max(q[1]-y,0,y-q[3])
        if math.hypot(dx,dy)<r: return False
    for o in rules:
        if o.Collide(pcbnew.VECTOR2I(mm(x),mm(y)),mm(0.6)): return False
    return 1.0<=x<=89.0 and y<=92.0
import pcbnew as P2
fz=[z for z in b.Zones() if (not z.GetIsRuleArea()) and z.GetNetname()=="GND" and z.GetLayer()==pcbnew.F_Cu][0].GetFilledPolysList(pcbnew.F_Cu)
frag=fz.Outline(1)
n=0
for yi in range(106,128):
    for xi in range(8,38):
        x,y=xi/2.0,yi/2.0
        if n<3 and frag.PointInside(pcbnew.VECTOR2I(mm(x),mm(y))) and ok(x,y):
            v=pcbnew.PCB_VIA(b);v.SetPosition(pcbnew.VECTOR2I(mm(x),mm(y)));v.SetWidth(mm(0.6));v.SetDrill(mm(0.3));v.SetNet(gnd);b.Add(v);circ.append((x,y,0.3));n+=1
pcbnew.ZONE_FILLER(b).Fill(b.Zones())
b.Save("NAUTIX_v1.2.kicad_pcb");print("vias",n)
