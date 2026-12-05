#!/usr/bin/python3
"""Carte NAUTIX v1.4 en 3D (GLB) : textures cuivre/vernis/sérigraphie depuis KiCad, modèles 3D KiCad officiels
(STEP -> GLB via cascadio) placés aux positions des empreintes, modèles simplifiés pour les pièces spécifiques."""
import io, os, re, subprocess, math, json, base64
import numpy as np, trimesh, cairosvg
from PIL import Image, ImageDraw, ImageFilter
import pcbnew

BRD = "/home/claude/pcb/nautix/NAUTIX_v1.4.kicad_pcb"
GLB = "/tmp/k3dglb"
OUT = "/home/claude/viewer3d"
X0, Y0, X1, Y1 = 0.0, -7.8, 90.0, 93.0
PX = 16                      # pixels / mm
T = 1.6
W, H = int((X1 - X0) * PX), int((Y1 - Y0) * PX)

b = pcbnew.LoadBoard(BRD)


# ---------------------------------------------------------------- textures
def layer_mask(layer):
    svg = f"/tmp/tex/{layer}.svg"
    subprocess.run(["kicad-cli", "pcb", "export", "svg", "-l", layer, "--black-and-white", "--page-size-mode", "1",
                    "--exclude-drawing-sheet", "--drill-shape-opt", "0", "-o", svg, BRD], capture_output=True)
    s = open(svg).read()
    s = re.sub(r'width="[^"]*" height="[^"]*" viewBox="[^"]*"',
               f'width="{W}" height="{H}" viewBox="{X0} {Y0} {X1 - X0} {Y1 - Y0}"', s, count=1)
    png = cairosvg.svg2png(bytestring=s.encode(), output_width=W, output_height=H, background_color="white")
    im = Image.open(io.BytesIO(png)).convert("L")
    return 1.0 - np.asarray(im, dtype=np.float32) / 255.0        # 1 = dessin


def outline_alpha():
    im = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(im)
    poly = pcbnew.SHAPE_POLY_SET()
    b.GetBoardPolygonOutlines(poly)
    o = poly.Outline(0)
    pts = [((pcbnew.ToMM(o.CPoint(i).x) - X0) * PX, (pcbnew.ToMM(o.CPoint(i).y) - Y0) * PX) for i in range(o.PointCount())]
    d.polygon(pts, fill=255)
    holes = []
    for f in b.GetFootprints():
        for p in f.Pads():
            ds = p.GetDrillSize()
            if ds.x > 0:
                x, y = pcbnew.ToMM(p.GetPosition())
                holes.append((x, y, pcbnew.ToMM(ds.x) / 2, pcbnew.ToMM(ds.y) / 2, p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH))
    for t in b.GetTracks():
        if t.GetClass() == "PCB_VIA":
            x, y = pcbnew.ToMM(t.GetPosition())
            holes.append((x, y, pcbnew.ToMM(t.GetDrillValue()) / 2, pcbnew.ToMM(t.GetDrillValue()) / 2, False))
    for (x, y, rx, ry, _) in holes:
        r = max(rx, ry)
        d.ellipse([(x - X0 - r) * PX, (y - Y0 - r) * PX, (x - X0 + r) * PX, (y - Y0 + r) * PX], fill=0)
    return np.asarray(im, dtype=np.float32) / 255.0, pts


def side_texture(side):
    cu, mask, silk = (layer_mask(f"{side}.Cu"), layer_mask(f"{side}.Mask"), layer_mask(f"{side}.Silkscreen"))
    fr4 = np.array([150, 140, 95])
    green_dark = np.array([12, 70, 38]); green_cu = np.array([30, 112, 58])
    gold = np.array([205, 172, 95]); white = np.array([240, 240, 235])
    img = np.zeros((H, W, 3), np.float32)
    # sous le vernis : cuivre plus clair que le substrat
    img[:] = green_dark
    img = img * (1 - cu[..., None]) + green_cu * cu[..., None]
    # ouvertures du vernis : cuivre nu (doré façon ENIG/HASL) ou FR4
    pad = (mask * cu)[..., None]
    bare = (mask * (1 - cu))[..., None]
    img = img * (1 - pad) + gold * pad
    img = img * (1 - bare) + fr4 * bare
    sl = (silk * (1 - mask))[..., None]
    img = img * (1 - sl) + white * sl
    # léger grain
    img = np.clip(np.round(img), 0, 255)
    return img.astype(np.uint8)


