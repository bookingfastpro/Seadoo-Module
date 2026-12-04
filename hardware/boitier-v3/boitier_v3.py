#!/usr/bin/env python3
"""
Boîtier étanche NAUTIX v3, fait pour la carte NAUTIX v1.2 (90 × 100,8 mm) avec embase Deutsch DT13-6P soudée.

Génère :  python3 boitier_v3.py   ->  boitier_v3_fond.stl, boitier_v3_couvercle.stl
Dépendances : pip install manifold3d trimesh numpy matplotlib

Repère intérieur (vue de dessus, mm) :
  X 0..ZC        zone libre devant l'USB-C (câble coudé, couvercle ouvert), buzzer Ø12 sur la paroi X=0
  X ZC..L        carte v1.2, vissée sur 4 plots (vis plastique Ø2,9) + tenue par l'embase DT13-6P
  Y 0            paroi avant : l'embase DT13-6P (soudée sur la carte) la traverse, collerette serrée dedans
  Z 0            dessous du fond
Fabrication prévue : JLC3DP, nylon PA12 (MJF), inserts M3 thermo dans les 4 colonnes du couvercle.
"""
import json
import os
import numpy as np
import trimesh
from manifold3d import Manifold, CrossSection, JoinType, FillRule

HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------- PARAMÈTRES
# Carte v1.2 (repère KiCad) : x 0..90, y -7,8..93,0 ; trous M3 ; embase J7 au bord du bas (y = 93)
PCB_X0, PCB_X1, PCB_Y0, PCB_Y1 = 0.0, 90.0, -7.8, 93.0
PCB_HOLES = [(86.0, 71.6), (86.0, -3.9), (44.0, -3.9), (86.0, 89.2)]
PCB_T = 1.6
GAP = 0.75                               # jeu carte / parois (sauf la paroi de l'embase)
# Embase DT13-6P (modèle 3D TE) : axe à 17,86 au-dessus de la carte, face d'appui de la collerette 0,39 au-delà
# du bord de carte. On la place 0,15 mm « dans » la paroi pour comprimer la collerette caoutchouc.
DT_XC = 24.0 - 2.04                      # x carte de l'origine x de l'embase
DT_AXIS = 17.86
DT_FACE = 0.39
GAP_DT = DT_FACE - 0.15                  # bord de carte -> paroi avant
DT_CUT_W, DT_CUT_H, DT_CUT_R = 25.17, 21.84, 6.35   # découpe de paroi recommandée (plan TE, feuille 2)
DT_CUT_X = 0.505                         # centre de la découpe (milieu des trous de vis), repère embase
DT_SCREW_X, DT_SCREW_D = (-15.94, 16.95), 3.94     # 2 vis #6 Plastite par l'extérieur
DT_FLANGE_X, DT_FLANGE_Y = (-20.89, 21.91), 17.63  # collerette : x repère embase, ±y autour de l'axe
DT_WALL = 2.5                            # paroi amincie autour de l'embase (dépassement du nez pour la fiche DT06)

ZC = 14.0                                # zone libre à gauche de la carte (fiche USB-C coudée)
L = ZC + (PCB_X1 - PCB_X0) + 2 * GAP     # 105,5 : longueur intérieure
W = (PCB_Y1 - PCB_Y0) + GAP + GAP_DT     # 101,8 : largeur intérieure
STANDOFF = 4.0                           # dessous de carte à 4 mm du fond intérieur
H = STANDOFF + PCB_T + DT_AXIS + DT_FLANGE_Y + 0.3   # 41,4 : la collerette touche presque le couvercle
WALL, FLOOR, R_IN = 4.4, 2.4, 3.0                 # 4,4 : 1,2 mm de chaque côté de la gorge du joint

BOSS_D, PILOT_D, PILOT_L = 8.0, 2.5, 5.0 # plot Ø8, avant-trou Ø2,5 pour vis plastique 2,9 × 6,5

