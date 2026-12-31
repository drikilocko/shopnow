# Comparateur — compagnon (extension Chrome / Edge)

L'extension ajoute au comparateur les produits **Amazon.fr, SHEIN, Alibaba.com, AliExpress et Temu**,
gratuitement, depuis **votre propre navigateur** : quand vous regardez une page de recherche ou une
fiche produit de l'une de ces boutiques, elle lit les produits affichés à l'écran et les envoie au
comparateur qui tourne sur votre ordinateur (`http://127.0.0.1:5050`). Même principe que les
extensions de comparaison de prix connues : rien n'est récupéré « dans le dos » des boutiques, on lit
ce que votre navigateur affiche déjà.

## Installation (2 minutes)

1. Lancez le comparateur : `python -m comparateur` (ou `Comparateur.bat`), puis ouvrez
   http://127.0.0.1:5050.
2. Chrome : ouvrez `chrome://extensions` — Edge : `edge://extensions`.
3. Activez le **Mode développeur** (interrupteur en haut à droite, ou à gauche dans Edge).
4. Cliquez **« Charger l'extension non empaquetée »** et choisissez le dossier
   `comparateur/extension` (celui qui contient `manifest.json`).
5. Épinglez l'icône « Comparateur — compagnon » (pièce de puzzle → épingle).

## Association avec le comparateur (jeton)

Le comparateur crée au premier démarrage un jeton secret (`comparateur/donnees/jeton_extension.txt`)
et l'affiche **en bas de sa page**. Deux façons de le donner à l'extension :

- sur la page du comparateur, bouton **« Associer l'extension »** (apparaît quand l'extension est
  détectée) ;
- ou copiez le jeton (bouton « Copier »), ouvrez la fenêtre de l'extension, collez-le dans
  « Association » puis **Enregistrer le jeton**.

La fenêtre de l'extension affiche alors « Connecté au comparateur local ».

## Utilisation

1. Dans la fenêtre de l'extension, **cochez les boutiques** à lire (toutes décochées au départ : sans
   case cochée, rien n'est lu). Option : « Ignorer les produits sponsorisés ».
2. Naviguez normalement : chaque page de recherche (ou fiche produit) d'une boutique cochée envoie ses
   produits au comparateur. La recherche du comparateur pour les mêmes mots les affiche aussitôt
   (sources « Amazon.fr (votre navigateur) », « SHEIN (votre navigateur) », etc.).
3. Sur une page de recherche d'une boutique, le bouton **« Comparer : <votre recherche> »** de la
   fenêtre de l'extension ouvre le comparateur sur cette recherche.
4. Sur la page du comparateur, **« Chercher partout (votre navigateur) »** : à votre demande,
   l'extension ouvre en arrière-plan **un onglet de recherche par boutique cochée** (jamais deux pour
   la même boutique et la même recherche en 10 minutes), lit les produits affichés, referme l'onglet,
   et le comparateur se met à jour. Aucune autre automatisation : pas de clic, pas de défilement, pas
   de résolution de captcha. Si une boutique affiche une **page de vérification**, l'onglet reste
   ouvert : répondez-y vous-même, puis relancez la recherche. Un onglet sans produit lu est refermé au
   bout de 45 secondes.

## Ce qui est lu — et ce qui ne l'est jamais

Lu, uniquement sur les pages de **recherche** et les **fiches produit** des boutiques cochées :
identifiant du produit, titre, prix, devise, prix barré, note, nombre d'avis, nombre de ventes,
vendeur, photo (seulement si elle est sur le CDN de la boutique), lien du produit, quantité minimale
(Alibaba), mention « sponsorisé ». La requête est celle de l'adresse de la page (`?k=…`,
`/pdsearch/…`, `SearchText=…`, `search_key=…`).

| Boutique   | Pages lues | Où sont lus les produits |
|------------|------------|--------------------------|
| Amazon.fr  | `/s?k=…`, `/dp/…`, `/gp/product/…` | cartes de résultats affichées ; titre, prix, note de la fiche |
| SHEIN      | `/pdsearch/…`, `…-p-<id>.html` | données produits intégrées à la page + cartes affichées |
| AliExpress | `/w/wholesale-…`, `/item/<id>.html` | données intégrées (`_init_data_`) + cartes affichées |
| Alibaba    | `/trade/search?SearchText=…`, `/showroom/…`, `/product-detail/…` | liste d'offres intégrée à la page |
| Temu       | `/fr/search_result.html?search_key=…`, `…-g-<id>.html` | données intégrées (`rawData`) |

**Jamais lus** : votre compte, vos commandes, votre panier, vos adresses, vos cookies, vos mots de
passe, les pages de paiement, l'historique. Ces pages sont exclues dès le manifeste et le script
vérifie le type de page avant toute lecture. Les données ne partent **que** vers le comparateur sur
votre ordinateur (127.0.0.1), qui exige le jeton ; aucun serveur extérieur, aucune statistique, aucun
code téléchargé. Permissions demandées : `storage` (vos réglages), `alarms` (refermer les onglets de
« Chercher partout »), et l'accès aux seuls sites ci-dessus + 127.0.0.1:5050.

Côté comparateur, chaque envoi est contrôlé (`comparateur/collecte.py`) : 200 produits et 1 Mo au
plus, textes tronqués, nombres bornés, liens en https sur le domaine de la boutique, photos en https
sur son CDN (sinon la photo est retirée), puis le contrôle photo habituel s'applique.

## À savoir (honnêtement)

- L'extension ne voit que **ce que votre navigateur affiche** : pas de page ouverte, pas de produit.
  Les produits collectés restent en cache 6 heures (comme les autres sources) pour cette recherche.
- Les boutiques **changent leurs pages** sans prévenir : un jour, une boutique peut ne plus être lue
  (0 produit) jusqu'à la mise à jour de `parseurs.js`. Les tests (`node comparateur/extension/tests/run.js`)
  vérifient la lecture sur des pages d'exemple enregistrées.
- Prix affichés pour **votre** compte et **votre** pays de livraison (ceux que vous voyez).
- Firefox : le serveur accepte aussi les origines `moz-extension://`, mais l'extension est testée pour
  Chrome / Edge.
