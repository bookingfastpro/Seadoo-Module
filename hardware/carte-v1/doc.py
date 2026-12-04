#!/usr/bin/python3
# Dossier PDF : synoptique + tableau des connexions par bloc + vues de la carte.
import sys
sys.path.insert(0, "/home/claude/pcb/nautix")
import parts
from reportlab.lib.pagesizes import A4, landscape
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, PageBreak
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.units import mm

out = sys.argv[1]; imgs = sys.argv[2:]
ss = getSampleStyleSheet()
T = ParagraphStyle("t", parent=ss["Title"], fontSize=18, textColor=colors.HexColor("#0B3C5D"))
H = ParagraphStyle("h", parent=ss["Heading2"], fontSize=12, textColor=colors.HexColor("#0B3C5D"), keepWithNext=1)
P = ParagraphStyle("p", parent=ss["Normal"], fontSize=8.5, leading=10.5)
S = ParagraphStyle("s", parent=P, fontSize=7.5, leading=9)
doc = SimpleDocTemplate(out, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm, topMargin=10 * mm, bottomMargin=10 * mm,
                        title="NAUTIX by WinO - carte v1", author="NAUTIX by WinO")
st = []
st.append(Paragraph("NAUTIX <font size=11>by WinO</font> — carte sur mesure v1 (ESP32 + SIM7600E-H + CAN)", T))
st.append(Paragraph("Carte 90 × 68 mm, 4 couches (JLC04161H-7628), 1,6 mm. Couche 1 : signaux + masse ; couche 2 : plan de masse plein ; "
                    "couche 3 : plan 4,0 V (modem) et 3,3 V ; couche 4 : signaux + masse. Brochage ESP32 identique à la LilyGO T-SIM7600 "
                    "(firmware NAUTIX inchangé), sauf réveil CAN sur GPIO39.", P))
st.append(Spacer(1, 4))

blocks = [
    ("Alimentation", "J1 (12 V) → F1 polyfuse 1,5 A → D1 SS54 anti-inversion → D2 TVS SMBJ18A → U3 TPS5430 (buck 3 A) → 4,06 V « V3V8 » "
     "pour le modem. U4 AP2112K → 3,3 V pour l'ESP32, la carte SD, le CAN et le CH340, alimenté par OU de diodes (V3V8 ou USB) : "
     "en USB seul, tout marche sauf le modem (pratique pour flasher).", ["J1", "F1", "D1", "D2", "C19", "C20", "C21", "U3", "C22", "D3", "L1", "C23", "C24", "R15", "R16", "U4", "C16", "C17", "D4", "D5", "R17", "R18", "C25"]),
    ("Modem 4G + GPS", "U1 SIM7600E-H, découplage VBAT haut/bas (C1-C6), antenne 4G sur J2 via réseau en pi (R1 0R, C8/C9 non montés), "
     "GPS sur J3 (antenne passive). SIM nano J6. PWRKEY par transistor Q3 (GPIO4). Points de test USB du modem pour sa mise à jour.",
     ["U1", "C1", "C2", "C3", "C4", "C5", "C6", "C7", "R1", "C8", "C9", "J2", "R2", "J3", "J6", "C10", "Q3", "R6", "R7", "TP1", "TP2", "TP3", "TP4"]),
    ("Adaptation 1,8 V ↔ 3,3 V", "U5 TXS0108E, même câblage que la LilyGO : TXD→GPIO26, RXD←GPIO27, FLIGHT GPIO25, DTR GPIO32, STATUS GPIO34, RI GPIO33.",
     ["U5", "R8", "C11", "C12"]),
    ("ESP32 + USB", "U2 ESP32-WROOM-32E-N4 (antenne en débord de carte). U7 CH340C + Q1/Q2 : téléversement automatique par l'USB-C J4.",
     ["U2", "C13", "C14", "R9", "C15", "R10", "J4", "R11", "R12", "U7", "C18", "Q1", "Q2", "R13", "R14", "D6", "R25", "D7", "R27"]),
    ("Bus CAN", "U6 SN65HVD230. JP1 OUVERT = émission coupée physiquement (écoute seule) ; à fermer seulement pour le limiteur. "
     "JP2 = résistance de fin de bus 120 Ω, laisser OUVERT sur le jet. RX vers GPIO21 et GPIO39 (réveil).",
     ["U6", "C26", "JP1", "R19", "R20", "JP2", "R21"]),
    ("Carte microSD + buzzer", "J5 microSD en SPI (GPIO2/15/14/13, comme la LilyGO). Buzzer externe sur TP5/TP6 piloté par Q4 (GPIO19).",
     ["J5", "R22", "R23", "R24", "R29", "C27", "Q4", "R28", "TP5", "TP6"]),
]
info = {p[0]: p for p in parts.P}
for title, txt, refs in blocks:
    st.append(Paragraph(title, H))
    st.append(Paragraph(txt, P))
    rows = [["Repère", "Valeur", "LCSC", "Connexions (broche → signal)"]]
    for r in refs:
        if r not in info:
            continue
        _, lib, fp, val, lcsc, x, y, rot, pads = info[r]
        con = ", ".join("%s→%s" % (k, v) for k, v in pads.items() if v and v != "GND")
        gnd = [k for k, v in pads.items() if v == "GND"]
        if gnd:
            con += (", " if con else "") + "masse : " + " ".join(gnd[:12]) + (" …" if len(gnd) > 12 else "")
        rows.append([r, Paragraph(val, S), lcsc or "à choisir", Paragraph(con, S)])
    t = Table(rows, colWidths=[16 * mm, 45 * mm, 22 * mm, 190 * mm], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0B3C5D")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                           ("FONTSIZE", (0, 0), (-1, -1), 7.5), ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#B8C4CE")),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#EEF3F7")])]))
    st.append(t)
for im in imgs:
    st.append(PageBreak())
    cap, path = im.split("=", 1)
    st.append(Paragraph(cap, H))
    st.append(Image(path, width=250 * mm, height=250 * mm * 68 / 90 * 0.98, kind="proportional"))
doc.build(st)
print("ok", out)