# Joint : cordon silicone Ø1,5 dans une gorge au milieu de la paroi
GROOVE_W, GROOVE_D = 2.0, 1.1

# Couvercle : 4 vis M3 × 10 dans des inserts thermo M3 (trou Ø4,0 × 7 : inserts courants type Ruthex M3 × 5,7,
# ou insert JLC3DP « TTH-M3*6.25 » qui demande le même trou)
INSERT_D, INSERT_DEPTH = 4.0, 7.0
COL_D = 10.0
SCREW_D = 3.4
COL_R = R_IN + WALL / 2 + GROOVE_W / 2 + 0.8 + COL_D / 2

LID_T = 2.8
LIP_T, LIP_H, LIP_GAP = 1.4, 3.0, 0.35

BUZ_D, BUZ_Y, BUZ_Z, BUZ_MEMBRANE = 12.0, 70.0, FLOOR + 16.0, 1.3

# GPS : patch céramique 25 × 25 collé sous le couvercle, au-dessus du modem (loin de J1)
GPS_PATCH, GPS_CX, GPS_CY = 25.5, 74.0, 30.0

BOTTOM_CHAMFER, LID_EDGE_CHAMFER = 1.6, 1.2
PANEL_INSET, PANEL_H = 6.0, 1.0
BRAND, BRAND_H = "NAUTIX", 12.0
SIGN, SIGN_H = "by WinO", 4.8
ENGRAVE_D = 0.6
SEG = 64
# ---------------------------------------------------------------------------


def pcb_to_box(x, y):
    """Repère KiCad de la carte (Y vers le bas, vue de dessus) -> repère intérieur du boîtier (Y vers le haut)."""
    return ZC + GAP + (x - PCB_X0), GAP_DT + (PCB_Y1 - y)


def dt_to_box(cx):
    """x du repère de l'embase -> x intérieur du boîtier."""
    return pcb_to_box(DT_XC + cx, 0)[0]


DT_Z = FLOOR + STANDOFF + PCB_T + DT_AXIS        # hauteur de l'axe d'accouplement


def text_section(txt, cap_h, font="Poppins-Bold.ttf", fallback_weight="bold", style="normal"):
    from matplotlib.textpath import TextPath
    from matplotlib.font_manager import FontProperties
    path = os.path.join("/usr/share/fonts/truetype/google-fonts", font)
    fp = FontProperties(fname=path) if os.path.exists(path) else \
        FontProperties(family="DejaVu Sans", weight=fallback_weight, style=style)
    cap = TextPath((0, 0), "H", size=100, prop=fp).get_extents().height
    tp = TextPath((0, 0), txt, size=100 * cap_h / cap, prop=fp)
    polys = [p[:-1] for p in tp.to_polygons(closed_only=True) if len(p) > 3]
    cs = CrossSection(polys, fillrule=FillRule.EvenOdd)
    b = cs.bounds()
    return cs.translate((-(b[0] + b[2]) / 2, -(b[1] + b[3]) / 2))


def rrect(lx, ly, r):
    r = max(r, 0.01)
    return CrossSection.square((lx - 2 * r, ly - 2 * r), center=True).offset(r, JoinType.Round, circular_segments=SEG)


def ring(off, z0, h):
    return rrect(L + 2 * off, W + 2 * off, R_IN + off).extrude(h).translate((0, 0, z0))


def at(x, y, z=0.0):
    """Repère intérieur (coin 0,0) -> repère centré utilisé pour la géométrie."""
    return (x - L / 2, y - W / 2, z)


def cyl(h, d, center=False):
    return Manifold.cylinder(h, d / 2, d / 2, SEG, center)


def box(sx, sy, sz):
    return Manifold.cube((sx, sy, sz))


def column_points():
    k = COL_R / np.sqrt(2)
    cx, cy = L / 2 - R_IN, W / 2 - R_IN
    return [(sx * (cx + k), sy * (cy + k)) for sx in (-1, 1) for sy in (-1, 1)]


