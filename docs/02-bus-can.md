# 2. Écouter et décoder le bus CAN

BRP ne publie pas le contenu de son bus CAN. On le relève donc soi-même, en
écoute passive, sur chaque jet-ski (le GTX 2023 et le GTX 2026 peuvent différer,
notamment si le tableau de bord a changé).

## 2.0 Méthode automatique : l'assistant du tableau de bord

C'est la méthode conseillée ; les sections 2.2 à 2.5 décrivent la méthode
manuelle (fichiers de la carte SD), qui reste possible.

1. Brancher le boîtier sur la prise diagnostic (section 2.1 : **vérifier au
   multimètre avant**).
2. Tableau de bord → carte du jet-ski → **Décoder le bus CAN**. Si le boîtier
   est en mode suivi, l'assistant propose de passer en sniffer.
3. Suivre les étapes dans l'ordre : moteur coupé, ralenti, **balade libre**,
   carburant, heures moteur. Pour chacune : **Démarrer**, le temps conseillé,
   **Terminer**, et saisir la valeur lue au compteur quand elle est demandée.
   - **Balade libre** (vitesse) : rouler normalement 2 à 3 minutes en extérieur,
     en variant la vitesse ; rien à saisir. Le boîtier note chaque seconde sa
     vitesse GPS et le bus, et l'analyse cherche le champ qui suit le GPS.
4. Pendant une étape, le boîtier résume les trames (pour chaque identifiant :
   min / max / moyenne de chaque octet et des valeurs 16 bits) et envoie ce
   résumé, quelques Ko, en 4G. Toutes les trames brutes restent sur la carte SD.
5. La partie **Résultat de l'analyse** compare les étapes et propose, pour
   chaque valeur, le champ qui colle (identifiant, octets, échelle) avec la
   vérification étape par étape. **Envoyer au boîtier** l'applique à distance,
   sans reflasher ; les valeurs s'affichent ensuite sur la carte du jet-ski.
6. Pour garder le résultat dans le code, copier la ligne affichée sous chaque
   résultat dans `firmware/include/profiles/<modèle>.h`.

Conseils : refaire l'étape carburant après un plein pour lever le doute ; pour
la balade, le GPS du boîtier doit voir le ciel.
Moteur **uniquement sur l'eau ou avec le refroidissement branché**.

## 2.1 Trouver CAN-H, CAN-L, masse et 12 V

La prise diagnostic est un connecteur Deutsch 6 voies, en général près du
boîtier à fusibles / de l'ECM (voir le manuel d'atelier du modèle).

Brochage relevé sur d'autres véhicules BRP utilisant la même prise 6 voies
(aucun document BRP public pour les Sea-Doo) :

| Broche | Can-Am Renegade (pinouts.ru) | Ski-Doo REV XP (Dootalk) | Can-Am Spyder (Sparx) | Probable sur Sea-Doo |
|---|---|---|---|---|
| 1 | CAN High | CAN Hi | CAN High | **CAN-H** (fil BLANC/BEIGE) |
| 2 | CAN Low | CAN Lo | CAN Low | **CAN-L** (fil BLANC/NOIR) |
| 3 | GND | masse | masse | **masse** |
| 4 | K-Line | « power in » de l'ECU (rouge/bleu) | – | ne pas utiliser |
| 5 | +12 V | alimentation accessoires (rouge/orange) | – | **+12 V** à confirmer |
| 6 | – | – | – | libre |

Les couleurs BLANC/NOIR et BLANC/BEIGE de la paire CAN sont celles du manuel
d'atelier Sea-Doo GTX 2022 ; le manuel ne donne pas le numéro des broches.
**Vérifier au multimètre avant de brancher le boîtier**, surtout la broche du 12 V.

| Mesure au multimètre | Résultat attendu |
|---|---|
| Continuité entre une broche et le (−) batterie | c'est la **masse** |
| Tension broche/masse ≈ 12 V | c'est le **+12 V** (noter s'il est permanent ou seulement jet-ski réveillé) |
| Jet-ski réveillé, tension broche/masse ≈ 2,5 à 3,5 V | **CAN-H** |
| Jet-ski réveillé, tension broche/masse ≈ 1,5 à 2,5 V | **CAN-L** |
| Batterie débranchée, résistance entre CAN-H et CAN-L | ≈ 60 Ω (confirme la paire) |

Noter le résultat ici pour chaque jet-ski :

