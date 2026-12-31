# Le score « rapport qualité/prix »

## Pour les utilisateurs

Chaque produit reçoit une note de **0 à 100** : 100 est la meilleure affaire *de votre recherche*
(ce n'est pas une note absolue). Sous chaque produit, on affiche :

- **les raisons** (en vert) : pourquoi il est bien placé (moins cher que le prix habituel,
  bien noté par beaucoup d'acheteurs, livraison gratuite ou rapide, vendeur fiable, même article
  trouvé ailleurs…) ;
- **les alertes** (en orange) : ce qui doit vous faire vérifier avant d'acheter.

Ce que nous prenons en compte :

1. **Le prix total livré**, converti en euros (ou en yuans si vous avez choisi l'affichage en ¥).
   Quand la boutique ne donne pas les frais de
   livraison, nous ajoutons une estimation (environ 10 % du prix, entre 1,50 € et 9 €)
   pour ne pas avantager les offres qui cachent ce coût. Le prix affiché reste le vrai prix connu.
2. **La qualité** : la note des acheteurs, *pondérée par le nombre d'avis*. Un 5/5 sur 3 avis
   ne vaut pas un 4,7/5 sur 5 000 avis. Nous tenons aussi compte des habitudes de chaque boutique :
   sur AliExpress, Temu ou SHEIN presque tout est noté 4,7 ou plus ; un 4,6 y est donc moyen,
   alors qu'il est très bon sur Amazon. Sur eBay, le pourcentage affiché concerne le vendeur,
   pas le produit : nous le comptons comme fiabilité du vendeur. Sur Alibaba, la note est celle
   du **fournisseur**, pas du produit : elle compte comme fiabilité. Sur AliExpress, on ne connaît
   que le pourcentage d'avis positifs, sans le nombre d'avis : on l'estime d'après les ventes, et
   on tient compte du fait qu'un « 96 % positifs » paraît meilleur qu'une vraie moyenne en étoiles.
3. **Le prix comparé aux autres offres** : moins cher que le prix médian = bonus, plus cher = malus.
   Le « prix barré » n'est jamais pris en compte (les fausses remises sont fréquentes).
4. **Les pièges courants**, signalés en alerte et pénalisés :
   - accessoire (coque, câble, housse…) alors que vous cherchez l'appareil ;
   - produit peut-être hors sujet ;
   - prix anormalement bas (moins du quart du prix médian) : souvent un accessoire, une pièce ou
     une annonce d'appât — gardé dans la liste, mais signalé ;
   - prix « à partir de » : le prix affiché est celui de la variante la moins chère ;
   - **vente en gros** (Alibaba) : commande minimale de plusieurs unités ; nous affichons le
     montant minimum à payer. Si votre recherche contient « gros », « lot », « wholesale »…,
     ce n'est plus une alerte ;
   - note parfaite sur très peu d'avis, ou plus d'avis que de ventes ;
   - livraison lente (plus de 25 jours) ou frais inconnus ;
   - article d'occasion ou reconditionné (eBay).

Pour Google Shopping, la boutique réelle (Jumia, Cdiscount…) est indiquée : « vendu par … ».

## Pour les développeurs

Code : `comparateur/score.py`. API publique : `noter(requete, produits)` et
`note_bayesienne(note, nb_avis, centre=None)`.

### Formule

```
score_brut = qualite x facteur_prix x Π multiplicateurs
score      = 100 x score_brut / max(score_brut de la recherche)
```

**Prix effectif** = prix + livraison, convertis par `devises.vers_affichage` (EUR par défaut, CNY
possible) ; + `livraison_estimee(prix)` si `frais_livraison is None` (stockée dans
`extra["livraison_estimee"]`, bornes en euros via `devises.depuis_eur`). `prix_total` n'inclut pas
l'estimation. Tous les montants des textes passent par `devises.formater` (« 12,50 € », « ¥89 »).

**Médiane** calculée sur les offres *comparables* : pertinence >= 0,5, pas accessoire, pas de MOQ > 1
(sauf recherche de gros), pas `extra["prix_min_variante"]`. Repli progressif si l'ensemble est vide.

**facteur_prix** = `clamp((médiane / prix_effectif) ^ 0,6, 0,3, 2,5)` ; plafonné à 1,2 pour une offre
de gros sur une recherche de détail.

**qualite** (0–1) = `0,7 q_note + 0,15 q_ventes + 0,15 q_vendeur`

- `centre` = niveau habituel des notes de la boutique : a priori `CENTRES_SOURCE` (AliExpress 4,65,
  Temu/SHEIN/Alibaba 4,7, Amazon 4,35, Taobao/JD 4,7, Pinduoduo 4,6, marchands français en flux
  d'affiliation `flux` 4,35, inconnu 4,3 ; la clé est cherchée dans le nom de la source), mélangé à la médiane des notes observées dans
  les résultats (produits >= 10 avis, au moins 4) : `(5 x a_priori + n x médiane) / (5 + n)`.
  Pourquoi les deux : la médiane seule est instable sur une petite recherche, l'a priori seul ne
  s'adapte pas à une catégorie (les câbles sont mieux notés que l'électronique, par exemple).
- `note_bayesienne = (25 x (centre - 0,4) + n x note) / (25 + n)` ; sans avis : `centre - 0,7`.
  25 avis fictifs : 5/5 sur 3 avis -> ~4,3 sur AliExpress, sous un 4,7 sur 5 000 avis. L'a priori
  est placé sous le centre pour que l'absence de preuves ne soit pas « dans la moyenne ».
- `q_note = clamp((note_bayesienne - (centre - 1)) / 1,4)` : centre - 1 -> 0, centre + 0,4 -> 1.
- `q_ventes = min(1, log10(1 + ventes) / 5)` ; `q_vendeur = note_vendeur` (0,5 si inconnue).
- Note vendeur au lieu de note produit : source dans `SOURCES_NOTE_VENDEUR` (eBay),
  `extra["note_type"] == "vendeur"`, `extra["note_de"] in ("fournisseur", "vendeur")` (Alibaba),
  ou `note > 5` (pourcentage) -> utilisée comme `note_vendeur` si celle-ci manque ; raison
  « fournisseur noté X/5 sur N avis » et alerte « pas d'avis sur ce produit ».
- Note sans nombre d'avis (AliExpress : `extra["taux_avis_positifs"]`, `nb_avis=None`) : nombre
  d'avis estimé = `min(nb_ventes, 500) x 0,3` (au plus 150 avis fictifs, 0 sans ventes = pas de note).
  Pour les notes issues d'un % positif, le centre de la boutique est relevé de 0,15
  (`DECALAGE_TAUX`) et calculé à part (clé `aliexpress:taux`).
- JD : vrai nombre d'avis + `extra["taux_avis_positifs"]` (si `note` manque, le % est converti :
  97 % -> 4,85). Taobao / Pinduoduo : souvent seulement des ventes -> pas de note, `q_ventes` joue.
- `extra["note_lissee"]` = note bayésienne utilisée par le score (utile pour un tri « par note »,
  car `note_bayesienne(p.note, p.nb_avis)` seul ignore les notes AliExpress sans nb_avis).
- `extra["boutique"]` (agrégateurs) -> raison « vendu par … » ; repris dans `autres_offres`.

**Multiplicateurs**

| Cas | Valeur |
|---|---|
| pertinence < 0,5 | x 0,5 |
| accessoire (`est_accessoire`) | x 0,35 |
| `extra["prix_min_variante"]` | x 0,85 |
| prix effectif < 0,25 x médiane | x 0,6 (`extra["prix_suspect"] = True`) |
| MOQ > 1, recherche de détail | x 1 / (1 + log10(MOQ)) (2 -> 0,77 ; 10 -> 0,5 ; 100 -> 0,33) |
| note >= 4,95 et < 20 avis | x 0,92 |
| `extra["occasion"]` (eBay) | x 0,9 |
| délai <= 7 j / 8–15 j / > 15 j / inconnu | x 1,03 / 1,0 / 1 - 0,004 x (j - 15), min 0,90 / x 0,98 |

### Pertinence

`mots()` : minuscules, sans accents, singulier simple (s/x/aux, avec liste d'invariables),
nombres collés à leur unité et unités unifiées (`64 Go` -> `64gb`, `10 000 mAh` -> `10000mah`).
Un mot de la requête correspond à un jeton identique, ou à une racine commune de 5 lettres ;
les jetons numériques doivent être identiques (`128gb` ≠ `1280gb`).
`pertinence` = part des mots de la requête trouvés dans le titre.

`est_accessoire(requete, titre)` : la requête ne contient aucun mot d'accessoire, et le titre
commence par un mot d'accessoire (« Coque iPhone 15 ») ou en contient un avant « pour / for /
compatible », suivi d'un mot de la requête (« Silicone Case for iPhone 15 »). « Écouteurs avec étui
de charge » n'est pas un accessoire.

### Dédoublonnage (`comparateur/dedoublonnage.py`)

`regrouper(produits)` après `noter` : deux offres sont fusionnées si Jaccard des jetons
(sans mots publicitaires) >= 0,6, jetons numériques identiques, prix dans un rapport <= 1,6,
même statut accessoire et même MOQ. L'offre au meilleur score reste ; les autres vont dans
`extra["autres_offres"]` (`source`, `prix_total`, `url`, `titre`, `score`, `boutique`) et une raison
« même article trouvé dans N autre(s) offre(s) » est ajoutée.

### Tests

```
python -m unittest comparateur.tests.test_score comparateur.tests.test_dedoublonnage -v
```