def outline(z0, h, grow=0.0):
    shell = ring(WALL + grow, z0, h)
    for (x, y) in column_points():
        k = (R_IN + WALL / 2) / np.sqrt(2)
        sx, sy = np.sign(x), np.sign(y)
        shell += Manifold.batch_hull([
            cyl(h, COL_D + 2 * grow).translate((x, y, z0)),
            cyl(h, COL_D + 2 * grow).translate((sx * (L / 2 - R_IN + k), sy * (W / 2 - R_IN + k), z0)),
        ])
    return shell


def make_base():
    zt = FLOOR + H
    c = BOTTOM_CHAMFER
    body = Manifold.batch_hull([outline(0, 0.01, -c), outline(c, 0.01)]) + outline(c, zt - c)
    body -= ring(0, FLOOR, zt)

    # gorge du joint
    groove = ring(WALL / 2 + GROOVE_W / 2, 0, GROOVE_D + 0.01) - ring(WALL / 2 - GROOVE_W / 2, 0, GROOVE_D + 0.01)
    body -= groove.translate((0, 0, zt - GROOVE_D))
    # inserts M3 du couvercle
    for (x, y) in column_points():
        body -= cyl(INSERT_DEPTH + 0.5, INSERT_D).translate((x, y, zt - INSERT_DEPTH))

    # plots de la carte (fondus dans les parois quand ils sont au bord) + avant-trous borgnes
    inner = ring(0, 0, zt)
    for (hx, hy) in PCB_HOLES:
        bx, by = pcb_to_box(hx, hy)
        boss = cyl(STANDOFF + 0.01, BOSS_D).translate(at(bx, by, FLOOR - 0.01))
        if min(by, W - by) < BOSS_D / 2 + 1.5:            # près d'une paroi : on le relie à la paroi
            wy = 0 if by < W / 2 else W
            boss += Manifold.batch_hull([boss, cyl(STANDOFF + 0.01, BOSS_D).translate(at(bx, wy, FLOOR - 0.01))])
        body += boss ^ inner
        body -= cyl(PILOT_L + 0.01, PILOT_D).translate(at(bx, by, FLOOR + STANDOFF - PILOT_L))

    # embase DT13-6P sur la paroi avant (Y=0) : paroi amincie à DT_WALL, découpe, 2 trous de vis
    cx0 = dt_to_box(DT_CUT_X)
    x, _, z = at(cx0, 0, DT_Z)
    yo = -W / 2 - WALL                                   # face extérieure de la paroi
    fx0, fx1 = dt_to_box(DT_FLANGE_X[0]) - 3, dt_to_box(DT_FLANGE_X[1]) + 3
    rec = rrect(fx1 - fx0, 2 * DT_FLANGE_Y + 4, 3).extrude(WALL - DT_WALL + 1).rotate((90, 0, 0))
    body -= rec.translate((at((fx0 + fx1) / 2, 0, 0)[0], yo + (WALL - DT_WALL), z))
    cut = rrect(DT_CUT_W, DT_CUT_H, DT_CUT_R).extrude(WALL + 4).rotate((90, 0, 0))
    body -= cut.translate((x, -W / 2 + 1, z))
    for sx in DT_SCREW_X:
        hx = at(dt_to_box(sx), 0)[0]
        body -= cyl(WALL + 4, DT_SCREW_D).rotate((90, 0, 0)).translate((hx, -W / 2 + 1, z))

    # buzzer : logement sur la paroi X=0 + membrane amincie
    x, y, z = at(0, BUZ_Y, BUZ_Z)
    holder = (cyl(9, BUZ_D + 3.2) - cyl(10, BUZ_D + 0.4).translate((0, 0, -0.5))).rotate((0, 90, 0))
    body += holder.translate((x, y, z))
    body -= cyl(WALL - BUZ_MEMBRANE + 0.01, BUZ_D - 2).rotate((0, 90, 0)).translate((x - WALL - 0.01, y, z))

    # deux lignes décoratives sur les grandes faces
    for zg in (10.0, 15.0):
        band = (ring(WALL + 5, 0, 1.2) - ring(WALL - 0.6, 0, 1.2)).translate((0, 0, zg - 0.6))
        keep = box(L - 60, W + 40, 40).translate((-L / 2 + 40, -(W + 40) / 2, 0))
        body -= band ^ keep
    return body


