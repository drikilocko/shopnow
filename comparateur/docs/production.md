# Mise en production (gratuite)

Ce guide explique comment mettre le comparateur en ligne pour de vrais utilisateurs, sans rien payer.

## 1. Ce que change le mode production

Il s'active avec `COMPARATEUR_MODE=production` (par défaut : `local`). La règle est centralisée dans
`comparateur/production.py` (`production()`) et dans l'attribut `Source.autorisee_en_production`.

| Élément | Local (votre PC) | Production | Pourquoi |
|---|---|---|---|
| Sources « navigateur local » `amazon_nav`, `shein_nav`, `alibaba_nav` | actives | **coupées**, Playwright jamais démarré | Les CGU d'Amazon, SHEIN et Alibaba interdisent la collecte automatisée. C'est toléré seulement pour l'usage personnel local du propriétaire. |
| Extension compagnon : `aliexpress_nav`, `temu_nav`, routes `/api/collecte*` | actives | **coupées** (routes absentes, 404) | même raison |
| Source démo (produits fictifs) | en secours | **coupée** | on ne montre jamais de faux produits à de vrais utilisateurs |
| Photos des fiches boutique (`photos_boutique`, aperçu og:image) | oui | oui, **robots.txt respecté** | lecture « aperçu de lien », comme le font les messageries |
| Serveur | Flask (dév) | **waitress** (`comparateur/wsgi.py`) | serveur WSGI multi-fils, Windows et Linux |
| Limitation de débit par IP (`/api/recherche`, `/img`) | off | **on** | protège les quotas gratuits et le serveur |
| `COMPARATEUR_SECRET` | facultatif | **obligatoire** (refus de démarrer sinon) | réservé à tout ce qui demande un secret |
| Journal | texte | **JSON sur stdout**, une ligne par évènement | lisible par les tableaux de bord des hébergeurs |

Dans les deux modes :
- **En-têtes de sécurité** : CSP (`self`, plus les images en `https:`), `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy` ;
- corps de requête limité à 1 Mo, requête de recherche limitée à 120 caractères (au-delà : 400) ;
- les erreurs sont renvoyées en JSON (`{"erreur": "..."}`), sans trace de pile ; le détail ne va que dans le journal ;
- CORS fermé (aucun en-tête `Access-Control-*`) ;
- `GET /sante` pour les vérifications de santé de l'hébergeur.

## 2. Variables d'environnement

| Variable | Défaut | Rôle |
|---|---|---|
| `COMPARATEUR_MODE` | `local` | `production` pour la mise en ligne |
| `COMPARATEUR_SECRET` | — | **obligatoire en production** : chaîne aléatoire longue, par ex. `python -c "import secrets;print(secrets.token_hex(32))"` |
| `PORT` | 5050 | port d'écoute (fourni automatiquement par Render, Koyeb et Fly) |
| `COMPARATEUR_HOTE` | `0.0.0.0` en prod, `127.0.0.1` en local | adresse d'écoute de `python -m comparateur` |
| `COMPARATEUR_DONNEES` | `comparateur/donnees` | dossier des données : cache.db, flux.db, photos.db, images_cache/ |
| `COMPARATEUR_LOG_NIVEAU` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| `COMPARATEUR_LIMITE_RECHERCHE` | 30 | recherches par minute et par IP (rafale comprise) |
| `COMPARATEUR_LIMITE_IMG` | 300 | images `/img` par minute et par IP |
| `COMPARATEUR_LIMITE_ACTIVE` | `1` en prod, `0` en local | force la limitation de débit |
| `COMPARATEUR_MANDATAIRES` | `1` en prod, `0` en local | nombre de proxys de confiance devant l'app (vraie IP lue dans `X-Forwarded-For`) |
| `COMPARATEUR_REQUETE_MAX` | 120 | longueur maximale d'une recherche |
| `COMPARATEUR_CORPS_MAX` | 1000000 | taille maximale d'un corps de requête (octets) |
| `COMPARATEUR_FILS` | 16 | fils waitress (`python -m comparateur` en production) |

