# NAUTIX by WinO - carte sur mesure v1
# Liste des composants : ref, bibliotheque, empreinte, valeur, LCSC, (x, y) mm, rotation, {pad: net}
# Repere carte : origine en haut a gauche, x vers la droite, y vers le bas. Carte 88 x 64 mm.

KL = "/usr/share/kicad/footprints/"
LOC = "/home/claude/pcb/nautix/lib.pretty"

R0603 = (KL + "Resistor_SMD.pretty", "R_0603_1608Metric")
C0603 = (KL + "Capacitor_SMD.pretty", "C_0603_1608Metric")
C1206 = (KL + "Capacitor_SMD.pretty", "C_1206_3216Metric")
C1210 = (KL + "Capacitor_SMD.pretty", "C_1210_3225Metric")
LED0603 = (KL + "LED_SMD.pretty", "LED_0603_1608Metric")
SOT23 = (KL + "Package_TO_SOT_SMD.pretty", "SOT-23")
TP = (KL + "TestPoint.pretty", "TestPoint_Pad_D1.0mm")
SJ = (KL + "Jumper.pretty", "SolderJumper-2_P1.3mm_Open_RoundedPad1.0x1.5mm")

P = []  # (ref, lib, fp, value, lcsc, x, y, rot, pads)


def add(ref, fp, value, lcsc, x, y, rot, pads):
    P.append((ref, fp[0], fp[1], value, lcsc, x, y, rot, pads))


# ---------------------------------------------------------------- Modem SIM7600E-H
sim_gnd = [1, 2, 5, 10, 14, 37, 40, 41, 43, 57, 58, 60, 61, 64, 65, 77, 78, 80, 81]
u1 = {str(n): "GND" for n in sim_gnd}
u1.update({"38": "V3V8", "39": "V3V8", "62": "V3V8", "63": "V3V8",
           "3": "MDM_PWRKEY", "4": "MDM_RESET", "15": "V1V8",
           "17": "SIM_DATA_C", "18": "SIM_RST_C", "19": "SIM_CLK_C", "20": "SIM_VDD",
           "68": "MDM_RXD", "71": "MDM_TXD", "72": "MDM_DTR", "69": "MDM_RI",
           "54": "MDM_FLIGHT", "49": "MDM_STATUS",
           "82": "ANT_MAIN_M", "79": "ANT_GNSS_M",
           "11": "MDM_USB_VBUS", "12": "MDM_USB_DN", "13": "MDM_USB_DP"})
add("U1", (LOC, "IC_SIM7600E-H"), "SIM7600E-H", "C5338795", 62, 30, 0, u1)

# Decouplage VBAT (pres des broches 62/63 en haut et 38/39 en bas)
add("C1", C1210, "100uF 6.3V", "C49066", 71.5, 10.5, 0, {"1": "V3V8", "2": "GND"})
add("C2", C0603, "100nF", "C14663", 68.0, 11.0, 90, {"1": "V3V8", "2": "GND"})
add("C3", C0603, "33pF", "C1663", 66.0, 11.0, 90, {"1": "V3V8", "2": "GND"})
add("C4", C1210, "100uF 6.3V", "C49066", 69.0, 48.5, 0, {"1": "V3V8", "2": "GND"})
add("C5", C0603, "100nF", "C14663", 65.0, 48.5, 90, {"1": "V3V8", "2": "GND"})
add("C6", C0603, "33pF", "C1663", 63.0, 48.5, 90, {"1": "V3V8", "2": "GND"})
add("C7", C0603, "1uF", "C15849", 43.0, 25.5, 90, {"1": "V1V8", "2": "GND"})

# Antenne 4G : reseau en pi (0R + 2 emplacements NC) puis U.FL
# Antenne GPS

# Carte SIM (nano, GCT SIM8060) + resistances serie 22R + condo
add("J6", (LOC, "GCT_SIM8060-6-0-14-00-A"), "Nano-SIM", "C2943124", 36.0, 40.5, 270,
    {"C1": "SIM_VDD", "C2": "SIM_RST_C", "C3": "SIM_CLK_C", "C5": "GND", "C6": "", "C7": "SIM_DATA_C",
     "S1": "GND", "S2": "GND", "S3": "GND", "S4": "GND"})
