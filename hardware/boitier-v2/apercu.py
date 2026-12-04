#!/usr/bin/env python3
"""Aperçus : boîtier ouvert avec la carte, et boîtier fermé.  xvfb-run -a python3 apercu.py"""
import numpy as np
import pyvista as pv
import boitier_v2 as B

pv.OFF_SCREEN = True


def pvmesh(man):
    m = man.to_mesh()
    v = np.asarray(m.vert_properties)[:, :3]
    f = np.asarray(m.tri_verts)
    return pv.PolyData(v, np.hstack([np.full((len(f), 1), 3), f]).ravel())


base, lid = B.make_base(), B.make_lid()
top = B.LID_T + B.PANEL_H
pcb, parts = B.board_solids()

# vue 1 : ouvert, couvercle soulevé et retourné à côté
p = pv.Plotter(window_size=(1600, 1000))
p.set_background("white")
p.add_mesh(pvmesh(base), color="#5a6270", smooth_shading=False, specular=0.2)
p.add_mesh(pvmesh(pcb), color="#1f7a3a")
col = {"U1": "#d8d8d8", "U2": "#c9c9c9", "J5": "#b0b0b0", "J6": "#b0b0b0", "J4": "#c0c0c0", "J1": "#f2f2f2", "L1": "#555555"}
for ref, s in parts:
    if ref == "J1":   # header seul pour l'image
        s = s ^ B.box(500, 500, B.FLOOR + B.STANDOFF + B.PCB_T + 7).translate((-250, -250, 0))
    p.add_mesh(pvmesh(s), color=col.get(ref, "#3a3a3a"))
_, y, z = B.at(0, B.DT_Y, B.DT_Z)
xo = -B.L / 2 - B.WALL - B.PAD_T
m12 = B.box(3.7, B.DT_FLANGE_W, B.DT_FLANGE_H).translate((xo - 3.7, y - B.DT_FLANGE_W / 2, z - B.DT_FLANGE_H / 2)) + \
    B.rrect(22, 22, 5).extrude(24).rotate((0, 90, 0)).translate((xo - 3.7 - 24, y, z))
p.add_mesh(pvmesh(m12), color="#8e9196", smooth_shading=False)
lid_side = lid.translate((0, B.W + 2 * B.WALL + 30, 0))
p.add_mesh(pvmesh(lid_side), color="#5a6270", smooth_shading=False)
p.camera_position = [(-150, -230, 210), (0, 40, 5), (0, 0, 1)]
p.screenshot("apercu_v2_ouvert.png")

# vue 2 : fermé
p = pv.Plotter(window_size=(1600, 1000))
p.set_background("white")
p.add_mesh(pvmesh(base), color="#5a6270", smooth_shading=False, specular=0.2)
p.add_mesh(pvmesh(lid.rotate((180, 0, 0)).translate((0, 0, B.FLOOR + B.H + top))), color="#646c7a", smooth_shading=False)
p.add_mesh(pvmesh(m12), color="#8e9196", smooth_shading=False)
p.camera_position = [(-210, -190, 170), (0, 0, 10), (0, 0, 1)]
p.screenshot("apercu_v2_ferme.png")
print("ok")
