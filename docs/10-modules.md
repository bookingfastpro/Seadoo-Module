# 10. Boîtiers, numéros de série et comptes clients

Tous les boîtiers reçoivent **le même logiciel**. Chaque boîtier crée lui-même, à son
premier démarrage, son identité :

| Élément | D'où il vient | Où il est gardé |
|---|---|---|
| Numéro de série `NX-XXXXXXXX` | puce du boîtier (adresse MAC) | imprimé sur l'étiquette |
| Code d'appairage `XXXX-XXXX` | tiré au sort | étiquette ; le serveur n'a que son empreinte |
| Clé du boîtier | tirée au sort | mémoire du boîtier ; le serveur n'a que son empreinte |

## À l'atelier : préparer un boîtier neuf

1. `firmware/include/config.h` sans `DEVICE_ID` ni `DEVICE_KEY`, avec
   `VEHICLE_PROFILE "profiles/generic.h"` (voir `config.example.h`).
2. Brancher le boîtier en USB : `cd firmware && pio run -t upload`.
3. `python tools/provision.py COM3` : affiche le numéro et le code pour l'étiquette et
   les ajoute à `tools/etiquettes/boitiers.csv` (ignoré par git, à garder en lieu sûr).
4. Mettre la carte SIM et allumer le boîtier : il s'enregistre seul à son premier
   contact 4G (fonction `ingest`), sans propriétaire.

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