| Broche | GTX 2023 | GTX 2026 |
|---|---|---|
| 1 / A | | |
| 2 / B | | |
| 3 / C | | |
| 4 / D | | |
| 5 / E | | |
| 6 / F | | |

## 2.2 Flasher le boîtier en mode sniffer

```bash
cd firmware
cp include/config.example.h include/config.h     # laisser SNIFFER_MODE à 1
pip install platformio
pio run -t upload
pio device monitor
```

Insérer une carte microSD : chaque mise sous tension crée un fichier
`can_000.csv`, `can_001.csv`…

Le moniteur affiche toutes les 5 s une ligne `# trames=… erreurs_bus=…`.

| Ce qu'on voit | Signification |
|---|---|
| `trames` augmente | tout va bien |
| 0 trame, `erreurs_bus` augmente | mauvais débit : mettre `CAN_BITRATE_KBPS` à 250 ; ou CAN-H/CAN-L inversés |
| 0 trame, 0 erreur | bus endormi (réveiller le jet-ski) ou câblage coupé |

## 2.3 Faire les relevés

Un fichier par situation, en notant ce qu'on fait et à quel moment. Couper et
remettre l'alimentation du boîtier entre deux relevés pour changer de fichier.

| Relevé | Manipulation | Ce qu'on cherche |
|---|---|---|
| A | jet-ski réveillé, moteur arrêté, 1 min | la base |
| B | moteur au ralenti, 1 min (**sur l'eau ou avec refroidissement branché**) | régime |
| C | paliers de régime : ~2000, ~3000, ~4000 tr/min, 20 s chacun | régime |
| D | navigation avec un téléphone GPS : paliers 10, 30, 50 km/h | vitesse |
| E | avant et après un plein | niveau carburant |
| F | noter les heures moteur affichées au compteur | heures moteur |

## 2.4 Analyser

```bash
python3 tools/can_analyze.py resume can_000.csv            # vue d'ensemble
python3 tools/can_analyze.py compare ralenti.csv 4000.csv  # octets qui changent de plage
python3 tools/can_analyze.py suivre can_002.csv 0x102      # un identifiant dans le temps
```

Méthode :

1. `compare` entre A (moteur arrêté) et C (moteur à régime) donne les octets
   candidats pour le régime.
2. `suivre` sur l'identifiant candidat : chercher une colonne 16 bits qui vaut
   directement le régime (ou régime × 4, × 8… un facteur simple). Comparer avec
   le compte-tours.
3. Même démarche pour la vitesse (relevé D, comparer au GPS du téléphone), le
   carburant (E), les heures (F : chercher la valeur affichée, parfois en
   dixièmes d'heure ou en minutes).

## 2.5 Reporter dans le firmware

Remplir le profil du modèle (`firmware/include/profiles/<modèle>.h`, ex. `profiles/gtx-2023.h`). Exemple fictif : régime sur l'ID
`0x102`, octets 2-3, gros-boutiste, valeur brute = tr/min × 4 :

```cpp
{"rpm", 0x102, 2, 2, true, 0.25f, 0.0f},
```

Tableau de résultats à tenir :

| Signal | Jet-ski | ID | Octets | Ordre | Échelle | Vérifié avec |
|---|---|---|---|---|---|---|
| rpm | GTX 2023 | 0x102 | 0-1 | gros-boutiste | × 0,25 | compte-tours (ralenti 2000 lus, 2011 décodés) |
| speed_kmh | GTX 2023 | | | | | GPS téléphone |
| fuel_pct | GTX 2023 | | | | | jauge |
| engine_hours | GTX 2023 | 0x342 | 6-7 | gros-boutiste | ÷ 60 (minutes) | compteur (668 et 669 h) |
| batt_v | GTX 2023 | 0x342 | 4 | – | × 0,1 | 12,3 V contact mis, 14,05 V au ralenti (charge) |
| coolant_c | GTX 2023 | 0x316 | 4 | – | **brut − 60** (calé moteur froid : brut 72 pour 12 °C dehors) | 75 → 15 °C froid, 82 → 108 = 22 → 48 °C au ralenti ; à revérifier moteur chaud |
| rpm | GTX 2026 | | | | | |
| … | | | | | | |

Si les deux jet-skis ont des identifiants différents, chaque boîtier est flashé
avec son propre profil (`profiles/<modèle>.h`).

Les fichiers de relevé peuvent être déposés dans ce dépôt (dossier `releves/`)
pour être analysés ensemble.
