# Boîtier v2 (pour la carte NAUTIX v1.1)

![Ouvert](apercu_v2_ouvert.png)
![Fermé](apercu_v2_ferme.png)

- `boitier_v2_fond.stl` : 136 × 105 × 38 mm (+ plot de 4 mm sous la prise)
- `boitier_v2_couvercle.stl` : 136 × 105 × 6,8 mm (fermé : environ 136 × 105 × 42 mm)
- Prévu pour JLC3DP en **nylon PA12 MJF teinté noir** (environ 48 € les deux pièces)
- Paramétrique : `python3 boitier_v2.py` régénère les STL. Le script vérifie que la carte, les composants,
  l'embase Deutsch et une fiche USB-C coudée ne touchent ni le fond ni le couvercle.
  Aperçus : `xvfb-run -a python3 apercu.py`

## Ce qui est prévu

| Élément | Détail |
|---|---|
| Carte | vissée sur 4 plots Ø8 (dessous de carte à 5 mm du fond), vis plastique autotaraudeuses Ø2,9 × 9,5 |
| Couvercle | 4 vis M3 × 10 dans des inserts thermo M3 (trou Ø4,0 × 7), lèvre de centrage |
| Étanchéité | cordon silicone Ø1,5 mm dans la gorge du plan de joint (paroi 4,4 mm) |
| Prise | embase **Deutsch DT04-6P-L012** (plan TE 0425-017-0000), collerette sur un plot en relief, découpe 25,4 × 25,4 R6,35, 4 vis M4 dans des inserts M4 borgnes (rien ne traverse la paroi), joint plat ou silicone sous la collerette |
| Buzzer | Ø12 dans un logement sur la même paroi, membrane de 1,3 mm |
| USB-C | accessible couvercle ouvert avec un câble coudé (zone de 24 mm libre devant le connecteur) |
| GPS | cadre de calage sous le couvercle pour un patch 25 × 25, flèche gravée au-dessus |
| 4G | antenne souple autocollante collée sous le couvercle |

## Câblage de la prise Deutsch (même brochage que la prise diagnostic BRP)

| DT04-6P | Signal | JST J1 de la carte |
|---|---|---|
| 1 | CAN-H | CANH |
| 2 | CAN-L | CANL |
| 3 | masse | GND |
| 4 | libre | – |
| 5 | +12 V (à confirmer au multimètre) | 12V |
| 6 | libre | – |

Le câble Y recopie les 6 broches de la prise diagnostic et se branche avec une fiche DT06-6S.

## À acheter en plus

- Embase Deutsch DT04-6P-L012 + 4 contacts mâles taille 16 + cale W6P
- 4 inserts thermo M4 (Ø5,6 × 7) + 4 vis M4 × 10 pour la collerette
- Fiche JST-XH 4 broches pré-sertie
- 4 inserts thermo M3 (Ø4,0 × 5,7) + 4 vis M3 × 10
- 4 vis plastique Ø2,9 × 9,5
- 0,5 m de cordon silicone Ø1,5 mm
- Buzzer actif Ø12, 3,3 V
- Antenne 4G souple U.FL autocollante, patch GPS 25 × 25 U.FL
