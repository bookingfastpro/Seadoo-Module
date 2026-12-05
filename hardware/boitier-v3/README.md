# Boîtier v3 (carte NAUTIX v1.2 + embase Deutsch DT13-6P soudée)

![Ouvert](apercu_v3_ouvert.png)
![Fermé](apercu_v3_ferme.png)

- `boitier_v3_fond.stl` : 109,4 × 119,5 × 43,8 mm ; `boitier_v3_couvercle.stl` : 6,0 mm (fermé ≈ 46,8 mm), version compacte : plus de zone USB, la carte se flashe avant montage
- JLC3DP, nylon PA12 MJF teinté noir. `python3 boitier_v3.py` régénère et vérifie les collisions.

## Embase DT13-6P (TE, coudée, soudée sur la carte, repère J7)

Cotes tirées du modèle 3D TE `c-dt13-6p-99-3d.stp` et du plan ENG_CD_DT13-6P rev D :

- La carte est vissée sous l'embase par 3 vis #4 Plastite (par-dessous), puis l'ensemble est posé dans le fond.
- La collerette caoutchouc s'appuie à l'intérieur de la paroi avant (0,15 mm de compression prévue).
- Découpe de paroi 25,17 × 21,84 R6,35 (plan TE) ; 2 vis #6 Plastite par l'extérieur (trous Ø3,94, entraxe 32,89).
- Paroi amincie à 2,5 mm autour de l'embase : le nez dépasse d'environ 12 mm pour la fiche DT06-6S.
  **À vérifier à la réception : la fiche DT06-6S doit s'enclencher complètement (clic du verrou).**

| Broche | Signal |
|---|---|
| 1 | CAN-H |
| 2 | CAN-L |
| 3 | masse |
| 4, 6 | libres |
| 5 | +12 V |

Même brochage que la prise diagnostic BRP : le câble Y se branche directement dessus.

## Montage
1. Souder J7 (DT13-6P) sur la carte (6 broches traversantes), visser les 3 vis #4 par-dessous.
2. Poser 4 inserts M3 thermo dans les colonnes du fond.
3. Présenter la carte : nez de l'embase dans la découpe, visser les 2 vis #6 par l'extérieur, puis les 4 vis plastique Ø2,9 × 6,5 dans les plots.
4. Cordon silicone Ø1,5 dans la gorge, couvercle, 4 vis M3 × 10.

## À acheter
- TE DT13-6P (Mouser), éventuellement le joint de collerette 1013-004-0606
- 3 vis Plastite #4 × 1/4" (ou vis plastique 2,9 × 6,5) + 2 vis Plastite #6 × 3/8" (ou vis plastique 3,5 × 9,5)
- 4 inserts thermo M3 (Ø4,0) + 4 vis M3 × 10, 4 vis plastique Ø2,9 × 6,5, cordon silicone Ø1,5
- Antenne 4G souple U.FL, patch GPS 25 × 25 U.FL


## Carte v1.3 : USB-C vertical

Le USB-C coudé (HRO TYPE-C-31-M-12) est remplacé par un USB-C vertical SHOU HAN TYPE-C 16PLT-H6.5 (LCSC C3151748), à (5 ; 43) sur la carte. On branche le câble par le dessus, couvercle ouvert (flash, config, logs). Le boîtier ne change pas ; `boitier_v3.py` contrôle en plus que la fiche (surmoulage 12,5 × 7) descend librement.


## Carte v1.4 : antennes intégrées

Antenne 4G MyAntenna ADCH002 (C22467621) soudée au bord droit avec sa zone sans cuivre (9 x 39,5 mm) et le réseau d'adaptation de la fiche technique (L2 22 nH, L3 2,2 nH, L4 4,3 nH, L5 18 nH, R30 0 R, C28 non monté). Patch GPS céramique 18 x 18 x 4 mm (C962215) en haut de la carte, alimenté par la face dessous. Plus de U.FL. Trou H4 décalé à x = 42 : le boîtier v3 suit (plot déplacé), il faut donc réimprimer le fond.

Après réception : vérifier le ROS de l'antenne 4G (ou au minimum le RSSI, commande AT+CSQ) et ajuster L2 à L5 / C28 si besoin.
