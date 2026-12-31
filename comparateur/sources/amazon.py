"""Amazon, par l'API officielle « Creators API » (programme Partenaires Amazon / Associates).

La Product Advertising API 5.0 (PA-API, signature AWS SigV4, webservices.amazon.fr) est
retirée en 2026 : ses appels renvoient maintenant 403 « Product Advertising API is deprecated.
Please migrate to Creators API ». On implémente donc son successeur :

  1. jeton OAuth 2.0 « client_credentials » (Login with Amazon, valable 3600 s, mis en cache) ;
  2. POST https://creatorsapi.amazon/catalog/v1/searchItems, en-têtes
     « Authorization: Bearer <jeton> » et « x-marketplace: www.amazon.fr ».

Pas de signature SigV4 : l'authentification est un simple jeton Bearer.

L'accès Creators API exige un compte Partenaires accepté AVEC des ventes qualifiées (et il est
coupé après 30 jours sans vente). Pour démarrer sans cet historique, un second fournisseur
sous licence est sélectionnable : AMAZON_FOURNISSEUR=rainforest (Rainforest API, Traject Data).

Limite connue : la Creators API ne fournit NI note client NI nombre d'avis, NI frais de port
(champs « DeliveryInfo » supprimés dans OffersV2). Rainforest les fournit.
Voir comparateur/docs/sources/amazon.md.
"""
from __future__ import annotations

import math
import os
import threading
import time

from comparateur.modele import Produit
from comparateur.sources.base import Source, entier, nombre

API_CREATORS = "https://creatorsapi.amazon/catalog/v1/searchItems"
API_RAINFOREST = "https://api.rainforestapi.com/request"
MARKETPLACE_DEFAUT = "www.amazon.fr"
ARTICLES_PAR_PAGE = 10      # maximum autorisé par searchItems
PAGES_MAX = 3               # 1 requête/s au départ : on reste raisonnable
PAUSE_ENTRE_PAGES = 1.05    # secondes (quota initial : 1 TPS)

# Version de l'identifiant -> point d'émission du jeton.
# 3.x = Login with Amazon (actuel) ; 2.x = Cognito (premiers identifiants, encore acceptés).
JETON_PAR_VERSION = {
    "3.1": "https://api.amazon.com/auth/o2/token",
    "3.2": "https://api.amazon.co.uk/auth/o2/token",
    "3.3": "https://api.amazon.co.jp/auth/o2/token",
    "2.1": "https://creatorsapi.auth.us-east-1.amazoncognito.com/oauth2/token",
    "2.2": "https://creatorsapi.auth.eu-south-2.amazoncognito.com/oauth2/token",
    "2.3": "https://creatorsapi.auth.us-west-2.amazoncognito.com/oauth2/token",
}

# Région de chaque marketplace (sert à choisir la version par défaut : NA=x.1, EU=x.2, FE=x.3)
_REGIONS = {
    "NA": ("amazon.com", "amazon.ca", "amazon.com.mx", "amazon.com.br"),
    "EU": ("amazon.co.uk", "amazon.de", "amazon.fr", "amazon.it", "amazon.es", "amazon.nl",
           "amazon.com.be", "amazon.eg", "amazon.in", "amazon.ie", "amazon.pl", "amazon.sa",
           "amazon.se", "amazon.com.tr", "amazon.ae"),
    "FE": ("amazon.co.jp", "amazon.sg", "amazon.com.au"),
}
_SUFFIXE_REGION = {"NA": "1", "EU": "2", "FE": "3"}

# Ce que l'on demande à searchItems (noms lowerCamelCase de la Creators API)
RESSOURCES = [
    "itemInfo.title",
    "itemInfo.byLineInfo",
    "images.primary.large",
    "images.primary.medium",
    "offersV2.listings.price",
    "offersV2.listings.availability",
    "offersV2.listings.condition",
    "offersV2.listings.merchantInfo",
    "offersV2.listings.isBuyBoxWinner",
    "offersV2.listings.dealDetails",
    "browseNodeInfo.websiteSalesRank",
]

_DEVISE_PAR_DOMAINE = {
    "amazon.fr": "EUR", "amazon.de": "EUR", "amazon.it": "EUR", "amazon.es": "EUR",
    "amazon.nl": "EUR", "amazon.com.be": "EUR", "amazon.ie": "EUR", "amazon.com": "USD",
    "amazon.co.uk": "GBP", "amazon.ca": "CAD", "amazon.co.jp": "JPY", "amazon.ae": "AED",
    "amazon.sa": "SAR", "amazon.eg": "EGP", "amazon.in": "INR", "amazon.com.mx": "MXN",
}


