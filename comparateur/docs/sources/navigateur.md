# Sources « navigateur » : Amazon.fr, SHEIN, Alibaba.com

Trois sources gratuites lisent la **page publique de résultats** de chaque boutique avec un vrai
navigateur local (Chromium de Playwright), comme vous la verriez vous-même :

| Source        | Page lue                                              | Données                                                        |
|---------------|-------------------------------------------------------|----------------------------------------------------------------|
| `amazon_nav`  | `https://www.amazon.fr/s?k=<q>`                       | ASIN, titre, prix, prix barré, note, nb d'évaluations, achats du mois, photo, livraison |
| `shein_nav`   | `https://fr.shein.com/pdsearch/<q>/`                  | goods_id, nom, prix soldé / prix public (EUR), photo, note, nb d'avis |
| `alibaba_nav` | `https://french.alibaba.com/g/<mots-cles>.html`       | titre, fourchette de prix (palier bas -> prix), MOQ, fournisseur (nom, années, note), photo |

Code : `comparateur/navigateur.py` (moteur partagé), `comparateur/sources/amazon_nav.py`,
`shein_nav.py`, `alibaba_nav.py`. Chaque source a une fonction pure `convertir_html(html)` testée
hors ligne (`comparateur/tests/test_navigateur.py`, pages réelles allégées dans `tests/echantillons/nav_*.html`).

## Activer / désactiver

Rien à installer de plus que Playwright et son Chromium (`pip install playwright` puis
`python -m playwright install chromium`). Les trois sources sont **actives par défaut**.

| Variable                      | Effet |
|-------------------------------|-------|
| `NAVIGATEUR_SOURCES`          | facultative. Restreint la liste : `amazon_nav,alibaba_nav`. `aucune` les coupe toutes. |
| `NAVIGATEUR_VISIBLE=1`        | affiche la fenêtre du navigateur (sinon : sans fenêtre). Sert à valider soi-même une vérification. |
| `AMAZON_NAV_SPONSORISES=1`    | garde les résultats sponsorisés d'Amazon (écartés par défaut). |

Démarrage : `navigateur.prechauffer()` (à appeler au lancement de l'app, ne bloque pas) ouvre
Chromium en arrière-plan (~1,5 s) ; sinon il s'ouvre à la première recherche. Un seul navigateur,
réutilisé ; les trois boutiques sont lues **en parallèle**, un onglet chacune. Fermeture automatique
à la sortie du programme.

Profil persistant : `comparateur/donnees/profil_navigateur` (non versionné). Vos choix de cookies et
les vérifications que vous validez vous-même dans la fenêtre y restent.

## Règles (non négociables)

- **Aucune résolution de captcha**, ni automatique ni par un service tiers.
- **Aucun camouflage** : pas de plugin « stealth », pas d'usurpation d'empreinte, aucune
  modification des propriétés `navigator` (user-agent, webdriver…). Chromium se présente tel qu'il est.
- **Pas de rotation de proxy, pas de connexion automatique** à un compte.
- **Faible volume** : une seule page de résultats par boutique et par requête ; le cache de 6 h de
  l'application évite de redemander la même chose ; au plus **une recherche par boutique toutes les 10 s**.
- **Vérification = arrêt.** Si la page affiche un captcha, « Toutes nos excuses » / « make sure
  you're not a robot » (Amazon), la page de risque SHEIN (`/risk/challenge`), le curseur Alibaba
  (« Captcha Interception », punish, x5sec), la source s'arrête avec le message
  « vérification demandée par <boutique> : relancez avec NAVIGATEUR_VISIBLE=1 et validez-la vous-même »
  et la boutique est **mise en pause 30 min**. En mode visible, la source attend (2 min) que vous
  validiez vous-même dans la fenêtre, puis recharge la page une fois.
- **Bannière de cookies** : on clique uniquement « Refuser » / « Continuer sans accepter » si le bouton
  existe ; sinon on la laisse.
- Alibaba : la recherche `/trade/search` est interdite par le robots.txt d'Alibaba (`Disallow: /trade/`)
  et montre un curseur anti-robot ; on lit donc la page publique par mot-clé `/g/<mots>.html`
  (`Allow: /g/`, `Allow: /showroom/`).

## Risques — à lire

- Les conditions d'utilisation d'Amazon, SHEIN et Alibaba **interdisent la collecte automatisée**.
  Ce module est acceptable pour **votre usage personnel, sur votre propre PC, à très faible volume**
  (quelques pages par jour, comme vous navigueriez). Ce n'est **pas** une base pour un service public
  ou multi-utilisateurs : pour cela, passez par les programmes officiels (Amazon Creators/PA-API,
  affiliation SHEIN, API Alibaba) ou des fournisseurs de données sous licence.
- **Cela cassera** quand les pages changeront (balisage Amazon, JSON `gbRawData` de SHEIN,
  `_PAGE_DATA_` d'Alibaba). Les tests hors ligne le signalent pour les échantillons enregistrés, pas
  pour la page du jour.
- Les boutiques détectent un navigateur automatisé (`navigator.webdriver` vrai, Chromium sans
  fenêtre) et peuvent demander une vérification à tout moment, ou pendant longtemps pour une même
  connexion. On ne contourne pas : on s'arrête.
- Prix : ceux affichés pour **votre localisation** (l'adresse de livraison détectée par l'IP peut être
  hors de France) ; la livraison n'est pas comptée dans le prix (texte gardé dans `extra["livraison"]`
  pour Amazon, qui dépend de l'adresse détectée).

## Dépannage

| Symptôme | Cause / remède |
|----------|----------------|
| « vérification demandée par Amazon … (page « toutes nos excuses ») » | Profil neuf ou jeton expiré. Relancez l'app avec `NAVIGATEUR_VISIBLE=1`, faites une recherche, validez vous-même ce qu'Amazon demande (ou revenez à l'accueil puis cherchez), puis revenez au mode sans fenêtre : le profil garde la validation. |
| « vérification demandée par SHEIN (page de risque SHEIN) » | SHEIN demande un captcha pour la recherche. Mode visible, résolvez-le vous-même ; sinon la source reste en pause 30 min. |
| « vérification demandée par Alibaba (Captcha Interception) » | Alibaba a signalé « trafic inhabituel » pour votre réseau. Mode visible et curseur à faire vous-même, ou attendez (souvent quelques heures). |
| « … pause encore N min » | Une vérification a eu lieu il y a moins de 30 min : la boutique n'est pas sollicitée. |
| « Chromium ne démarre pas … Profil déjà ouvert » | Un autre programme (deuxième instance de l'app, script de test) utilise le profil. Fermez-le. |
| « Playwright absent » | `pip install playwright` puis `python -m playwright install chromium`. |
| 0 produit sans erreur | La page a changé : enregistrez-la et comparez avec `tests/echantillons/nav_*.html`. |
| Couper tout | `NAVIGATEUR_SOURCES=aucune`. |