def make_lid():
    e = LID_EDGE_CHAMFER
    plate = Manifold.batch_hull([outline(0, LID_T - e), outline(LID_T - 0.01, 0.01, -e)])
    for (x, y) in column_points():
        plate -= cyl(LID_T + 2, SCREW_D).translate((x, y, -1))
        plate -= cyl(2, 6.4).translate((x, y, LID_T - 1.2))
    px, py = L - 2 * PANEL_INSET, W - 2 * PANEL_INSET
    panel = Manifold.batch_hull([
        rrect(px, py, 3).extrude(0.01).translate((0, 0, LID_T - 0.01)),
        rrect(px - 2 * PANEL_H, py - 2 * PANEL_H, 2).extrude(0.01).translate((0, 0, LID_T + PANEL_H - 0.01)),
    ])
    lid = plate + panel
    lip = ring(-LIP_GAP, -LIP_H, LIP_H) - ring(-LIP_GAP - LIP_T, -LIP_H - 0.1, LIP_H + 0.2)
    fx0, fx1 = dt_to_box(DT_FLANGE_X[0]) - 1.5, dt_to_box(DT_FLANGE_X[1]) + 1.5
    notch = box(fx1 - fx0, 8, LIP_H + 1).translate((at(fx0, 0)[0], -W / 2 - 1, -LIP_H - 0.5))
    lid += lip - notch

    # cadre de calage du patch GPS sous le couvercle
    gx, gy, _ = at(*pcb_to_box(GPS_CX, GPS_CY))
    frame = rrect(GPS_PATCH + 2.4, GPS_PATCH + 2.4, 1.5).extrude(1.5) - rrect(GPS_PATCH, GPS_PATCH, 0.8).extrude(2).translate((0, 0, -0.2))
    lid += frame.translate((gx, gy, -1.5))

    top = LID_T + PANEL_H
    # flèche « ciel » au-dessus du GPS
    arrow = CrossSection.hull_points([(0, 8), (-6, 0), (6, 0)]) + CrossSection.square((4, 8)).translate((-2, -8))
    lid -= arrow.extrude(1.0).translate((gx, gy - 2, top - 0.6))
    # marquage
    brand = text_section(BRAND, BRAND_H)
    sign = text_section(SIGN, SIGN_H, font="Poppins-BoldItalic.ttf", style="italic")
    bb, sb = brand.bounds(), sign.bounds()
    bh, sh, bw, sw = bb[3] - bb[1], sb[3] - sb[1], bb[2] - bb[0], sb[2] - sb[0]
    cx, cy = -10.0, -4.0
    y0 = (bh + 2.4 + sh) / 2
    marks = brand.translate((cx, cy + y0 - bh / 2)) + sign.translate((cx + bw / 2 - sw / 2, cy + y0 - bh - 2.4 - sh / 2))
    lid -= marks.extrude(ENGRAVE_D + 0.4).translate((0, 0, top - ENGRAVE_D))
    return lid.rotate((180, 0, 0)).translate((0, 0, top))