add("C10", C0603, "100nF", "C14663", 44.0, 45.5, 0, {"1": "SIM_VDD", "2": "GND"})

# PWRKEY : NPN pilote par GPIO4 (meme logique que la LilyGO)
add("Q3", SOT23, "MMBT3904", "C20526", 40.0, 21.0, 0, {"1": "PWRKEY_B", "2": "GND", "3": "MDM_PWRKEY"})
add("R6", R0603, "4.7k", "C23162", 36.5, 21.0, 0, {"1": "IO4", "2": "PWRKEY_B"})
add("R7", R0603, "10k", "C25804", 40.0, 24.0, 0, {"1": "PWRKEY_B", "2": "GND"})

# Points de test : USB du modem (mises a jour firmware modem) + reset
add("TP1", TP, "MDM_VBUS", "", 38.5, 12.5, 0, {"1": "MDM_USB_VBUS"})
add("TP2", TP, "MDM_D+", "", 40.5, 12.5, 0, {"1": "MDM_USB_DP"})
add("TP3", TP, "MDM_D-", "", 42.5, 12.5, 0, {"1": "MDM_USB_DN"})
add("TP4", TP, "MDM_RST", "", 44.5, 12.5, 0, {"1": "MDM_RESET"})

# ---------------------------------------------------------------- Adaptation 1,8 V <-> 3,3 V (TXS0108E)
# A = cote modem (1,8 V), B = cote ESP32 (3,3 V). Meme cablage que la LilyGO.
add("U5", (KL + "Package_SO.pretty", "TSSOP-20_4.4x6.5mm_P0.65mm"), "TXS0108EPWR", "C17206", 32.5, 11.0, 0,
    {"1": "", "2": "V1V8", "3": "MDM_TXD", "4": "MDM_RXD", "5": "MDM_FLIGHT", "6": "MDM_DTR", "7": "MDM_STATUS",
     "8": "MDM_RI", "9": "", "10": "LS_OE", "11": "GND", "12": "", "13": "IO33", "14": "IO34", "15": "IO32",
     "16": "IO25", "17": "IO27", "18": "IO26", "19": "V3V3", "20": ""})
add("R8", R0603, "10k", "C25804", 28.5, 16.0, 90, {"1": "V1V8", "2": "LS_OE"})
add("C11", C0603, "100nF", "C14663", 29.0, 5.6, 0, {"1": "V1V8", "2": "GND"})
add("C12", C0603, "100nF", "C14663", 36.0, 5.6, 0, {"1": "V3V3", "2": "GND"})

# ---------------------------------------------------------------- ESP32-WROOM-32E-N4
u2 = {"1": "GND", "2": "V3V3", "3": "EN", "4": "", "5": "IO39", "6": "IO34", "7": "IO35", "8": "IO32",
      "9": "IO33", "10": "IO25", "11": "IO26", "12": "IO27", "13": "IO14", "14": "IO12", "15": "GND",
      "16": "IO13", "17": "", "18": "", "19": "", "20": "", "21": "", "22": "", "23": "IO15", "24": "IO2",
      "25": "IO0", "26": "IO4", "27": "", "28": "", "29": "", "30": "", "31": "IO19", "32": "", "33": "IO21",
      "34": "RXD0", "35": "TXD0", "36": "IO22", "37": "", "38": "GND", "39": "GND"}
add("U2", (KL + "RF_Module.pretty", "ESP32-WROOM-32D"), "ESP32-WROOM-32E-N4", "C701341", 14, 9, 0, u2)
add("C13", C0603, "10uF", "C19702", 3.0, 23.0, 90, {"1": "V3V3", "2": "GND"})
add("C14", C0603, "100nF", "C14663", 5.0, 23.0, 90, {"1": "V3V3", "2": "GND"})
add("R9", R0603, "10k", "C25804", 7.5, 23.0, 90, {"1": "V3V3", "2": "EN"})
add("C15", C0603, "1uF", "C15849", 9.5, 23.0, 90, {"1": "EN", "2": "GND"})
add("R10", R0603, "10k", "C25804", 25.5, 18.5, 90, {"1": "V3V3", "2": "IO0"})

