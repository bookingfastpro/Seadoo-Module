# Carte mère NautiX (v1)

Une seule carte qui remplace la LilyGO T-SIM7600 + le module CAN + le convertisseur
12 V. Composants choisis **en stock chez JLCPCB** pour l'assemblage (PCBA).
Symboles et empreintes : `lib/` (tirés du catalogue JLCPCB/EasyEDA avec easyeda2kicad).

> Statut : **spécification + bibliothèques**. Schéma, routage et fichiers de fabrication
> à suivre. Première série = prototype à tester avant toute production.

## Architecture

```
Prise diag 12 V ─ PPTC 0,5 A ─ diode anti-inversion ─ TVS 24 V ─┐
                                                                TPS54202 (buck) → 5 V ─┐
USB-C 5 V (flash + charge) ──────────────── diode ─────────────────────────────────────┤
                                                                                       TP4056 (charge 500 mA)
                                                                                       │
                                     Accu 18650 ─ DW01A + FS8205A (protection) ─ VBAT ─┤
                                                                                       ├─ SIM7600G-H (VBAT, pics 2 A)
                                                                                       └─ ME6211 3,3 V → ESP32, CAN, décaleurs
USB-C 5 V ─ ME6211 3,3 V (USB seulement) ─ CH340C (pas de consommation sur l'accu)
```

- **4G + GPS** : SIM7600G-H (bandes mondiales, GNSS intégré) — même modem que la
  LilyGO, le firmware (TinyGSM SIM7600, pile HTTP interne) ne change pas.
- **Niveaux logiques** : le SIM7600 travaille en **1,8 V** (VDD_1V8, broche 15) ;
  l'ESP32 en 3,3 V → 2 × TXS0104E. PWRKEY, RESET et FLIGHTMODE par transistors NPN
  (collecteur ouvert), comme recommandé par SIMCom.
- **Antennes** : u.FL principale (MAIN_ANT, 82) avec réseau en π (0 Ω + 2 non montés
  pour l'accord), u.FL GNSS (GNSS_ANT, 79), u.FL diversité (AUX_ANT, 59) en option.
  Pistes 50 Ω courtes, plan de masse plein sous les pistes RF.
- **Découplage VBAT du SIM7600** : 100 µF + 10 µF + 100 nF + 33 pF au plus près des
  broches 38/39/62/63, piste large (≥ 2 mm), TVS 5 V.
- **Veille** : ESP32 en veille légère + SIM7600 en veille connectée (DTR), CH340C
  alimenté seulement par l'USB, LDO 3,3 V à faible consommation (ME6211, 40 µA).
- **Présence 12 V** (jet-ski réveillé) : pont diviseur vers GPIO 36, pour savoir
  si le boîtier est alimenté par le jet-ski ou par son accu.

## Affectation des broches ESP32 (compatible avec le firmware actuel)

| ESP32 | Fonction | Vers |
|---|---|---|
| GPIO 27 | MODEM_TX | TXS0104E → SIM7600 RXD (68) |
| GPIO 26 | MODEM_RX | TXS0104E ← SIM7600 TXD (71) |
| GPIO 32 | MODEM_DTR | TXS0104E → DTR (72) |
| GPIO 33 | MODEM_RI (réveil) | TXS0104E ← RI (69) |
| GPIO 34 | MODEM_STATUS | TXS0104E ← STATUS (49) |
| GPIO 4 | MODEM_PWRKEY | NPN → PWRKEY (3) |
| GPIO 25 | MODEM_FLIGHT | NPN → FLIGHTMODE (54) |
| GPIO 5 | MODEM_RESET | NPN → RESET (4) |
| GPIO 21 | CAN_RX | SN65HVD230 R |
| GPIO 22 | CAN_TX | SN65HVD230 D |
| GPIO 35 | Tension accu | pont 1 MΩ / 1 MΩ + 100 nF |
| GPIO 36 | Présence 12 V | pont 100 kΩ / 22 kΩ |
| GPIO 23 | Relais anti-démarrage | NPN + diode de roue libre |
| GPIO 12 | LED d'état | LED + 1 kΩ vers la masse (garde GPIO 12 bas au démarrage) |
| GPIO 1/3 | Programmation | CH340C (TX/RX), EN et GPIO 0 par 2 NPN (réinitialisation automatique) |

## Composants principaux (JLCPCB / LCSC)

| Réf. | Composant | LCSC | Remarque |
|---|---|---|---|
| U1 | SIM7600G-H | C5355477 | Extended, ~67 $ |
| U2 | ESP32-WROOM-32E-N8 | C701342 | Extended |
| U3 | SN65HVD230DR | C12084 | CAN 3,3 V |
| U4, U5 | TXS0104EPWR | C44955 | 1,8 V ↔ 3,3 V |
| U6 | TPS54202DDCR | C191884 | 12 → 5 V, 2 A |
| U7 | TP4056 (ESOP-8) | C16581 | charge 500 mA (Rprog 2,4 kΩ) |
| U8, U9 | ME6211C33M5G-N | C82942 | 3,3 V (système / USB) |
| U10 | CH340C | C84681 | USB-série |
| U11 | DW01A | C351410 | protection accu |
| Q1 | FS8205A | C2830320 | MOSFET de protection |
| J1 | Nano-SIM 7P | C7529384 | |
| J2–J4 | U.FL-R-SMT-1 | C88374 | antennes |
| J5 | USB-C TYPE-C-31-M-12 | C165948 | |
| BT1 | Support 18650 | C2988620 | ou Keystone 1042 |

Passifs : pièces « Basic » JLCPCB (0603/0805) pour limiter les frais d'assemblage.

## Dimensions visées

Carte ~ 80 × 45 mm, 4 couches (RF + plan de masse), accu 18650 au dos. Boîtier
rectangulaire ~ 95 × 55 × 32 mm (à faire après le routage).