# --------------------------------------------------------------------------- outils

def marketplace(valeur: str | None = None) -> str:
    """'amazon.fr' / 'https://www.amazon.fr/' / None -> 'www.amazon.fr'."""
    v = (valeur or os.environ.get("AMAZON_MARKETPLACE") or MARKETPLACE_DEFAUT).strip().lower()
    v = v.removeprefix("https://").removeprefix("http://").strip("/")
    return v if v.startswith("www.") else "www." + v


def domaine(mp: str) -> str:
    """'www.amazon.fr' -> 'amazon.fr' (format attendu par Rainforest)."""
    return mp.removeprefix("www.")


def version_par_defaut(mp: str) -> str:
    d = domaine(mp)
    for region, domaines in _REGIONS.items():
        if d in domaines:
            return "3." + _SUFFIXE_REGION[region]
    return "3.2"


def _g(d, *chemin):
    """Accès sûr d['a']['b']... ; accepte lowerCamelCase (Creators) et PascalCase (PA-API 5)."""
    for cle in chemin:
        if isinstance(d, list):
            d = d[cle] if isinstance(cle, int) and -len(d) <= cle < len(d) else None
        elif isinstance(d, dict):
            v = d.get(cle)
            if v is None and isinstance(cle, str):
                v = d.get(cle[:1].upper() + cle[1:])
                if v is None:
                    v = d.get(cle.upper())   # "asin" -> "ASIN" (PA-API 5)
            d = v
        else:
            return None
        if d is None:
            return None
    return d


def _argent(m) -> tuple[float | None, str | None]:
    """Objet Money {amount, currency, displayAmount} -> (montant, devise)."""
    if not isinstance(m, dict):
        return None, None
    montant = nombre(_g(m, "amount"))
    if montant is None:
        montant = nombre(_g(m, "displayAmount"))
    devise = _g(m, "currency")
    return montant, (devise.upper() if isinstance(devise, str) and len(devise) == 3 else None)


def _choisir_offre(listings: list) -> dict | None:
    """Offre « Buy Box » si présente, sinon la première offre neuve avec un prix."""
    avec_prix = [o for o in listings if isinstance(o, dict) and _argent(_g(o, "price", "money"))[0]]
    if not avec_prix:
        return None
    for o in avec_prix:
        if _g(o, "isBuyBoxWinner") is True:
            return o
    for o in avec_prix:
        if str(_g(o, "condition", "value") or "New").lower() == "new":
            return o
    return avec_prix[0]


# --------------------------------------------------------------------------- Creators API

def _produit_creators(item: dict, devise_defaut: str) -> Produit | None:
    asin = _g(item, "asin")
    titre = _g(item, "itemInfo", "title", "displayValue")
    offre = _choisir_offre(_g(item, "offersV2", "listings") or [])
    if not asin or not titre or offre is None:
        return None
    prix, devise = _argent(_g(offre, "price", "money"))
    if not prix or prix <= 0:
        return None
    barre, _ = _argent(_g(offre, "price", "savingBasis", "money"))

    image = (_g(item, "images", "primary", "large", "url")
             or _g(item, "images", "primary", "medium", "url")
             or _g(item, "images", "primary", "small", "url"))
    extra = {"asin": asin}
    marque = _g(item, "itemInfo", "byLineInfo", "brand", "displayValue")
    if marque:
        extra["marque"] = marque
    if _g(offre, "price", "savingBasis", "savingBasisType"):
        extra["type_prix_barre"] = _g(offre, "price", "savingBasis", "savingBasisType")
    pct = _g(offre, "price", "savings", "percentage")
    if pct is not None:
        extra["remise_pct"] = pct
    dispo = _g(offre, "availability", "type")
    if dispo:
        extra["disponibilite"] = dispo
    msg = _g(offre, "availability", "message")
    if msg:
        extra["disponibilite_texte"] = msg
    badge = _g(offre, "dealDetails", "badge") or _g(offre, "type")
    if badge:
        extra["offre_speciale"] = badge
    if _g(offre, "condition", "value"):
        extra["etat"] = _g(offre, "condition", "value")
    rang = _g(item, "browseNodeInfo", "websiteSalesRank", "salesRank")
    if rang is not None:
        extra["classement_ventes"] = entier(rang)

    return Produit(
        source="amazon",
        id=str(asin),
        titre=str(titre).strip(),
        prix=prix,
        devise=devise or devise_defaut,
        url=_g(item, "detailPageURL") or f"https://www.amazon.fr/dp/{asin}",
        image=image,
        prix_barre=barre if barre and barre > prix else None,
        frais_livraison=None,       # non exposé par OffersV2
        note=None,                  # non exposé par la Creators API
        nb_avis=None,
        vendeur=_g(offre, "merchantInfo", "name"),
        quantite_min=max(1, entier(_g(offre, "availability", "minOrderQuantity")) or 1),
        extra=extra,
    )