# ---------------------------------------------------------------- Alimentation 3,3 V (AP2112K) avec OU a diodes 4 V / USB
add("U4", (KL + "Package_TO_SOT_SMD.pretty", "SOT-23-5"), "AP2112K-3.3TRG1", "C51118", 8.0, 28.0, 0,
    {"1": "VLDO_IN", "2": "GND", "3": "VLDO_IN", "4": "", "5": "V3V3"})
add("C16", C0603, "1uF", "C15849", 4.0, 28.0, 90, {"1": "VLDO_IN", "2": "GND"})
add("C17", C0603, "10uF", "C19702", 12.0, 28.0, 90, {"1": "V3V3", "2": "GND"})
add("D4", (KL + "Diode_SMD.pretty", "D_SOD-123"), "B5819W", "C8598", 8.0, 31.5, 180, {"1": "VLDO_IN", "2": "V3V8"})
add("D5", (KL + "Diode_SMD.pretty", "D_SOD-123"), "B5819W", "C8598", 8.0, 34.5, 180, {"1": "VLDO_IN", "2": "VBUS"})

# ---------------------------------------------------------------- USB-C + CH340C + reset auto
add("J4", ("NAUTIX", "USB-C-SMD_SOUHAN_TYPE-C-16PLT-H6.5"), "USB-C vertical", "C3151748", 5.0, 43.0, 90,
    {"A1": "GND", "A12": "GND", "B1": "GND", "B12": "GND", "A4": "VBUS", "A9": "VBUS", "B4": "VBUS", "B9": "VBUS",
     "A5": "CC1", "B5": "CC2", "A6": "USB_DP", "B6": "USB_DP", "A7": "USB_DN", "B7": "USB_DN", "A8": "", "B8": "",
     "S1": "GND"})
add("R11", R0603, "5.1k", "C23186", 10.0, 39.5, 90, {"1": "CC1", "2": "GND"})
add("R12", R0603, "5.1k", "C23186", 10.0, 46.5, 90, {"1": "CC2", "2": "GND"})
add("U7", (KL + "Package_SO.pretty", "SOIC-16_3.9x9.9mm_P1.27mm"), "CH340C", "C84681", 18.5, 34.0, 0,
    {"1": "GND", "2": "RXD0", "3": "TXD0", "4": "V3V3", "5": "USB_DP", "6": "USB_DN", "7": "", "8": "",
     "9": "", "10": "", "11": "", "12": "", "13": "DTR_N", "14": "RTS_N", "15": "", "16": "V3V3"})
add("C18", C0603, "100nF", "C14663", 14.0, 31.0, 90, {"1": "V3V3", "2": "GND"})
add("Q1", SOT23, "MMBT3904", "C20526", 25.5, 25.5, 0, {"1": "Q1_B", "2": "RTS_N", "3": "EN"})
add("Q2", SOT23, "MMBT3904", "C20526", 25.5, 30.5, 0, {"1": "Q2_B", "2": "DTR_N", "3": "IO0"})
add("R13", R0603, "10k", "C25804", 22.5, 25.5, 90, {"1": "DTR_N", "2": "Q1_B"})
add("R14", R0603, "10k", "C25804", 22.5, 41.0, 90, {"1": "RTS_N", "2": "Q2_B"})

# ---------------------------------------------------------------- Entree 12 V : fusible, anti-inversion, TVS, buck 4 V (TPS5430)
add("J1", (KL + "Connector_JST.pretty", "JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical"), "12V GND CANH CANL", "C144395", 3.5, 57.5, 270,
    {"1": "VIN_12V", "2": "GND", "3": "CANH", "4": "CANL"})