alpha, outline_pts = outline_alpha()
top = side_texture("F")
bot = side_texture("B")[:, ::-1]                                  # vu de dessous
a8 = (alpha * 255).astype(np.uint8)
Image.fromarray(np.dstack([top, a8])).save(f"{OUT}/top.png")
Image.fromarray(np.dstack([bot, a8[:, ::-1]])).save(f"{OUT}/bot.png")
print("textures", W, H)

# ---------------------------------------------------------------- scène (repère : x mm, y = -y KiCad, z haut)
scene = trimesh.Scene()


def M_place(x, y, rot_deg, z=T):
    return trimesh.transformations.translation_matrix([x, -y, z]) @ trimesh.transformations.rotation_matrix(
        math.radians(rot_deg), [0, 0, 1])


def pbr(rgb, metal=0.0, rough=0.6):
    return trimesh.visual.material.PBRMaterial(baseColorFactor=[*rgb, 255], metallicFactor=metal, roughnessFactor=rough)


def add_mesh(mesh, name, mat, M=np.eye(4)):
    mesh = mesh.copy()
    mesh.visual = trimesh.visual.TextureVisuals(material=mat)
    scene.add_geometry(mesh, node_name=name, geom_name=name, transform=M)


# carte : flancs FR4 (extrusion du contour) + 2 plans texturés
from shapely.geometry import Polygon
poly = Polygon([(x / PX + X0, -(y / PX + Y0)) for x, y in outline_pts])
body = trimesh.creation.extrude_polygon(poly, T * 0.98).apply_translation([0, 0, T * 0.01])
add_mesh(body, "carte_flancs", pbr([120, 110, 70], 0, 0.8))
for nm, z, img, flip in (("carte_dessus", T + 0.002, "top.png", False), ("carte_dessous", -0.002, "bot.png", True)):
    v = np.array([[X0, -Y1, z], [X1, -Y1, z], [X1, -Y0, z], [X0, -Y0, z]])
    uv = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], float)
    if flip:
        uv[:, 0] = 1 - uv[:, 0]
        f = np.array([[0, 2, 1], [0, 3, 2]])
    else:
        f = np.array([[0, 1, 2], [0, 2, 3]])
    m = trimesh.Trimesh(v, f, process=False)
    mat = trimesh.visual.material.PBRMaterial(baseColorTexture=Image.open(f"{OUT}/{img}"), metallicFactor=0.1,
                                              roughnessFactor=0.55, alphaMode="MASK", alphaCutoff=0.5, doubleSided=False)
    m.visual = trimesh.visual.TextureVisuals(uv=uv, material=mat)
    scene.add_geometry(m, node_name=nm, geom_name=nm)

# modèles KiCad
MAP = {"ESP32-WROOM-32D": "ESP32-WROOM-32", "Fuse_1812_4532Metric": "R_1812_4532Metric",
       "HSOP-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.1mm_ThermalVias": "HSOP-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.1mm"}
cache = {}
n_ok, custom = 0, []
for f in b.GetFootprints():
    ref = f.GetReference()
    fpn = str(f.GetFPID().GetLibItemName())
    key = MAP.get(fpn, fpn)
    path = f"{GLB}/{key}.glb"
    x, y = pcbnew.ToMM(f.GetPosition())
    rot = f.GetOrientationDegrees()
    if os.path.exists(path):
        if key not in cache:
            cache[key] = trimesh.load(path, force="scene")
        sc = cache[key]
        off = [0, 0, 0]
        for m in f.Models():
            off = [m.m_Offset.x, m.m_Offset.y, m.m_Offset.z]
        base = M_place(x, y, rot) @ trimesh.transformations.translation_matrix(off) @ np.diag([1000, 1000, 1000, 1])
        for node in sc.graph.nodes_geometry:
            tf, gname = sc.graph[node]
            g = sc.geometry[gname]
            scene.add_geometry(g, node_name=f"{ref}_{node}", geom_name=f"{key}_{gname}", transform=base @ tf)
        n_ok += 1
    else:
        custom.append(ref)

# ---------------------------------------------------------------- modèles simplifiés
silver, dark, black = pbr([200, 202, 205], 0.9, 0.3), pbr([45, 47, 52], 0.0, 0.5), pbr([20, 20, 22], 0.0, 0.6)
greyplast = pbr([70, 72, 76], 0.0, 0.55)


def rbox(sx, sy, sz, r=0.0):
    if r <= 0:
        return trimesh.creation.box([sx, sy, sz]).apply_translation([0, 0, sz / 2])
    from shapely.geometry import box as sbox
    p = sbox(-sx / 2 + r, -sy / 2 + r, sx / 2 - r, sy / 2 - r).buffer(r, resolution=8)
    return trimesh.creation.extrude_polygon(p, sz)


