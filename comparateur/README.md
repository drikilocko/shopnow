# Comparateur — MVP

Une recherche, toutes les boutiques, classées par **rapport qualité/prix**. Marchés : **France (€)** et
**Chine (¥)**. Tout est **gratuit** : API officielles et programmes d'affiliation gratuits, flux produits
gratuits, et quelques offres « quota gratuit » que l'app coupe d'elle-même avant le quota.

```bash
python -m comparateur          # puis ouvrir http://127.0.0.1:5050
```
Sans aucune clé, l'app tourne en **mode démo** (données fictives, clairement marquées).
Pour brancher de vraies boutiques : copier `comparateur/.env.example` en `comparateur/.env` et remplir.

## Sources

| Source | Marché | Accès | Coût | Docs |
|---|---|---|---|---|
| Boutiques françaises (Cdiscount, Fnac, Darty, Rakuten…) | FR | flux d'affiliation Awin / Effiliation, index local | gratuit, illimité, instantané | [flux](docs/sources/flux.md) |
| eBay | FR | Browse API officielle | gratuit (~5 000/jour) | [ebay](docs/sources/ebay.md) |
| AliExpress | FR | API affiliation officielle | gratuit | [aliexpress](docs/sources/aliexpress.md) |
| Amazon | FR | Creators API (affiliation) | gratuit, après les 1res ventes | [amazon](docs/sources/amazon.md) |
| Google Shopping (SHEIN, Temu, Cdiscount… en un appel) | FR | SerpApi | quota gratuit 250/mois | [google_shopping](docs/sources/google_shopping.md) |
| Real-Time Product Search | FR | OpenWeb Ninja | quota gratuit | [produits_temps_reel](docs/sources/produits_temps_reel.md) |
| SHEIN | FR | SearchApi.io | 100 recherches offertes | [shein](docs/sources/shein.md) |
| Alibaba.com (gros, MOQ) | FR | SearchApi.io | 100 recherches offertes (partagées) | [alibaba](docs/sources/alibaba.md) |
| Temu | FR | Apify | 5 $ de crédit offert/mois | [temu](docs/sources/temu.md) |
| Taobao / Tmall | CN | 淘宝联盟 API officielle | gratuit, compte chinois | [taobao](docs/sources/taobao.md) |
| JD.com | CN | 京东联盟 API officielle | gratuit, compte chinois | [jd](docs/sources/jd.md) |
| Pinduoduo | CN | 多多进宝 API officielle | gratuit, compte chinois | [pinduoduo](docs/sources/pinduoduo.md) |

Synthèse de toutes les façons d'obtenir des données produits : [docs/strategie_acces.md](docs/strategie_acces.md).

## Ce qui rend la recherche rapide
- Toutes les sources sont interrogées **en parallèle** ; la page affiche ce qui est prêt après
  ~2,5 s et **complète au fil de l'eau** les sources plus lentes (sans relancer d'appel).
- **Cache disque** (6 h) : une recherche déjà faite revient instantanément et ne consomme aucun quota.
- **Index local** des flux produits français : réponse en quelques millisecondes, toujours disponible.

## Ce qui garantit la gratuité
- `cout = "payant"` : jamais appelée (sauf `COMPARATEUR_AUTORISER_PAYANT=1`).
- `cout = "quota_gratuit"` : compteur sur disque ; la source se met « en pause » avant le quota
  (comptes partagés regroupés : SearchApi pour Alibaba + SHEIN, Apify pour Temu + SHEIN).
- Testé : `comparateur/tests/test_recherche.py`.

## Le score qualité/prix
Note bayésienne (5/5 sur 3 avis ne bat pas 4,7 sur 5 000), calibrée par boutique, ventes, fiabilité
vendeur, prix total livraison comprise face au prix médian, détection d'accessoires, de prix suspects,
de commandes minimales, d'occasion ; doublons entre boutiques regroupés (« aussi vendu ailleurs »).
Chaque produit affiche ses **raisons** et ses **alertes**. Détails : [docs/score.md](docs/score.md).

## Chine
Les recherches en français sont traduites en chinois pour Taobao, JD et Pinduoduo (glossaire intégré ;
traducteur en ligne gratuit en option : `COMPARATEUR_TRADUCTION_EN_LIGNE=1`). Les prix chinois
s'entendent livrés en Chine : pour la France, il faut un transitaire (non inclus).

## Mise en ligne
`COMPARATEUR_MODE=production COMPARATEUR_SECRET=... waitress-serve --listen=0.0.0.0:$PORT comparateur.wsgi:app`
— sources navigateur/extension et démo coupées, en-têtes de sécurité, limitation de débit, `/sante`.
Déploiement gratuit (Render, Fly.io, Koyeb) et check-list légale : [docs/production.md](docs/production.md).

## Tests
```bash
python -m unittest discover -s comparateur/tests -t .
```
Chaque source est testée hors ligne sur un échantillon de réponse à la structure documentée.
**Aucune source n'a encore été appelée en réel** : il faut d'abord obtenir les clés (gratuites).
