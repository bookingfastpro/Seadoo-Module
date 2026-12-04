# Boîtier v2 (pour la carte NAUTIX v1.1)

![Ouvert](apercu_v2_ouvert.png)
![Fermé](apercu_v2_ferme.png)

- `boitier_v2_fond.stl` : 136 × 105 × 29,4 mm
- `boitier_v2_couvercle.stl` : 136 × 105 × 6,8 mm (fermé : environ 136 × 105 × 33 mm)
- Prévu pour JLC3DP en **nylon PA12 MJF teinté noir** (environ 48 € les deux pièces)
- Paramétrique : `python3 boitier_v2.py` régénère les STL. Le script vérifie que la carte, les composants,
  l'embase M12 et une fiche USB-C coudée ne touchent ni le fond ni le couvercle.
  Aperçus : `xvfb-run -a python3 apercu.py`

## Ce qui est prévu

| Élément | Détail |
|---|---|
| Carte | vissée sur 4 plots Ø8 (dessous de carte à 5 mm du fond), vis plastique autotaraudeuses Ø2,9 × 9,5 |
| Couvercle | 4 vis M3 × 10 dans des inserts thermo M3 (trou Ø4,0 × 7), lèvre de centrage |
| Étanchéité | cordon silicone Ø1,5 mm dans la gorge du plan de joint (paroi 4,4 mm) |
| Prise | embase **M12 5 broches codage A** (standard NMEA 2000), montage avant, filetage PG9 ou M16 × 1,5, trou Ø16,3, plan d'appui extérieur Ø27 pour le joint torique, écrou à l'intérieur |
| Buzzer | Ø12 dans un logement sur la même paroi, membrane de 1,3 mm |
| USB-C | accessible couvercle ouvert avec un câble coudé (zone de 24 mm libre devant le connecteur) |
| GPS | cadre de calage sous le couvercle pour un patch 25 × 25, flèche gravée au-dessus |
| 4G | antenne souple autocollante collée sous le couvercle |

## Câblage de la prise M12 (brochage NMEA 2000)

| M12 | Signal | JST J1 de la carte |
|---|---|---|
| 1 | blindage / non connecté | – |
| 2 | +12 V | 12V |
| 3 | masse | GND |
| 4 | CAN-H | CANH |
| 5 | CAN-L | CANL |

Côté jet, le câble Y (DT04-6P / DT06-6S) se termine par une fiche M12 femelle 5 broches.

## À acheter en plus

- Embase M12 5 broches mâle, montage avant, pré-câblée (PG9 ou M16)
- Câble M12 femelle 5 broches (côté câble Y)
- Fiche JST-XH 4 broches pré-sertie
- 4 inserts thermo M3 (Ø4,0 × 5,7) + 4 vis M3 × 10
- 4 vis plastique Ø2,9 × 9,5
- 0,5 m de cordon silicone Ø1,5 mm
- Buzzer actif Ø12, 3,3 V
- Antenne 4G souple U.FL autocollante, patch GPS 25 × 25 U.FL