add("F1", (KL + "Fuse.pretty", "Fuse_1812_4532Metric"), "PTC 1.5A", "C70105", 12.0, 54.5, 90, {"1": "VIN_12V", "2": "VIN_F"})
add("D1", (KL + "Diode_SMD.pretty", "D_SMC"), "SS54C", "C16103", 18.5, 61.5, 0, {"1": "VIN_P", "2": "VIN_F"})
add("D2", (KL + "Diode_SMD.pretty", "D_SMB"), "SMBJ18A", "C168805", 10.0, 62.5, 90, {"1": "VIN_P", "2": "GND"})
add("C19", C1206, "10uF 50V", "C13585", 23.3, 66.3, 0, {"1": "VIN_P", "2": "GND"})
add("C20", C1206, "10uF 50V", "C13585", 27.8, 66.3, 0, {"1": "VIN_P", "2": "GND"})
add("C21", C0603, "100nF", "C14663", 22.0, 55.5, 90, {"1": "VIN_P", "2": "GND"})
add("U3", (KL + "Package_SO.pretty", "HSOP-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.1mm_ThermalVias"), "TPS5430DDAR", "C9864", 27.5, 60.0, 0,
    {"1": "BOOT", "2": "", "3": "", "4": "VSENSE", "5": "", "6": "GND", "7": "VIN_P", "8": "SW", "9": "GND"})
add("C22", C0603, "10nF", "C57112", 31.5, 56.0, 0, {"1": "BOOT", "2": "SW"})
add("D3", (KL + "Diode_SMD.pretty", "D_SMA"), "SS34", "C8678", 34.8, 66.0, 0, {"1": "SW", "2": "GND"})
add("L1", (KL + "Inductor_SMD.pretty", "L_Bourns_SRN6045TA"), "15uH (SMNR6045-150MT)", "C467142", 38.5, 59.0, 90, {"1": "SW", "2": "V3V8"})
add("C23", C1210, "47uF 10V", "", 44.0, 64.5, 0, {"1": "V3V8", "2": "GND"})
add("C24", C1210, "47uF 10V", "", 49.0, 64.5, 0, {"1": "V3V8", "2": "GND"})
add("R15", R0603, "10k", "C25804", 33.0, 53.0, 0, {"1": "V3V8", "2": "VSENSE"})
add("R16", R0603, "4.3k", "C23159", 29.0, 53.0, 0, {"1": "VSENSE", "2": "GND"})
# Mesure de la tension batterie du jet (12 V -> 1,1 V sur GPIO35)
add("R17", R0603, "100k", "C25803", 16.0, 50.5, 0, {"1": "VIN_P", "2": "IO35"})
add("R18", R0603, "10k", "C25804", 19.5, 50.5, 0, {"1": "IO35", "2": "GND"})
add("C25", C0603, "100nF", "C14663", 23.0, 50.5, 0, {"1": "IO35", "2": "GND"})

# ---------------------------------------------------------------- CAN (SN65HVD230), ecoute seule par defaut
add("U6", (KL + "Package_SO.pretty", "SOIC-8_3.9x4.9mm_P1.27mm"), "SN65HVD230DR", "C12084", 15.0, 45.0, 0,
    {"1": "CAN_TXD", "2": "GND", "3": "V3V3", "4": "IO21", "5": "", "6": "CANL", "7": "CANH", "8": "GND"})
add("C26", C0603, "100nF", "C14663", 19.5, 44.0, 90, {"1": "V3V3", "2": "GND"})
add("JP1", SJ, "CAN TX (ouvert = ecoute seule)", "", 22.0, 47.0, 0, {"1": "IO22", "2": "CAN_TXD"})
add("R19", R0603, "10k", "C25804", 22.0, 45.0, 0, {"1": "V3V3", "2": "CAN_TXD"})
add("R20", R0603, "0R", "C21189", 25.5, 47.0, 90, {"1": "IO21", "2": "IO39"})
add("JP2", SJ, "120R fin de bus (ouvert)", "", 16.0, 53.0, 0, {"1": "CANH", "2": "CAN_TERM"})
add("R21", R0603, "120R", "C22787", 19.5, 53.0, 0, {"1": "CAN_TERM", "2": "CANL"})

