# Stratégie d'accès aux données produits — synthèse

Objectif : quand l'utilisateur tape « écouteurs bluetooth », afficher en quelques secondes les produits
d'Alibaba, AliExpress, Shein, Temu, Amazon, eBay, Jumia... classés par rapport qualité/prix, en XAF.
Règle : **uniquement des accès licenciés** (API officielles, affiliation, fournisseurs de données payés,
accords écrits). Pas de scraping maison depuis nos serveurs.

## Les 7 voies possibles

| # | Voie | Exemples | Couverture | Coût | Risque juridique | Effort |
|---|---|---|---|---|---|---|
| 1 | **API officielles marchands / affiliés** | AliExpress Affiliate API, eBay Browse API, Amazon PA-API 5 (Creators API), Alibaba.com Open Platform, Jumia KOL | 1 boutique par API, données fiables + lien affilié | Gratuit (on touche même une commission) | Faible | Moyen : 1 inscription + validation par boutique |
| 2 | **Réseaux d'affiliation + flux produits** | Awin, CJ, Rakuten, Admitad (Shein, Temu, AliExpress, Banggood), Impact | Des centaines de marchands, flux CSV/XML quotidiens | Gratuit | Faible | Moyen : approbation de chaque programme, import nocturne |
| 3 | **Agrégateurs SERP (Google Shopping)** | SerpApi, SearchApi, OpenWeb Ninja Real-Time Product Search | Des milliers de boutiques en 1 appel, notes + avis | Gratuit 100 à 250 req/mois, puis ~50 à 150 $/mois | Faible pour nous (le fournisseur assume la collecte, à vérifier dans ses CGU) | Faible : 1 clé |
| 4 | **API de données produits par plateforme** | Apify actors (Temu, Shein), RapidAPI (AliExpress DataHub, Shein, Amazon), OpenWeb Ninja Real-Time E-commerce (Amazon, AliExpress, Walmart, eBay) | Boutiques sans API officielle (Shein, Temu) | Paiement à l'usage, 0,5 à 5 $ / 1 000 résultats | Moyen : zone grise selon les CGU de la boutique source | Faible |
| 5 | **Partenariats de données** | Accord direct avec Jumia, Glotelho, vendeurs Alibaba ; accès « marketplace partner » | Ciblé Afrique / Cameroun | Négociation, parfois gratuit contre trafic | Très faible (contrat) | Élevé (commercial) |
| 6 | **Extension navigateur côté utilisateur** | L'extension lit la page que l'utilisateur consulte lui-même (comme Honey, Keepa) et l'envoie au comparateur | Toutes les boutiques visitées, prix réels du compte utilisateur | Gratuit | Faible à moyen : consentement explicite, pas de collecte massive, revue Chrome Web Store | Élevé (dev + publication) |
| 7 | **Flux CSV manuels des commerçants** | Le marchand local dépose un CSV/Google Sheet (titre, prix XAF, stock, photo) | Boutiques camerounaises, vendeurs WhatsApp/Facebook | Gratuit | Nul (le marchand fournit ses données) | Faible côté tech, effort commercial |

## Points forts / faibles

1. **API officielles** — + données propres, liens affiliés = revenu ; − validation parfois longue (Amazon exige
   des ventes, Alibaba un compte entreprise), quotas, une intégration par boutique.
2. **Affiliation + flux** — + couvre Shein/Temu légalement, gratuit, rémunéré ; − flux pas en temps réel
   (24 h), il faut une base locale + recherche plein texte (SQLite FTS suffit au début).
3. **Agrégateurs SERP** — + démarrage immédiat, multi-boutiques, notes et avis inclus ; − Google Shopping
   absent au Cameroun (chercher en `fr`/`us` puis convertir), coût par requête, peu d'AliExpress/Shein.
4. **API par plateforme** — + seul moyen rapide pour Shein/Temu en temps réel ; − dépendance à un tiers
   qui peut casser, CGU de la boutique source à surveiller : à utiliser en complément, jamais seul.
5. **Partenariats** — + données locales en XAF, livraison réelle au Cameroun ; − lent à obtenir.
6. **Extension navigateur** — + aucune limite d'API, prix exacts vus par l'utilisateur ; − ne sert que pour
   ce que l'utilisateur ouvre (pas de recherche globale), maintenance des sélecteurs, données personnelles (RGPD / loi camerounaise 2024 sur les données).
7. **CSV marchands** — + différenciation locale forte ; − qualité variable, mise à jour manuelle.

## Ordre de déploiement recommandé

**MVP (semaines 1 à 2) — prouver la valeur, coût ≈ 0 €**
- Agrégateurs SERP : `google_shopping` (SerpApi) + `produits_temps_reel` (OpenWeb Ninja) en secours,
  pays `fr` et `us`, plans gratuits, cache 12 h par (requête, pays).
- AliExpress Affiliate API (gratuite, ouverte vite) + eBay Browse API.
- Source `demo` gardée pour les démonstrations sans clé.
- Score transparent + conversion XAF + estimation transitaire Douala.

**v0.5 (semaines 3 à 6) — couvrir Shein, Temu, Alibaba**
- Candidater aux programmes d'affiliation Shein, Temu, AliExpress sur Awin/Admitad/CJ ; importer les flux
  chaque nuit dans une base locale.
- En attendant les flux : Apify / RapidAPI pour Shein et Temu, avec plafond de dépense mensuel.
- Alibaba : API SearchApi/OpenWeb Ninja, puis Open Platform officielle dès que le compte entreprise est validé.

**v1 (mois 2 à 4) — ancrage local et revenu**
- Formulaire « commerçant » : dépôt CSV / Google Sheet pour les boutiques camerounaises (prix en XAF, livraison réelle).
- Démarcher 2 ou 3 partenaires (Jumia, transitaires, grossistes Alibaba) pour des données et des tarifs de livraison réels.
- Liens affiliés partout : chaque clic vers une boutique rapporte une commission.
- Amazon PA-API quand le volume de ventes affiliées est atteint.

**v1.5 (plus tard)** — extension navigateur « comparer cette page » : l'utilisateur ouvre un produit Shein,
l'extension montre l'équivalent moins cher ailleurs. Seulement après validation juridique.

## Règles à tenir dès le MVP

- Afficher « prix indicatif, vérifier chez le marchand » + date de mise à jour.
- Toujours renvoyer vers la boutique d'origine (jamais vendre à sa place sans accord).
- Clés uniquement dans `.env` (jamais dans le dépôt), une clé par fournisseur, plafond de dépense activé.
- Cache obligatoire pour tenir dans les quotas ; une source en panne ne bloque pas les autres (déjà le cas
  dans le registre `comparateur/sources`).
