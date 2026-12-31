# Photos produit : `images_url.py` et le proxy `/img`

## Pourquoi

Les photos viennent des CDN des boutiques (alicdn, aliexpress-media, 360buyimg, pddpic, ltwebstatic,
kwcdn, media-amazon, ebayimg, encrypted-tbn…). Trois choses peuvent empêcher la photo de s'afficher :

1. **URL sans protocole** (`//img.alicdn.com/...`) ou en `http://` : contenu mixte bloqué par le navigateur.
2. **Vignettes minuscules** (50×50, 140 px, `._SL160_`) : la photo est floue sur la carte.
3. **Contrôle du Referer** : certains CDN refusent une image affichée depuis un autre site.

## `images_url.py` (aucune requête réseau)

- `ameliorer(url, source)` : `//x` → `https://x` ; `http` → `https` sur les CDN connus ; agrandit les vignettes :
  - alicdn / aliexpress-media : `_220x220.jpg` → `_480x480.jpg`. Le CDN n'accepte qu'une liste de tailles.
    Test du 30/12/2026 : 220, 350, 480 et 640 sont redimensionnées, mais **400×400 renvoie l'original**
    (1200 px, environ 1 Mo) sur AliExpress. On vise donc 480.
  - eBay : `s-l140` / `s-l225` → `s-l500`.
  - Amazon : `._SL160_`, `._AC_US40_`… → `._AC_SL500_`.
  - JD : `/n7/` (et n2 à n9) → `/n1/` ; `s200x200_jfs` → `s400x400_jfs`.
  - SHEIN : `_thumbnail_220x293` → `_thumbnail_405x552`.
  - Google (encrypted-tbn) : l'URL est signée, on n'y touche pas.
- `via_proxy(url)` : renvoie `/img?u=…` pour les hôtes qui contrôlent le Referer (par défaut 360buyimg,
  pddpic, yangkeduo, kwcdn ; la variable `IMAGES_HOTES_PROXY` remplace cette liste), et pour toute URL restée
  en `http://` sur un hôte autorisé. Pour les autres hôtes, l'URL est renvoyée inchangée : le navigateur va
  directement au CDN, ce qui est le plus rapide.
- `pour_affichage(url, source)` = `via_proxy(ameliorer(url, source))`.

## Le proxy `GET /img?u=<url>&w=<largeur>`

Il récupère l'image avec un User-Agent de navigateur ordinaire et le Referer de la boutique où elle
s'affiche normalement. Par exemple `https://item.jd.com/` pour 360buyimg, ou `https://www.aliexpress.com/`
pour ae01.alicdn.com. Il n'envoie que des en-têtes standard et ne contourne aucun contrôle d'accès ni
système anti-robot.

### Mesures de sécurité (surface SSRF)

- Seuls `http` et `https` sont acceptés, sur les ports 80 et 443. Les identifiants dans l'URL et les adresses IP littérales sont refusés.
- **Liste blanche** de domaines de CDN d'images (`HOTES_AUTORISES`). La variable `IMAGES_HOTES_SUPPLEMENTAIRES`
  (domaines séparés par des virgules) permet d'en ajouter.
- **Résolution DNS vérifiée** : on refuse la requête si *une seule* des adresses obtenues est privée, de
  bouclage, link-local, réservée, multicast, non spécifiée ou partagée (100.64/10). Les IPv6 qui contiennent
  une IPv4 sont vérifiées sur leur IPv4. La connexion se fait **sur l'adresse vérifiée elle-même** (SNI et
  certificat vérifiés sur le nom d'hôte). Il n'y a pas de seconde résolution, donc pas de DNS rebinding.
- **Redirections** : 3 au plus, suivies à la main, et chacune repasse tous les contrôles (liste blanche + DNS).
- **Délai de 6 s** pour l'ensemble des redirections et du téléchargement.
- **5 Mo maximum**, contrôlés sur `Content-Length` puis pendant la lecture.
- **Type** : l'en-tête doit être `image/*`, le SVG est refusé, et les premiers octets doivent correspondre
  à un format d'image connu (JPEG, PNG, GIF, WebP, AVIF/HEIC, BMP, ICO). Une page HTML annoncée comme
  `image/jpeg` est donc refusée.
- Aucun cookie ni identifiant n'est transmis. La réponse porte `X-Content-Type-Options: nosniff`,
  `Content-Security-Policy: default-src 'none'; sandbox` et `Cross-Origin-Resource-Policy: same-origin`.

### Cache

- Les images sont stockées sur disque dans `comparateur/donnees/images_cache/` (la variable `IMAGES_CACHE_DIR` change ce dossier).
  La clé est `sha256(url|largeur)`, rangée dans un sous-dossier nommé d'après ses 2 premiers caractères.
- Les images sont gardées **7 jours** et renvoyées avec `Cache-Control: public, max-age=604800`.
- Le cache est plafonné à **500 Mo** (variable `IMAGES_CACHE_MO`). Au-delà, les plus anciennes sont supprimées jusqu'à 90 % du plafond.
- Les échecs (404, délai dépassé…) sont mémorisés 5 minutes en mémoire, pour ne pas solliciter sans cesse un CDN qui refuse.

### Redimensionnement

Le paramètre `w` est arrondi à 100, 200, 300, 400, 600 ou 800. Si Pillow est installé (rien n'est ajouté aux
dépendances), les images JPEG, PNG et WebP plus larges sont réduites. On garde l'original si la version
réduite n'est pas plus légère, ou si l'image dépasse 40 mégapixels. Sans Pillow, l'image est servie telle quelle.

## Limites

- Le proxy fait passer la bande passante par le serveur. C'est pour cela qu'on ne l'utilise que pour les
  hôtes qui en ont besoin, et que le cache évite de télécharger deux fois la même image.
- Un CDN peut refuser quand même (par exemple une URL expirée ou signée). La carte affiche alors la vignette de secours.
- Le Referer envoyé reste celui de la boutique publique. Si un CDN exige davantage (jeton, cookie de
  session), la photo n'est pas récupérable et on ne force pas.
- Les CDN renvoient souvent du WebP ou de l'AVIF, selon l'en-tête `Accept`. Tous les navigateurs récents les lisent.
- La liste des tailles acceptées par alicdn n'est pas documentée publiquement. Elle a été vérifiée à la main et peut changer.