Les variables plus précises (`COMPARATEUR_CACHE_DB`, `FLUX_DB`, `PHOTOS_DB`, `IMAGES_CACHE_DIR`) gardent la
priorité sur `COMPARATEUR_DONNEES`. Les clés des boutiques sont décrites dans `comparateur/.env.example`.

Au démarrage, le journal indique le mode, le dossier de données, les sources actives, ce qui manque à
chaque source inactive et les compteurs de quotas gratuits. Il avertit aussi s'il n'y a aucune source réelle.

## 3. Lancer en production sur sa machine (essai)

```bash
pip install -r comparateur/requirements-prod.txt
# Linux / macOS / Git Bash
COMPARATEUR_MODE=production COMPARATEUR_SECRET=change-moi PORT=8080 \
  waitress-serve --listen=0.0.0.0:8080 comparateur.wsgi:app
# PowerShell
$env:COMPARATEUR_MODE="production"; $env:COMPARATEUR_SECRET="change-moi"
waitress-serve --listen=0.0.0.0:8080 comparateur.wsgi:app
curl http://127.0.0.1:8080/sante
```
`python -m comparateur` fonctionne aussi : en production, il lance waitress et non le serveur de dév de Flask.

## 4. Déployer gratuitement

Les fichiers prêts à l'emploi sont dans `comparateur/deploiement/`. Copiez celui de votre hébergeur à la
**racine du dépôt** (le chemin de build part de la racine). Copiez aussi `deploiement/.dockerignore` si
vous construisez l'image Docker : il évite d'y mettre `.env`, `donnees/` et `flux_urls.txt`.

**Limites communes aux offres gratuites :**
- **mise en veille** : sans visite, l'instance s'arrête ; la première visite suivante attend de 30 à 60 s ;
- **disque éphémère** : le cache, les flux importés et les compteurs de quotas sont effacés à chaque
  redéploiement ou redémarrage. Conséquences : le cache se reconstruit tout seul, les flux sont
  réimportés au démarrage (si `FLUX_URLS` est défini), mais **les compteurs de quotas repartent à zéro**.
  Gardez donc de la marge sur les sources « quota gratuit » ou utilisez un volume persistant (Fly.io) ;
- mémoire limitée (256 à 512 Mo) : un seul processus waitress (multi-fils) suffit.

### Render (le plus simple)
1. Poussez le dépôt sur GitHub, puis copiez `comparateur/deploiement/render.yaml` à la racine sous le nom `render.yaml`.
2. Sur render.com : **New > Blueprint**, choisissez le dépôt. Render lit `render.yaml` (offre `free`,
   build `pip install -r comparateur/requirements-prod.txt`, santé sur `/sante`) et génère `COMPARATEUR_SECRET`.
3. Dans **Environment**, saisissez les clés des boutiques (`EBAY_CLIENT_ID`, `FLUX_URLS`, etc.).
4. Une fois le déploiement terminé, ouvrez `https://<nom>.onrender.com/sante`.
Sur l'offre gratuite, l'instance dort après 15 min sans visite et le disque est éphémère.

