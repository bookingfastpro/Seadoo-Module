# 10. Boîtiers, numéros de série et comptes clients

Tous les boîtiers reçoivent **le même logiciel**. Chaque boîtier crée lui-même, à son
premier démarrage, son identité :

| Élément | D'où il vient | Où il est gardé |
|---|---|---|
| Numéro de série `NX-XXXXXXXX` | puce du boîtier (adresse MAC) | imprimé sur l'étiquette |
| Code d'appairage `XXXX-XXXX` | tiré au sort | étiquette ; le serveur n'a que son empreinte |
| Clé du boîtier | tirée au sort | mémoire du boîtier ; le serveur n'a que son empreinte |

## À l'atelier : préparer un boîtier neuf

Double-clic sur **`tools/atelier.cmd`** (ou `python tools/atelier.py` avec le Python
de PlatformIO) : l'atelier s'ouvre dans le navigateur (http://localhost:8790) et guide
pas à pas.

1. **Brancher** : carte SIM sans code PIN, antennes 4G et GPS, accu 18650, câble USB-C.
   Le port du boîtier est détecté tout seul.
2. **Installer le logiciel** : compile et installe la version `production` (aucune
   identité dedans). Option **« Boîtier recyclé : tout effacer »** pour un boîtier
   repris à un client : connexion super-admin, l'atelier lit le numéro de série et
   affiche le module et son compte, puis le **retire du compte avec tout son
   historique** (fonction `recycle_device`), efface la mémoire du boîtier et réinstalle.
   Le boîtier repart comme un neuf (nouveau code d'appairage, nouvelle étiquette).
   Réservé au super-admin : brancher un boîtier sur un PC ne suffit jamais à le
   détacher du compte de son propriétaire (antivol).
   L'atelier lit l'adresse Supabase et la clé publique dans `tools/atelier.config.json`
   (ignoré par git) : `{"supabaseUrl": "https://xxxx.supabase.co", "supabaseKey": "sb_publishable_..."}`.
3. **Vérifier** : le boîtier redémarre en *mode atelier* (il reste éveillé) et se teste
   seul, résultat par résultat : accu, modem 4G, carte SIM, réseau et signal, internet
   (APN), serveur (ce premier contact l'enregistre), GPS (60 s), bus CAN.
   GPS et CAN sont « à vérifier » à l'intérieur sans jet-ski : c'est normal.
4. **Étiquette** : numéro de série, code d'appairage et, si l'adresse de l'app est
   renseignée, un QR code qui ouvre l'app avec le numéro et le code déjà remplis.
   Impression au format 62 × 29 mm.

Chaque boîtier est noté dans `tools/etiquettes/boitiers.csv` avec le résultat des
vérifications (ignoré par git : à garder en lieu sûr). En ligne de commande,
`python tools/provision.py COM3` lit seulement le numéro et le code.

## Chez le client : ajouter un module

App → **Mes modules** → **Ajouter** : numéro de série, code d'appairage, puis
marque → modèle → année. Seuls les véhicules **compatibles** sont proposés (actifs
dans le catalogue et dont le décodage CAN est connu). Le décodage du modèle est
envoyé au boîtier à son prochain contact : aucun flash nécessaire.

Un compte peut avoir autant de modules qu'il veut et ne voit que les siens.
**Retirer ce module de mon compte** (fiche du module) efface son historique et
libère le boîtier, qui peut être relié à un autre compte avec le même code.
Après 10 codes faux, le boîtier est bloqué jusqu'à remise à zéro par le support
(`update devices set claim_failures = 0 where serial = '...'`).

## Super-admin

Le premier compte créé est super-admin : il voit tous les modules, l'assistant de
décodage, la mise à jour du logiciel, et les modèles pas encore décodés.
Ajouter un modèle au catalogue (éditeur SQL) :

```sql
insert into vehicle_models (id, type, make, model, year, firmware_profile, signals)
values ('seadoo-rxpx-2024', 'jetski', 'Sea-Doo', 'RXP-X', '2024', 'profiles/generic.h',
        '[{"n":"rpm","id":258,"s":0,"l":2,"be":true,"k":0.25,"o":0}]');
```

`signals` reprend le format de l'assistant de décodage (`devices.signals`) : décoder
un boîtier de ce modèle avec l'assistant, puis copier son `signals`.

## Équipe : partager ses modules

Le propriétaire ouvre **Équipe** (liste des modules) puis **Ajouter un membre** :
e-mail, mot de passe provisoire (proposé, à transmettre), rôle et modules partagés.

| Rôle | Peut faire |
|---|---|
| Consultation | carte, données, alertes |
| Pilotage | + commandes : démarrage, zone, bridage, anti-collision, mode à l'arrêt |

Restent au propriétaire : nom, véhicule, mode suivi/sniffer, retrait du module,
équipe. Au super-admin : décodage du bus CAN et mise à jour du logiciel.
Si l'e-mail a déjà un compte NautiX, il reçoit simplement l'accès (son mot de passe
ne change pas). Le membre peut quitter un partage (« Ne plus suivre ce module »).
Un module retiré, revendu ou recyclé n'est plus partagé.

Côté serveur : table `device_members` (migration 018), fonction `team` (création
des comptes, clé service), règles d'accès `sees_device` / `drives_device`.

## Balades : point de départ et historique

Le propriétaire pose ses **points de départ** dans la liste des modules → **Zones et
départs** → **Placer un point de départ** : un nom, un rayon (100 m par défaut, de 20 à
5000 m), puis un toucher sur la carte. Ils valent pour **tous ses modules**, et il peut
y en avoir plusieurs (un par ponton).

- Le jet-ski **sort de tous les cercles** (avec 10 m de marge) : une balade commence, à
  partir du dernier point vu dans un cercle.
- Il **entre dans l'un des cercles** (le même ou un autre) : la balade se termine. Son tracé et ses chiffres
  (durée, distance, vitesses moyenne et max, régime max, carburant consommé, heures
  moteur) sont enregistrés dans `rides`.
- Moins d'une minute ou de 150 m : c'est le GPS qui a tremblé au bord, la balade est
  ignorée.
- Dernier point de départ supprimé : les balades en cours se terminent.

**Précision :** moteur tournant, le boîtier relève sa position **chaque seconde** et
l'envoie avec les relevés de régime (paquet toutes les ~4 s, table `positions`,
migration 020). Le tracé suit donc exactement le passage du jet-ski ; pendant un envoi
4G (1 à 2 s), une ou deux positions peuvent manquer. Les positions de plus de 60 jours
sont effacées ; les balades gardent leur propre tracé. Un boîtier avec un ancien
logiciel n'envoie qu'un point toutes les 30 s : son tracé est approximatif.

La carte n'affiche plus de tracé permanent : on choisit une balade dans
**Historique des balades** (fiche du module) pour voir son tracé. Une balade en cours
se suit en direct. Le propriétaire peut supprimer une balade.

Côté serveur, tout se fait dans la base à chaque point GPS reçu (déclencheur
`rides_on_point` sur `telemetry`, migration 019) : rien à changer dans le boîtier.

## Zones interdites

Liste des modules → **Zones et départs** → **Dessiner une zone interdite** : on touche la carte
à chaque coin (3 points minimum, jusqu'à 200), puis **Terminer**, un nom et une
vitesse limite (facultative). Les zones valent pour tous les modules du propriétaire ;
les membres de son équipe les voient sur la carte.

À chaque position reçue (table `positions` ou point complet), la base vérifie si le
jet-ski est dans une zone (migration 021) :

- entrée : alerte « … est entré dans la zone interdite … » ;
- vitesse au-dessus de la limite (+2 km/h de tolérance) : une alerte par passage ;
- sortie : alerte, seulement après 10 s dehors (le GPS qui tremble au bord ne crée
  pas d'alertes en série).

**Zones gardées dans le boîtier.** À chaque contact, le boîtier annonce la version de
zones qu'il a (`zones_v`) ; si elle a changé, la fonction `ingest` lui envoie les zones
interdites du compte (16 zones et 400 points au plus, coordonnées à ~1 m). Il les garde
en mémoire (NVS, conservée hors tension) et vérifie lui-même, à chaque position (1 par
seconde moteur tournant), s'il est dans une zone, **même sans 4G** : le GPS n'a pas
besoin du réseau. Sortie confirmée après 10 s dehors. Les longues réponses du serveur
(plus de 1 Ko) sont lues par morceaux.

**Pas encore de limitation automatique de la vitesse** : il faut d'abord la commande
de bridage du calculateur (docs/08). Ce jour-là, le boîtier l'appliquera lui-même
à l'entrée d'une zone (`zoneLimitApply()` dans le firmware), avec ou sans 4G.

Les points de départ sont rangés au même endroit (**Zones et départs**) : cercles
bleus sur la carte, stockés dans `zones` avec `kind = 'home'` (migration 022).

## Voyants et défauts moteur

BRP ne publie pas ses trames de voyants : le boîtier **apprend l'état normal** du bus
puis signale ce qui en sort (migration 023).

1. **Apprentissage** : pendant les 5 premières minutes moteur tournant (régime > 400
   tr/min), le boîtier note, pour chaque identifiant et chaque octet, les bits déjà vus
   à 1 et ceux toujours à 1. Compteurs et sommes de contrôle, qui bougent tout le
   temps, sont ignorés d'office. L'état appris est gardé en mémoire (NVS).
2. **Surveillance** : ensuite, un bit qui sort de l'état normal, même un instant, est un
   écart (identifiant, octet, valeur, bits). Une trame jamais vue en marche normale est
   signalée aussi (« trame inconnue »). Retour à la normale après 3 s.
3. **Identification** : le super-admin voit les écarts dans **État du boîtier →
   Signaux inhabituels du bus** et les **nomme** (« Surchauffe »...) au moment où le
   voyant s'allume au tableau de bord. Le nom vaut pour le modèle du module.
4. **Client** : un écart nommé allume la ligne **Voyants** (section Moteur) et envoie
   une alerte (si « Prévenir le client » est coché).

À faire après un changement de véhicule, ou si l'apprentissage a eu lieu avec un voyant
allumé : **Réapprendre l'état normal** (même écran).

Côté serveur : `devices.watch_epoch` / `watch_pct` / `flags_active`, tables `can_flags`
(voyants nommés) et `can_events` (écarts reçus, super-admin seulement).
