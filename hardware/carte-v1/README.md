# NAUTIX by WinO — carte sur mesure v1

Carte unique 90 × 68 mm, 4 couches, qui remplace LilyGO + module CAN + convertisseur 12 V.
Assemblée par JLCPCB (fichiers dans `fabrication/`).

| Bloc | Composant |
|---|---|
| Entrée | J1 JST-XH 4 broches : 12 V, GND, CANH, CANL |
| Alim | polyfuse 1,5 A, SS54C anti-inversion, TVS SMBJ18A, buck TPS5430 → 4,06 V (modem), AP2112K → 3,3 V |
| Calcul | ESP32-WROOM-32E-N4 (même puce que la LilyGO, sans PSRAM — inutile au firmware) |
| 4G + GPS | SIM7600E-H, U.FL 4G + U.FL GPS (antenne GPS passive), nano-SIM |
| CAN | SN65HVD230, JP1 ouvert = émission coupée (écoute seule), JP2 = 120 Ω (laisser ouvert sur le jet) |
| Divers | microSD, USB-C + CH340C (téléversement auto), LED, buzzer externe (TP5/TP6), mesure 12 V sur GPIO35 |

Brochage ESP32 identique à la LilyGO T-SIM7600 → le firmware tourne tel quel.
Seul changement : réveil CAN sur **GPIO39** (`WAKE_PIN 39`), le GPIO34 étant le STATUS du modem.

## Commande JLCPCB
1. PCB : charger `NAUTIX_v1_gerbers_JLCPCB.zip`, 4 couches, 1,6 mm, empilement JLC04161H-7628.
2. Assemblage : « Standard PCBA », face du dessus, charger BOM + CPL.
3. Vérifier dans l'outil : les 2 condensateurs 47 µF (C23, C24) sont à choisir ; contrôler l'orientation
   des circuits intégrés et des diodes sur l'aperçu 3D (les rotations KiCad/JLC diffèrent parfois).
4. J1 (connecteur traversant) : soudure à la vague ou à la main.

## Statut
Version 1 non testée : contrôle DRC sans erreur électrique (1 patte de blindage de la microSD non reliée
au plan de masse, sans effet). Prévoir une série d'essai.