# --------------------------------------------------------------------------- Rainforest API

def _premiere_vente(texte) -> int | None:
    """'1K+ bought in past month' / '50+ achetés au cours du mois dernier' -> 1000 / 50."""
    if not texte:
        return None
    mot = str(texte).strip().split()[0].rstrip("+")
    return entier(mot)


def _produit_rainforest(r: dict, dom: str, tag: str | None, devise_defaut: str) -> Produit | None:
    asin = r.get("asin")
    titre = r.get("title")
    prix_obj = r.get("price") if isinstance(r.get("price"), dict) else None
    prix_liste = [p for p in (r.get("prices") or []) if isinstance(p, dict)]
    if prix_obj is None:
        prix_obj = next((p for p in prix_liste if p.get("is_primary")), None) or \
                   next((p for p in prix_liste if not p.get("is_rrp")), None)
    if not asin or not titre or not prix_obj:
        return None
    prix = nombre(prix_obj.get("value"))
    if prix is None:
        prix = nombre(prix_obj.get("raw"))
    if not prix or prix <= 0:
        return None
    devise = prix_obj.get("currency")
    rrp = next((nombre(p.get("value")) for p in prix_liste if p.get("is_rrp")), None)

    frais = None
    livr = r.get("delivery") if isinstance(r.get("delivery"), dict) else {}
    if isinstance(livr.get("price"), dict):
        frais = nombre(livr["price"].get("value"))
        if livr["price"].get("is_free"):
            frais = 0.0
    tagline = str(livr.get("tagline") or "").lower()
    if frais is None and ("free" in tagline or "gratuit" in tagline):
        frais = 0.0

    url = f"https://www.{dom}/dp/{asin}" + (f"?tag={tag}" if tag else "")
    extra = {"asin": asin}
    for cle_src, cle in (("is_prime", "prime"), ("sponsored", "sponsorise"),
                         ("recent_sales", "ventes_texte"), ("unit_price", "prix_unitaire")):
        if r.get(cle_src) not in (None, ""):
            extra[cle] = r[cle_src]
    if livr.get("tagline"):
        extra["livraison_texte"] = livr["tagline"]

    return Produit(
        source="amazon",
        id=str(asin),
        titre=str(titre).strip(),
        prix=prix,
        devise=(devise.upper() if isinstance(devise, str) and len(devise) == 3 else devise_defaut),
        url=url,
        image=r.get("image"),
        prix_barre=rrp if rrp and rrp > prix else None,
        frais_livraison=frais,
        note=nombre(r.get("rating")),
        nb_avis=entier(r.get("ratings_total")),
        nb_ventes=_premiere_vente(r.get("recent_sales")),
        extra=extra,
    )


# --------------------------------------------------------------------------- conversion

def convertir(donnees: dict, mp: str | None = None, tag: str | None = None) -> list[Produit]:
    """Réponse JSON (Creators API, PA-API 5 ou Rainforest) -> produits, sans doublon d'ASIN."""
    if not isinstance(donnees, dict):
        return []
    mp = marketplace(mp)
    dom = domaine(mp)
    devise_defaut = _DEVISE_PAR_DOMAINE.get(dom, "EUR")
    out, vus = [], set()
    if "search_results" in donnees:
        bruts = [(_produit_rainforest, r) for r in donnees.get("search_results") or []]
        conv = lambda f, r: f(r, dom, tag, devise_defaut)  # noqa: E731
    else:
        bruts = [(_produit_creators, r) for r in _g(donnees, "searchResult", "items") or []]
        conv = lambda f, r: f(r, devise_defaut)  # noqa: E731
    for f, r in bruts:
        if not isinstance(r, dict):
            continue
        try:
            p = conv(f, r)
        except (TypeError, ValueError, AttributeError):
            p = None
        if p is not None and p.id not in vus:
            vus.add(p.id)
            out.append(p)
    return out


# --------------------------------------------------------------------------- source

class _CacheJeton:
    """Jeton OAuth partagé entre les requêtes (valable 3600 s, renouvelé 60 s avant)."""
    verrou = threading.Lock()
    valeurs: dict = {}   # (credential_id, version) -> (jeton, expire_a)