def board_solids():
    """Carte + composants (boîtes englobantes) dans le repère centré, pour les contrôles."""
    zb = FLOOR + STANDOFF
    x0, y0 = pcb_to_box(PCB_X0, PCB_Y1)
    lx, ly = PCB_X1 - PCB_X0, PCB_Y1 - PCB_Y0
    pcb = rrect(lx, ly, 2.0).extrude(PCB_T).translate(at(x0 + lx / 2, y0 + ly / 2, zb))
    for (hx, hy) in PCB_HOLES:
        bx, by = pcb_to_box(hx, hy)
        pcb -= cyl(5, 3.2).translate(at(bx, by, zb - 1))
    parts = []
    for ref, a, b, c, d, h in json.load(open(os.path.join(HERE, "composants.json"))):
        ax, by = pcb_to_box(a, b)
        bx, ay = pcb_to_box(c, d)
        hh = h + (9.0 if ref == "J1" else 0.0)            # fiche JST-XH + départ des fils
        parts.append((ref, box(bx - ax, by - ay, hh).translate(at(ax, ay, zb + PCB_T))))
    return pcb, parts


def check(base, lid_in_place):
    zt = FLOOR + H
    assert DT_Z + DT_FLANGE_Y <= zt - 0.1, "collerette DT13 plus haute que la paroi"
    assert DT_Z - DT_CUT_H / 2 > FLOOR + 1, "découpe DT13 dans le fond"
    pcb, parts = board_solids()
    inter = (pcb ^ base).volume()
    # la carte ne doit toucher le fond que sur les plots
    assert inter < 0.5, f"carte dans le fond ({inter:.2f} mm3)"
    for ref, p in parts:
        assert (p ^ base).volume() < 0.01, f"{ref} touche le fond"
        assert (p ^ lid_in_place).volume() < 0.01, f"{ref} touche le couvercle"
    # collerette de l'embase (plaque 42,8 × 35,3 × 5 contre la paroi) libre, sauf la compression voulue
    fl = box(dt_to_box(DT_FLANGE_X[1]) - dt_to_box(DT_FLANGE_X[0]), 4.6, 2 * DT_FLANGE_Y).translate(
        at(dt_to_box(DT_FLANGE_X[0]), 0.2, DT_Z - DT_FLANGE_Y))
    assert (fl ^ base).volume() < 0.5, f"collerette DT13 dans le fond ou les parois ({(fl ^ base).volume():.2f})"
    assert (fl ^ lid_in_place).volume() < 0.01, "collerette DT13 contre le couvercle"
    nut = fl
    # fiche USB-C coudée devant J4 : 12 mm de long, 9 × 7 de section
    j4 = [r for r in json.load(open(os.path.join(HERE, "composants.json"))) if r[0] == "J4"][0]
    ux, uy = pcb_to_box(j4[1], (j4[2] + j4[4]) / 2)
    plug = box(12, 9, 7).translate(at(ux - 12.5, uy - 4.5, FLOOR + STANDOFF + PCB_T - 2))
    assert (plug ^ base).volume() < 0.01 and (plug ^ nut).volume() < 0.01, "pas la place pour la fiche USB-C"
    print("contrôles OK : carte, composants, embase DT13-6P, fiche USB-C")


def export(man, path):
    mesh = man.to_mesh()
    tm = trimesh.Trimesh(vertices=np.asarray(mesh.vert_properties)[:, :3], faces=np.asarray(mesh.tri_verts), process=False)
    tm.export(path)
    ext = tm.bounds[1] - tm.bounds[0]
    print(f"{os.path.basename(path)}: {ext[0]:.1f} x {ext[1]:.1f} x {ext[2]:.1f} mm, étanche={tm.is_watertight}, "
          f"volume={tm.volume / 1000:.1f} cm3")
    return tm


if __name__ == "__main__":
    base, lid = make_base(), make_lid()
    top = LID_T + PANEL_H
    lid_in_place = lid.rotate((180, 0, 0)).translate((0, 0, FLOOR + H + top))   # couvercle fermé
    check(base, lid_in_place)
    export(base, os.path.join(HERE, "boitier_v3_fond.stl"))
    export(lid, os.path.join(HERE, "boitier_v3_couvercle.stl"))