def fpM(ref):
    f = b.FindFootprintByReference(ref)
    x, y = pcbnew.ToMM(f.GetPosition())
    return M_place(x, y, f.GetOrientationDegrees())


# U1 SIM7600E-H : module 30 × 30 × 2,9 (PCB vert + capot métal)
M = fpM("U1")
add_mesh(rbox(30, 30, 0.8), "U1_pcb", pbr([25, 80, 45], 0, 0.6), M)
add_mesh(rbox(27.6, 27.6, 2.1, 0.6), "U1_capot", silver, M @ trimesh.transformations.translation_matrix([0, 0, 0.8]))
# J6 support nano-SIM (capot métal à charnière)
f6 = b.FindFootprintByReference("J6")
M = fpM("J6")
add_mesh(rbox(12.3, 13.6, 1.45, 0.3), "J6_capot", silver, M)
# J5 microSD DM3AT : corps métal
M = fpM("J5")
add_mesh(rbox(14.0, 15.2, 1.68, 0.3), "J5_corps", silver, M @ trimesh.transformations.translation_matrix([0.0, 0.0, 0]))
# J4 USB-C vertical : coque 8,94 × 4,6 × 6,5 avec ouverture noire
M = fpM("J4")
add_mesh(rbox(8.94, 4.6, 6.5, 1.6), "J4_coque", silver, M)
add_mesh(rbox(8.34, 2.56, 0.3, 1.2), "J4_ouverture", black, M @ trimesh.transformations.translation_matrix([0, 0, 6.45]))
add_mesh(rbox(6.6, 0.7, 0.32), "J4_languette", greyplast, M @ trimesh.transformations.translation_matrix([0, 0, 6.5]))
# J7 Deutsch DT13-6P coudée : corps arrière, collerette, nez d'accouplement
xc = 24.0 - 2.04
axis = T + 17.86
fl_x0, fl_x1 = xc - 20.89, xc + 21.91
add_mesh(trimesh.creation.box([28.2, 21.4, 28.0]).apply_translation([(8.36 + 36.56) / 2, -(69.0 + 90.4) / 2, T + 14.0]),
         "J7_corps", greyplast)
fl = rbox(fl_x1 - fl_x0, 35.26, 3.0, 4.0)       # plaque dans le plan XZ
fl.apply_transform(trimesh.transformations.rotation_matrix(math.radians(90), [1, 0, 0]))
fl.apply_translation([(fl_x0 + fl_x1) / 2, -(90.39), axis])
add_mesh(fl, "J7_collerette", dark)
nose = rbox(24.6, 21.3, 16.0, 6.2)
nose.apply_transform(trimesh.transformations.rotation_matrix(math.radians(90), [1, 0, 0]))
nose.apply_translation([xc + 0.505, -(93.39), axis])
add_mesh(nose, "J7_nez", greyplast)
# AE1 antenne 4G ADCH002 (céramique sur FR4 bleu) ; AE2 patch GPS 18 x 18 x 4 (céramique + électrode argent)
M = fpM("AE1")
add_mesh(rbox(23.0, 3.5, 1.6, 0.2), "AE1_corps", pbr([30, 90, 170], 0.0, 0.5), M)
for lx in (-10.4, -0.1, 2.6, 5.3, 10.4):
    add_mesh(rbox(1.2, 3.52, 0.05), f"AE1_pad{lx}", pbr([205, 172, 95], 0.9, 0.3), M @ trimesh.transformations.translation_matrix([lx, 0, 1.6]))
M = fpM("AE2") @ trimesh.transformations.translation_matrix([0, -1.0, 0])
add_mesh(rbox(18.0, 18.0, 4.0, 0.4), "AE2_ceramique", pbr([214, 190, 140], 0.0, 0.7), M)
add_mesh(rbox(14.0, 14.0, 0.06, 0.6), "AE2_electrode", pbr([200, 202, 205], 0.9, 0.35), M @ trimesh.transformations.translation_matrix([0, 0, 4.0]))
add_mesh(trimesh.creation.cylinder(radius=0.55, height=0.4, sections=20).apply_translation([0, 0, 4.25]), "AE2_picot", pbr([200, 202, 205], 0.9, 0.3), fpM("AE2"))
print("modèles KiCad", n_ok, "| simplifiés", [r for r in custom if r[0] in "UJ"])

glb = scene.export(file_type="glb")
open(f"{OUT}/nautix_carte.glb", "wb").write(glb)
json.dump({"glb": base64.b64encode(glb).decode()}, open(f"{OUT}/carte_glb.json", "w"))
print("glb", len(glb) // 1024, "ko")