### Fly.io
1. Installez `flyctl`, puis `fly auth signup` (une carte bancaire peut être demandée pour vérification).
2. Copiez `comparateur/deploiement/fly.toml` à la racine, puis `fly launch --no-deploy --copy-config`
   (choisissez un nom d'app unique).
3. `fly secrets set COMPARATEUR_SECRET=<aléatoire> EBAY_CLIENT_ID=... EBAY_CLIENT_SECRET=...`
4. Optionnel, pour garder cache, flux et compteurs : `fly volumes create donnees --size 1 --region cdg`,
   puis décommentez le bloc `[mounts]`.
5. `fly deploy`. Les machines s'arrêtent sans trafic (`auto_stop_machines`) et redémarrent à la demande.

### Koyeb
1. Sur koyeb.com : **Create Web Service > GitHub**, choisissez le dépôt.
2. Builder **Dockerfile**, chemin `comparateur/deploiement/Dockerfile`. Vous pouvez aussi choisir le
   buildpack Python avec la commande de `deploiement/Procfile`.
3. Port exposé : `8080`. Health check HTTP sur `/sante`.
4. Dans **Environment variables**, ajoutez `COMPARATEUR_MODE=production`, puis `COMPARATEUR_SECRET` et les
   clés en type **Secret**.
5. Instance **Free** : elle se met en veille sans trafic et son disque est éphémère.

### Clés et secrets
- Ne commitez jamais `.env` ni `flux_urls.txt` (déjà dans `.gitignore`). Saisissez les clés dans
  l'interface de l'hébergeur : Environment / Secrets, ou `fly secrets set`.
- Utilisez un `COMPARATEUR_SECRET` différent par environnement. Le changer ne casse rien.
- Tests automatiques : copiez `comparateur/deploiement/github-ci.yml` dans `.github/workflows/tests.yml`.
  La suite `unittest` tourne alors à chaque push.

## 5. Rafraîchissement quotidien des flux

Si des flux sont configurés (`FLUX_URLS`, sinon `comparateur/flux_urls.txt`), un fil d'arrière-plan
vérifie toutes les heures leur âge et les réimporte quand ils ont plus de 24 h. Il démarre aussi bien
avec `python -m comparateur` qu'avec `waitress-serve comparateur.wsgi:app` (via `app.demarrer()`).
waitress ne lance qu'un processus, mais si plusieurs processus ou instances partagent le même dossier de
données, un **verrou de fichier** (`$COMPARATEUR_DONNEES/flux-auto.lock`, `production.verrou_exclusif`)
garantit qu'un seul processus fait le rafraîchissement. Le verrou est libéré automatiquement à la fin du
processus. Sur disque éphémère, les flux sont réimportés à chaque démarrage : la première minute,
l'index peut être vide.

## 6. Surveillance

- `GET /sante` renvoie `200 {"ok": true, "mode": "production", "cache": "ok", "sources_actives": N}`.
  Il renvoie `503` si la base de cache n'est pas inscriptible. Branchez-y la vérification de santé de
  l'hébergeur, et éventuellement un moniteur gratuit externe (UptimeRobot, toutes les 5 min, ce qui
  empêche aussi la mise en veille, dans la limite des heures gratuites).
- Le journal JSON sur stdout contient une ligne par requête (méthode, chemin, statut, durée), **sans IP
  ni texte de recherche**, plus les erreurs avec leur trace. Il est consultable dans le tableau de bord
  de l'hébergeur.
- `GET /api/sources` affiche l'état de chaque source.

## 7. Check-list légale (France)

- [x] **Affiliation signalée** sur la page : pied de page « Liens affiliés : nous pouvons percevoir une
  commission » (obligation de transparence, art. L111-7 du Code de la consommation pour les comparateurs).
- [ ] **Mentions légales** (LCEN art. 6) : éditeur (nom ou raison sociale, adresse, contact), directeur
  de la publication, hébergeur (nom, adresse, téléphone : Render, Fly.io ou Koyeb). À ajouter sur une page dédiée.
- [ ] **Critères de classement** expliqués (art. L111-7 et D111-7) : le classement par score qualité/prix est
  décrit dans `docs/score.md`. Publiez-en un résumé, et précisez si un classement dépend d'une rémunération
  (ici, non).
- [x] **Vie privée (RGPD)** : aucun compte, aucun cookie, aucune donnée personnelle conservée. Le cache garde
  des requêtes de recherche anonymes et des produits ; le journal ne contient ni IP ni recherche.
  La limitation de débit garde les IP **en mémoire seulement**, quelques minutes, sans les écrire. À
  indiquer dans une courte page « Confidentialité ».
- [x] **Collecte automatisée** : aucune en production (sources navigateur et extension coupées). Seuls les
  API officielles, les flux d'affiliation et l'aperçu og:image respectueux de robots.txt sont utilisés.
- [ ] Respecter les conditions de chaque programme d'affiliation : mention exigée, interdiction de
  modifier les prix, durée de cache des prix (Amazon : 24 h maximum, prix affichés avec leur date).