class Amazon(Source):
    nom = "amazon"
    libelle = "Amazon"
    delai = 45
    inscription = "https://partenaires.amazon.fr/"

    _ENV = {
        "creators": ("AMAZON_CREDENTIAL_ID", "AMAZON_CREDENTIAL_SECRET", "AMAZON_PARTNER_TAG"),
        "rainforest": ("RAINFOREST_API_KEY",),
    }

    @staticmethod
    def fournisseur() -> str:
        f = (os.environ.get("AMAZON_FOURNISSEUR") or "creators").strip().lower()
        return f if f in Amazon._ENV else "creators"

    @property
    def variables_env(self) -> tuple:  # dépend du fournisseur choisi
        return self._ENV[self.fournisseur()]

    @property
    def cout(self) -> str:
        """« gratuit » (Creators API officielle, défaut) ou « payant » (Rainforest, opt-in explicite)."""
        return "payant" if self.fournisseur() == "rainforest" else "gratuit"

    # ---- Creators API

    def requete_jeton(self) -> tuple[str, dict]:
        """(url, kwargs requests) pour obtenir un jeton ; séparé pour être testable."""
        cid = os.environ["AMAZON_CREDENTIAL_ID"]
        secret = os.environ["AMAZON_CREDENTIAL_SECRET"]
        version = self.version()
        url = JETON_PAR_VERSION.get(version, JETON_PAR_VERSION["3.2"])
        if version.startswith("2."):
            # Cognito : formulaire + scope « creatorsapi/default »
            return url, {"data": {"grant_type": "client_credentials", "client_id": cid,
                                  "client_secret": secret, "scope": "creatorsapi/default"}}
        return url, {"json": {"grant_type": "client_credentials", "client_id": cid,
                              "client_secret": secret, "scope": "creatorsapi::default"}}

    def version(self) -> str:
        return (os.environ.get("AMAZON_CREDENTIAL_VERSION") or version_par_defaut(marketplace())).strip()

    def jeton(self, horloge=time.time) -> str:
        cle = (os.environ.get("AMAZON_CREDENTIAL_ID"), self.version())
        with _CacheJeton.verrou:
            j = _CacheJeton.valeurs.get(cle)
            if j and j[1] > horloge():
                return j[0]
            url, kw = self.requete_jeton()
            rep = self.post(url, **kw).json()
            jeton = rep["access_token"]
            duree = int(rep.get("expires_in") or 3600)
            _CacheJeton.valeurs[cle] = (jeton, horloge() + max(60, duree - 60))
            return jeton

    def entetes(self, jeton: str, mp: str) -> dict:
        auth = f"Bearer {jeton}"
        if self.version().startswith("2."):
            auth += f", Version {self.version()}"   # exigé par les identifiants 2.x
        return {"Authorization": auth, "Content-Type": "application/json", "x-marketplace": mp}

    def corps(self, requete: str, mp: str, page: int = 1, nb: int = ARTICLES_PAR_PAGE) -> dict:
        return {
            "keywords": requete,
            "searchIndex": "All",
            "itemCount": nb,
            "itemPage": page,
            "partnerTag": os.environ.get("AMAZON_PARTNER_TAG", ""),
            "marketplace": mp,
            "condition": "New",
            "resources": RESSOURCES,
        }

    def _rechercher_creators(self, requete: str, limite: int) -> list[Produit]:
        mp = marketplace()
        pages = max(1, min(PAGES_MAX, math.ceil(limite / ARTICLES_PAR_PAGE)))
        out, vus = [], set()
        for page in range(1, pages + 1):
            if len(out) >= limite:
                break
            if page > 1:
                time.sleep(PAUSE_ENTRE_PAGES)
            r = self.post(API_CREATORS, json=self.corps(requete, mp, page),
                          headers=self.entetes(self.jeton(), mp))
            lot = convertir(r.json(), mp)
            for p in lot:
                if p.id not in vus:
                    vus.add(p.id)
                    out.append(p)
            if len(lot) < ARTICLES_PAR_PAGE // 2:
                break   # plus rien d'utile au-delà
        return out[:limite]

    # ---- Rainforest

    def _rechercher_rainforest(self, requete: str, limite: int) -> list[Produit]:
        mp = marketplace()
        params = {
            "api_key": os.environ["RAINFOREST_API_KEY"],
            "type": "search",
            "amazon_domain": domaine(mp),
            "search_term": requete,
        }
        r = self.get(API_RAINFOREST, params=params, timeout=45)  # Rainforest : 5 à 15 s typiques
        return convertir(r.json(), mp, os.environ.get("AMAZON_PARTNER_TAG") or None)[:limite]

    def rechercher(self, requete: str, limite: int = 20) -> list[Produit]:
        if self.fournisseur() == "rainforest":
            return self._rechercher_rainforest(requete, limite)
        return self._rechercher_creators(requete, limite)
