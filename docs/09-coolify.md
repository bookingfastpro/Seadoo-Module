# 9. Héberger le tableau de bord sur Coolify

Le tableau de bord (`dashboard/`) est un site statique servi par nginx dans un
conteneur Docker. Les adresses et la clé publique Supabase sont données à
Coolify par des variables d'environnement : `config.js` est généré au démarrage
du conteneur, rien de secret n'est dans le dépôt ni dans l'image.

## 9.1 Créer le compte du tableau de bord (Supabase, une seule fois)

1. Supabase → Authentication → Users → **Add user** → *Create new user* :
   ton e-mail et un mot de passe (coche *Auto Confirm User*).
2. Authentication → Sign In / Providers : décoche **Allow new users to sign up**,
   pour que personne d'autre ne puisse créer de compte.

## 9.2 Récupérer la clé publique

Supabase → Project Settings → API Keys → onglet **Legacy API Keys** → copier la
clé **anon public**. Elle est faite pour être visible dans un navigateur : la
sécurité vient de la connexion et des règles RLS. Ne jamais utiliser la clé
`service_role`.

## 9.3 Créer l'application dans Coolify

1. **+ New** → *Public Repository* → `https://github.com/bookingfastpro/Seadoo-Module`
   (ou *Private Repository (with GitHub App)* si le dépôt devient privé).
2. Branche : `boitier-3d`.
3. **Build Pack** : `Dockerfile`.
4. **Base Directory** : `/dashboard` — **Dockerfile Location** : `/Dockerfile`.
5. **Ports Exposes** : `80`.
6. **Environment Variables** :

   | Variable | Valeur |
   |---|---|
   | `SUPABASE_URL` | `https://cagtnqkytcqqvkrjursf.supabase.co` |
   | `SUPABASE_ANON_KEY` | la clé *anon public* de l'étape 9.2 |
   | `MQTT_URL`, `MQTT_USER`, `MQTT_PASS` | facultatif, seulement avec un broker MQTT (docs/06) |

7. **Domains** : ton domaine (ex. `https://seadoo.mondomaine.fr`) ; Coolify
   s'occupe du certificat HTTPS.
8. **Deploy**. Les journaux doivent afficher
   `seadoo: config.js genere pour https://...supabase.co`.
   Le conteneur répond sur `/healthz` (vérification de santé).

Chaque `git push` sur la branche peut redéployer automatiquement (option
*Auto Deploy* de Coolify).

## 9.4 Utilisation

- Se connecter avec le compte de l'étape 9.1.
- Chaque boîtier affiche son **mode réel** (pastille *suivi* ou *sniffer*) et
  la date de son dernier contact.
- **Passer en sniffer / Passer en suivi** : le mode voulu est enregistré tout de
  suite ; le boîtier l'applique à son prochain contact avec le serveur, puis
  redémarre dedans :
  - depuis le **sniffer** : dans la minute (signe de vie toutes les 60 s) ;
  - depuis le **suivi** : au prochain envoi, soit jusqu'à 30 min jet-ski à
    l'arrêt (réveil périodique), 30 s moteur tournant.
- En sniffer, la carte affiche le nombre de trames CAN vues, le réseau et le GPS.
  Le détail des trames reste sur la carte SD et la page WiFi `NAUTIX-xxxx`.

## 9.5 Installer l'application sur le téléphone (PWA)

Le tableau de bord est une application installable : icône NautiX sur l'écran
d'accueil, ouverture en plein écran, et ouverture possible sans réseau
(dernière version connue de la page ; les données, elles, ont besoin du réseau).

- **Android (Chrome)** : ouvrir le tableau de bord, en bas du panneau toucher
  **Installer** (ou menu ⋮ → Installer l'application).
- **iPhone (Safari)** : toucher Partager puis **Sur l'écran d'accueil**.
- **Ordinateur (Chrome / Edge)** : bouton Installer dans le panneau ou icône
  d'installation dans la barre d'adresse.

L'installation demande que le site soit servi en **HTTPS** (Coolify s'en charge
avec le domaine configuré).

## 9.6 Pages du site

| Adresse | Page |
|---|---|
| `/` | Page d'accueil (présentation de NautiX, formulaire « Demander une démo ») |
| `/app/` | Application : connexion puis tableau de bord |

L'application installée (PWA) s'ouvre toujours sur `/app/`, la connexion. Les
demandes envoyées depuis le formulaire arrivent dans la table `leads` de
Supabase (Table Editor → leads) ; les visiteurs peuvent seulement en ajouter.
Migration : `backend/supabase/migrations/007_leads.sql`.

## Mettre à jour un boîtier à distance

1. Compiler : `cd firmware && pio run` (avec le `config.h` du boîtier visé : sa clé est
   dans le logiciel).
2. Panel → module → **Logiciel du boîtier** → **Mettre à jour** → choisir
   `firmware/.pio/build/tsim7600/firmware.bin`.
3. Le panel vérifie que le fichier est bien pour ce boîtier et qu'il saura encore se
   mettre à jour, puis le dépose dans le stockage privé.
4. Au contact suivant, moteur arrêté, le boîtier télécharge le logiciel en 4G
   (~2 min pour 900 Ko), vérifie l'empreinte, l'installe et redémarre. En mode suivi,
   le contact suivant peut prendre jusqu'à 30 min (veille).

La première version qui sait se mettre à jour s'installe une fois au câble USB.