# ---------------------------------------------------------------- Carte microSD (SPI)
add("J5", (KL + "Connector_Card.pretty", "microSD_HC_Hirose_DM3AT-SF-PEJM5"), "microSD", "C114218", 75.2, 59.6, 90,
    {"1": "SD_DAT2", "2": "IO13", "3": "IO15", "4": "V3V3", "5": "IO14", "6": "GND", "7": "IO2", "8": "SD_DAT1",
     "9": "", "10": "", "11": "GND"})
add("R22", R0603, "10k", "C25804", 56.0, 52.5, 90, {"1": "V3V3", "2": "IO15"})
add("R23", R0603, "10k", "C25804", 58.0, 52.5, 90, {"1": "V3V3", "2": "IO13"})
add("R24", R0603, "10k", "C25804", 60.0, 52.5, 90, {"1": "V3V3", "2": "SD_DAT1"})
add("R29", R0603, "10k", "C25804", 54.0, 52.5, 90, {"1": "V3V3", "2": "SD_DAT2"})
add("C27", C0603, "10uF", "C19702", 62.0, 52.5, 90, {"1": "V3V3", "2": "GND"})

# ---------------------------------------------------------------- LED et buzzer
add("D6", LED0603, "LED verte (GPIO12)", "C12624", 28.5, 21.5, 90, {"1": "GND", "2": "LED_A"})
add("R25", R0603, "1k", "C21190", 28.5, 25.0, 90, {"1": "IO12", "2": "LED_A"})
add("D7", LED0603, "LED rouge (3V3)", "C2286", 3.0, 31.5, 90, {"1": "GND", "2": "PWR_A"})
add("R27", R0603, "2.2k", "C4190", 3.0, 35.0, 90, {"1": "V3V3", "2": "PWR_A"})
add("Q4", SOT23, "MMBT3904", "C20526", 32.5, 26.5, 0, {"1": "BUZ_B", "2": "GND", "3": "BUZ_N"})
add("R28", R0603, "1k", "C21190", 32.5, 23.0, 90, {"1": "IO19", "2": "BUZ_B"})
add("TP5", TP, "BUZ+ (3V3)", "", 31.5, 30.5, 0, {"1": "V3V3"})
add("TP6", TP, "BUZ-", "", 33.5, 30.5, 0, {"1": "BUZ_N"})


# ---------------------------------------------------------------- v1.4 : antennes intégrées
L0402 = (KL + "Inductor_SMD.pretty", "L_0402_1005Metric")
add("AE1", (LOC, "ANT-SMD_L23.0-W3.5_ADCH002"), "ADCH002 4G", "C22467621", 87.85, 32.0, 270, {"1": "ANT_P1", "2": "ANT_P2", "3": "ANT_P3"})
add("L2", L0402, "22nH", "C12670", 84.0, 31.9, 0, {"1": "ANT_NODE", "2": "ANT_P1"})
add("L3", L0402, "2.2nH", "C86061", 84.0, 34.6, 0, {"1": "ANT_NODE", "2": "ANT_P2"})
add("L4", L0402, "4.3nH", "C97999", 84.0, 37.3, 0, {"1": "ANT_NODE", "2": "ANT_P3"})
add("L5", L0402, "18nH", "C86060", 81.4, 33.25, 0, {"1": "GND", "2": "ANT_NODE"})
add("R30", (KL + "Resistor_SMD.pretty", "R_0402_1005Metric"), "0R", "C17168", 81.4, 36.0, 0, {"1": "ANT_MAIN_M", "2": "ANT_NODE"})
add("C28", (KL + "Capacitor_SMD.pretty", "C_0402_1005Metric"), "NC", "", 79.52, 37.8, 0, {"1": "GND", "2": "ANT_MAIN_M"})
add("AE2", (LOC, "GPS-ANT-TH_L18.0-W18.0"), "Patch GPS 18x18x4", "C962215", 54.8, 4.3, 180, {"1": "ANT_GNSS_M"})
