"""Mutualisation des offres GRATUITES de plusieurs fournisseurs de données sous licence.

Trois sources, chacune essayant ses fournisseurs dans l'ordre et basculant automatiquement sur le
suivant en cas de quota épuisé, de 429 ou de panne :

- shein_pool   (« SHEIN »)        : SearchApi shein_search, Apify (acteur SHEIN), puis Google Shopping
                                    (SerpApi, Serper, SearchApi, ScrapingDog) filtré sur la boutique SHEIN.
- alibaba_pool (« Alibaba.com »)  : SearchApi alibaba_search, Apify (acteur Alibaba), puis Google
                                    Shopping filtré sur Alibaba (rare, dernier recours).
- google_pool  (« Google Shopping (multi-fournisseurs) ») : SerpApi, Serper, SearchApi, ScrapingDog.

Gratuité garantie : chaque fournisseur a son propre compteur (cache.compteur / cache.incrementer),
mensuel ou total selon son offre gratuite. Le crédit est RÉSERVÉ (compteur incrémenté) avant
l'appel, sous verrou : même avec des recherches simultanées, aucun fournisseur n'est appelé au-delà
de son quota gratuit. Un fournisseur n'est utilisé que si sa clé (variable d'environnement) existe.

Ordre : dans chaque groupe (fournisseurs directs, puis Google Shopping), les offres MENSUELLES
renouvelables passent avant les crédits uniques (« à utiliser ou à perdre »), puis par quota restant
décroissant. Les compteurs sont partagés avec les anciennes sources (google_shopping -> "google_shopping",
SearchApi -> "searchapi", Apify -> "apify") : aucune recherche n'est comptée deux fois.

Aucun scraping par notre code : uniquement des API JSON documentées. Voir docs/sources/pool_shopping.md.
"""
from __future__ import annotations

import calendar
import json
import os
import re
import threading
import time
from dataclasses import dataclass
from typing import Callable
from urllib.parse import urlsplit

import requests

from comparateur import cache
from comparateur.modele import Produit
from comparateur.sources import alibaba as _alibaba
from comparateur.sources import google_shopping as _gs
from comparateur.sources import shein as _shein
from comparateur.sources.base import Source, entier, nombre

URL_SERPAPI = "https://serpapi.com/search.json"
URL_SEARCHAPI = "https://www.searchapi.io/api/v1/search"
URL_SERPER = "https://google.serper.dev/shopping"
URL_SCRAPINGDOG = "https://api.scrapingdog.com/google_shopping"
URL_APIFY = "https://api.apify.com/v2/acts/{acteur}/run-sync-get-dataset-items"
ACTEUR_APIFY_ALIBABA = "memo23~alibaba-scraper"
DELAI_SERP = 30
DELAI_APIFY = 120

MESSAGE_EPUISE = "quotas gratuits épuisés ce mois-ci"
_MOTS_QUOTA = ("run out of searches", "out of searches", "quota", "credit", "crédit", "limit reached",
               "monthly limit", "plan limit", "not enough", "exceeded", "upgrade your plan",
               "insufficient", "usage limit")


class QuotaEpuise(RuntimeError):
    """Le fournisseur signale que son offre gratuite est consommée."""


# --------------------------------------------------------------------------- fournisseurs

@dataclass(frozen=True)
class Fournisseur:
    cle: str            # identifiant : "serpapi", "serper"...
    nom: str            # nom affiché : extra["fournisseur_donnees"]
    env: str            # variable d'environnement de la clé
    compteur: str       # clé du compteur dans cache.db (partagée entre moteurs d'un même compte)
    quota: int          # appels gratuits autorisés (marge de sécurité incluse)
    periode: str        # "mois" (renouvelé chaque mois) ou "total" (crédit unique)
    inscription: str

    @property
    def recurrent(self) -> bool:
        return self.periode == "mois"

    def actif(self) -> bool:
        return bool(os.environ.get(self.env))

    def limite(self) -> int:
        """Quota effectif : POOL_QUOTA_<CLE> peut l'abaisser (ou le relever après passage payant)."""
        v = os.environ.get(f"POOL_QUOTA_{self.cle.upper()}")
        try:
            return max(0, int(v)) if v not in (None, "") else self.quota
        except ValueError:
            return self.quota

    def utilise(self) -> int:
        return cache.compteur(self.compteur, total=not self.recurrent)

    def restant(self) -> int:
        return max(0, self.limite() - self.utilise())


SERPAPI = Fournisseur("serpapi", "SerpApi", "SERPAPI_KEY", "google_shopping", 240, "mois",
                      "https://serpapi.com/users/sign_up")
SEARCHAPI = Fournisseur("searchapi", "SearchApi.io", "SEARCHAPI_API_KEY", "searchapi", 95, "total",
                        "https://www.searchapi.io/signup")
SERPER = Fournisseur("serper", "Serper.dev", "SERPER_API_KEY", "serper", 2400, "total",
                     "https://serper.dev/signup")
SCRAPINGDOG = Fournisseur("scrapingdog", "ScrapingDog", "SCRAPINGDOG_API_KEY", "scrapingdog", 9, "total",
                          "https://api.scrapingdog.com/register")
APIFY = Fournisseur("apify", "Apify", "APIFY_TOKEN", "apify", 80, "mois",
                    "https://console.apify.com/sign-up")

FOURNISSEURS = {f.cle: f for f in (SERPAPI, SEARCHAPI, SERPER, SCRAPINGDOG, APIFY)}

# --------------------------------------------------------------------------- réservation des crédits

_verrou = threading.Lock()
_pauses: dict[str, float] = {}      # compteur -> horodatage de fin de pause (épuisé, clé refusée...)


def _fin_du_mois(t: float | None = None) -> float:
    lt = time.localtime(t or time.time())
    dernier = calendar.monthrange(lt.tm_year, lt.tm_mon)[1]
    return time.mktime((lt.tm_year, lt.tm_mon, dernier, 23, 59, 59, 0, 0, -1)) + 1


def en_pause(f: Fournisseur) -> bool:
    fin = _pauses.get(f.compteur)
    return bool(fin and time.time() < fin)


def mettre_en_pause(f: Fournisseur, secondes: float | None = None) -> None:
    """Quota épuisé côté fournisseur : plus d'appel jusqu'au mois suivant (ou `secondes`)."""
    if secondes is None:
        fin = _fin_du_mois() if f.recurrent else time.time() + 30 * 86400
    else:
        fin = time.time() + secondes
    with _verrou:
        _pauses[f.compteur] = max(fin, _pauses.get(f.compteur, 0))


def reserver(f: Fournisseur) -> bool:
    """Réserve un crédit gratuit (compteur +1) s'il en reste. Atomique entre fils."""
    with _verrou:
        if f.utilise() >= f.limite():
            return False
        cache.incrementer(f.compteur)
        return True


def _verifier_reponse(f: Fournisseur, donnees) -> None:
    """Erreur signalée dans un JSON 200 : quota épuisé -> QuotaEpuise ; aucun résultat -> rien."""
    if not isinstance(donnees, dict):
        return
    if any(donnees.get(k) for k in ("shopping", "shopping_results", "organic_results", "items")):
        return
    err = donnees.get("error") or donnees.get("message")
    if not err:
        return
    texte = str(err)
    if "hasn't returned any results" in texte or "no results" in texte.lower():
        return
    if any(m in texte.lower() for m in _MOTS_QUOTA):
        raise QuotaEpuise(f"{f.nom} : {texte}")
    raise RuntimeError(f"{f.nom} : {texte}")


def _http(src: Source, f: Fournisseur, methode: str, url: str, **kw):
    """Appel HTTP + traduction des erreurs (429/402 = quota, 401/403 = clé refusée)."""
    try:
        r = (src.post if methode == "POST" else src.get)(url, **kw)
    except requests.HTTPError as e:
        code = e.response.status_code if e.response is not None else None
        corps = ""
        try:
            corps = e.response.text[:200] if e.response is not None else ""
        except Exception:                                          # pragma: no cover
            pass
        if code in (402, 429):
            raise QuotaEpuise(f"{f.nom} : HTTP {code} {corps}".strip()) from e
        raise
    try:
        donnees = r.json()
    except ValueError as e:
        raise RuntimeError(f"{f.nom} : réponse non JSON") from e
    _verifier_reponse(f, donnees)
    return donnees


# --------------------------------------------------------------------------- adaptateurs (purs)

def _depuis_items_google(items: list[dict], devise: str) -> list[Produit]:
    return _gs.convertir({"shopping_results": items}, devise)


def convertir_serpapi(donnees: dict, devise: str = "EUR") -> list[Produit]:
    """SerpApi engine=google_shopping : format natif de google_shopping.convertir."""
    return _gs.convertir(donnees or {}, devise)


def convertir_searchapi_google(donnees: dict, devise: str = "EUR") -> list[Produit]:
    """SearchApi engine=google_shopping : `seller` au lieu de `source`, lien = `product_link`."""
    items = []
    for x in (donnees or {}).get("shopping_results") or []:
        if not isinstance(x, dict):
            continue
        y = dict(x)
        y.setdefault("source", x.get("seller"))
        if x.get("original_price") and "old_price" not in y:
            y["old_price"] = x["original_price"]
        if x.get("product_token") and not x.get("product_id"):
            y["product_id"] = x["product_token"]
        items.append(y)
    return _depuis_items_google(items, devise)


def convertir_serper(donnees: dict, devise: str = "EUR") -> list[Produit]:
    """Serper.dev /shopping : {"shopping": [{title, source, link, price, delivery, imageUrl,
    rating, ratingCount, offers, productId, position}]}"""
    items = []
    for x in (donnees or {}).get("shopping") or []:
        if not isinstance(x, dict):
            continue
        items.append({
            "title": x.get("title"), "source": x.get("source"), "link": x.get("link"),
            "price": x.get("price"), "delivery": x.get("delivery"), "thumbnail": x.get("imageUrl"),
            "rating": x.get("rating"), "reviews": x.get("ratingCount"),
            "product_id": x.get("productId"),
        })
    return _depuis_items_google(items, devise)


def convertir_scrapingdog(donnees: dict, devise: str = "EUR") -> list[Produit]:
    """ScrapingDog /google_shopping : format proche de SerpApi (old_price_extracted)."""
    items = []
    for x in (donnees or {}).get("shopping_results") or []:
        if not isinstance(x, dict):
            continue
        y = dict(x)
        if x.get("old_price_extracted") is not None:
            y.setdefault("extracted_old_price", x["old_price_extracted"])
        items.append(y)
    return _depuis_items_google(items, devise)


def convertir_shein(donnees, domaine: str = _shein.DOMAINE_DEFAUT) -> list[Produit]:
    """SearchApi shein_search ou jeu de données Apify : réutilise shein.convertir."""
    return _shein.convertir(donnees, domaine)


def convertir_alibaba(donnees) -> list[Produit]:
    """SearchApi alibaba_search : réutilise alibaba.convertir."""
    return _alibaba.convertir(donnees, "alibaba_pool")


def _premier(d: dict, *cles):
    for c in cles:
        v = d.get(c)
        if v not in (None, "", [], {}):
            return v
    return None


def convertir_apify_alibaba(items) -> list[Produit]:
    """Jeu de données d'un acteur Apify Alibaba (ex. memo23/alibaba-scraper : productId, title,
    productUrl, price, priceMinValue, minOrderQuantity, quantityPrices, mainImage, supplierName...)
    -> mis au format SearchApi puis converti par alibaba.convertir (prix au palier de la MOQ)."""
    if isinstance(items, dict):
        items = items.get("items") or items.get("organic_results") or []
    if not isinstance(items, list):
        return []
    organiques = []
    for x in items:
        if not isinstance(x, dict):
            continue
        if "product_id" in x and ("price_tiers" in x or "extracted_price_min" in x):
            organiques.append(x)          # déjà au format SearchApi
            continue
        paliers = []
        for t in x.get("quantityPrices") or x.get("priceTiers") or []:
            if isinstance(t, dict):
                paliers.append({
                    "min_quantity": _premier(t, "minQuantity", "min", "quantity", "min_quantity"),
                    "max_quantity": _premier(t, "maxQuantity", "max", "max_quantity"),
                    "price": _premier(t, "price", "value"),
                })
        images = x.get("images") if isinstance(x.get("images"), list) else []
        moq = _premier(x, "minOrderQuantity", "minOrder", "moq", "minimumOrder")
        organiques.append({
            "product_id": _premier(x, "productId", "id", "product_id", "offerId"),
            "title": _premier(x, "title", "name", "subject"),
            "link": _premier(x, "productUrl", "url", "link"),
            "price": _premier(x, "price", "priceRange"),
            "extracted_price_min": nombre(_premier(x, "priceMinValue", "priceMin", "minPrice")),
            "extracted_price_max": nombre(_premier(x, "priceMaxValue", "priceMax", "maxPrice")),
            "price_tiers": paliers,
            "extracted_minimum_order": entier(moq),
            "minimum_order": str(moq) if moq is not None else None,
            "unit": x.get("unit"),
            "thumbnail": _premier(x, "mainImage", "image", "imageUrl") or (images[0] if images else None),
            "category": x.get("category"),
            "certifications": x.get("certifications"),
            "is_sponsored": x.get("isAd"),
            "supplier": {k: v for k, v in {
                "name": _premier(x, "supplierName", "companyName"),
                "country_code": x.get("supplierCountryCode"),
                "country": x.get("supplierCountry"),
                "years_on_platform": entier(x.get("supplierYears")),
                "is_gold_supplier": x.get("goldSupplier"),
                "is_verified_pro": x.get("verifiedSupplierPro"),
                "has_trade_assurance": x.get("tradeAssurance"),
                "response_rate": x.get("responseRate"),
                "rating": nombre(_premier(x, "productReviewScore", "reviewScore")),
                "reviews": entier(x.get("reviewCount")),
            }.items() if v is not None},
        })
    return _alibaba.convertir({"organic_results": organiques}, "alibaba_pool")


# --------------------------------------------------------------------------- domaines marchands

# Boutique Google Shopping -> domaine (quand le lien renvoie vers google.com).
DOMAINES_BOUTIQUES = {
    "shein": "fr.shein.com", "temu": "temu.com", "aliexpress": "aliexpress.com",
    "alibaba": "alibaba.com", "amazon": "amazon.fr", "cdiscount": "cdiscount.com", "fnac": "fnac.com",
    "darty": "darty.com", "boulanger": "boulanger.com", "e.leclerc": "e.leclerc", "leclerc": "e.leclerc",
    "carrefour": "carrefour.fr", "auchan": "auchan.fr", "rakuten": "fr.shopping.rakuten.com",
    "ebay": "ebay.fr", "zalando": "zalando.fr", "manomano": "manomano.fr", "decathlon": "decathlon.fr",
    "la redoute": "laredoute.fr", "back market": "backmarket.fr", "ikea": "ikea.com",
    "leroy merlin": "leroymerlin.fr", "castorama": "castorama.fr", "kiabi": "kiabi.com",
    "sephora": "sephora.fr", "but": "but.fr", "conforama": "conforama.fr", "lidl": "lidl.fr",
    "vinted": "vinted.fr", "asos": "asos.com", "h&m": "hm.com", "zara": "zara.com",
}


def domaine_marchand(url: str | None, boutique: str | None) -> str | None:
    hote = (urlsplit(url).hostname or "") if url else ""
    hote = hote.lower().removeprefix("www.")
    if hote and not re.search(r"(^|\.)google\.[a-z.]+$", hote):
        return hote
    b = (boutique or "").lower()
    for nom, dom in DOMAINES_BOUTIQUES.items():
        if nom in b:
            return dom
    return None


# --------------------------------------------------------------------------- appels par fournisseur

def _gl() -> str:
    return (os.environ.get("POOL_GL") or os.environ.get("SERPAPI_GL") or "fr").lower()


def _hl() -> str:
    return (os.environ.get("POOL_HL") or os.environ.get("SERPAPI_HL") or "fr").lower()


def _devise() -> str:
    return _gs.DEVISE_PAR_PAYS.get(_gl(), "EUR")


def appel_serpapi(src, requete, limite):
    params = {"engine": "google_shopping", "q": requete, "gl": _gl(), "hl": _hl(),
              "api_key": os.environ[SERPAPI.env]}
    return convertir_serpapi(_http(src, SERPAPI, "GET", URL_SERPAPI, params=params, timeout=DELAI_SERP),
                             _devise())


def appel_searchapi_google(src, requete, limite):
    params = {"engine": "google_shopping", "q": requete, "gl": _gl(), "hl": _hl()}
    d = _http(src, SEARCHAPI, "GET", URL_SEARCHAPI, params=params, timeout=DELAI_SERP,
              headers={"Authorization": f"Bearer {os.environ[SEARCHAPI.env]}"})
    return convertir_searchapi_google(d, _devise())


def appel_serper(src, requete, limite):
    corps = {"q": requete, "gl": _gl(), "hl": _hl(), "num": max(10, min(int(limite), 100))}
    d = _http(src, SERPER, "POST", URL_SERPER, json=corps, timeout=DELAI_SERP,
              headers={"X-API-KEY": os.environ[SERPER.env], "Content-Type": "application/json"})
    return convertir_serper(d, _devise())


def appel_scrapingdog(src, requete, limite):
    params = {"api_key": os.environ[SCRAPINGDOG.env], "query": requete, "country": _gl(),
              "language": _hl()}
    return convertir_scrapingdog(_http(src, SCRAPINGDOG, "GET", URL_SCRAPINGDOG, params=params,
                                       timeout=DELAI_SERP), _devise())


def _domaine_shein() -> str:
    return os.environ.get("SHEIN_DOMAINE") or _shein.DOMAINE_DEFAUT


def appel_searchapi_shein(src, requete, limite):
    params = {"engine": "shein_search", "q": requete, "shein_domain": _domaine_shein()}
    if os.environ.get("SHEIN_DEVISE"):
        params["currency"] = os.environ["SHEIN_DEVISE"]
    d = _http(src, SEARCHAPI, "GET", URL_SEARCHAPI, params=params, timeout=DELAI_SERP,
              headers={"Authorization": f"Bearer {os.environ[SEARCHAPI.env]}"})
    return convertir_shein(d, _domaine_shein())


def _entree_apify(modele_env: str, requete: str, limite: int, defaut: dict) -> dict:
    modele = os.environ.get(modele_env)
    if modele:
        return json.loads(modele.replace("{requete}", json.dumps(requete)[1:-1])
                          .replace("{limite}", str(int(limite))))
    return defaut


def _apify(src, acteur: str, entree: dict, limite: int):
    acteur = acteur.strip().replace("/", "~")
    return _http(src, APIFY, "POST", URL_APIFY.format(acteur=acteur), json=entree, timeout=DELAI_APIFY,
                 params={"format": "json", "clean": "true", "limit": limite,
                         "timeout": DELAI_APIFY - 10},
                 headers={"Authorization": f"Bearer {os.environ[APIFY.env]}"})


def appel_apify_shein(src, requete, limite):
    entree = _entree_apify("SHEIN_APIFY_ENTREE", requete, limite, {
        "keyword": requete, "keywords": [requete], "search": requete,
        "maxItems": limite, "maxResults": limite})
    acteur = os.environ.get("SHEIN_APIFY_ACTEUR") or _shein.ACTEUR_APIFY_DEFAUT
    return convertir_shein(_apify(src, acteur, entree, limite), _domaine_shein())


def appel_searchapi_alibaba(src, requete, limite):
    params = {"engine": "alibaba_search", "q": requete[:200], "num": max(1, min(limite, 100)),
              "currency": os.environ.get("ALIBABA_DEVISE", "USD"), "language": "en"}
    d = _http(src, SEARCHAPI, "GET", URL_SEARCHAPI, params=params, timeout=DELAI_SERP,
              headers={"Authorization": f"Bearer {os.environ[SEARCHAPI.env]}"})
    return convertir_alibaba(d)


def appel_apify_alibaba(src, requete, limite):
    entree = _entree_apify("ALIBABA_APIFY_ENTREE", requete, limite, {
        "searchTerms": [requete], "maxPages": 1, "maxItems": limite})
    acteur = os.environ.get("ALIBABA_APIFY_ACTEUR") or ACTEUR_APIFY_ALIBABA
    return convertir_apify_alibaba(_apify(src, acteur, entree, limite))


# (fournisseur, fonction d'appel) ; la fonction renvoie des Produit.
Etape = tuple[Fournisseur, Callable]
GOOGLE: list[Etape] = [(SERPAPI, appel_serpapi), (SERPER, appel_serper),
                       (SEARCHAPI, appel_searchapi_google), (SCRAPINGDOG, appel_scrapingdog)]
SHEIN_DIRECT: list[Etape] = [(SEARCHAPI, appel_searchapi_shein), (APIFY, appel_apify_shein)]
ALIBABA_DIRECT: list[Etape] = [(SEARCHAPI, appel_searchapi_alibaba), (APIFY, appel_apify_alibaba)]


def ordonner(etapes: list[Etape]) -> list[Etape]:
    """Fournisseurs actifs : mensuels d'abord, puis quota restant décroissant (ordre stable)."""
    actives = [(f, a) for f, a in etapes if f.actif()]
    return sorted(actives, key=lambda e: (not e[0].recurrent, -e[0].restant()))


# --------------------------------------------------------------------------- sources

class _Pool(Source):
    cout = "quota_gratuit"
    autorisee_en_production = True   # API JSON sous licence, aucun scraping par notre code
    quota_mensuel = None          # appliqué fournisseur par fournisseur dans rechercher()
    quota_total = None
    delai = 90
    remplace: tuple = ()          # anciennes sources mono-fournisseur à ne plus lancer
    groupes: tuple = ()           # (étapes, filtre_boutique|None, suffixe_requete) dans l'ordre

    @property
    def compte_quota(self) -> str:
        return f"pool_{self.nom}"   # simple statistique d'appels ; les vrais quotas sont ci-dessous

    def _etapes(self) -> list[Etape]:
        return [e for groupe, _, _ in self.groupes for e in groupe]

    @property
    def variables_env(self) -> tuple:
        vus = []
        for f, _ in self._etapes():
            if f.env not in vus:
                vus.append(f.env)
        return tuple(vus)

    @property
    def inscription(self) -> str:
        vus = []
        for f, _ in self._etapes():
            if f.inscription not in vus:
                vus.append(f.inscription)
        return " | ".join(vus)

    def disponible(self) -> bool:
        return any(f.actif() for f, _ in self._etapes())

    def manquantes(self) -> list[str]:
        return [] if self.disponible() else list(self.variables_env)

    def etat_quotas(self) -> dict:
        """{fournisseur: "utilisé/limite (mois|total)"} pour les fournisseurs dont la clé existe."""
        out = {}
        for f, _ in self._etapes():
            if f.actif() and f.nom not in out:
                out[f.nom] = f"{f.utilise()}/{f.limite()} ({f.periode})" + (" en pause" if en_pause(f) else "")
        return out

    def _finaliser(self, produits: list[Produit], f: Fournisseur, filtre: str | None) -> list[Produit]:
        out = []
        for p in produits:
            boutique = p.extra.get("boutique") or p.vendeur or ""
            if filtre and filtre not in boutique.lower():
                continue
            p.source = self.nom
            p.extra = dict(p.extra)
            p.extra["fournisseur_donnees"] = f.nom
            dom = self._domaine(p, boutique)
            if dom:
                p.extra["domaine"] = dom
            out.append(p)
        return out

    def _domaine(self, p: Produit, boutique: str) -> str | None:
        return domaine_marchand(p.url, boutique)

    def rechercher(self, requete: str, limite: int = 20) -> list[Produit]:
        requete = (requete or "").strip()
        if len(requete) < 2:
            return []
        erreurs: list[tuple[str, bool]] = []          # (message, quota épuisé ?)
        for etapes, filtre, suffixe in self.groupes:
            q = requete
            if suffixe and suffixe.lower() not in requete.lower():
                q = f"{requete} {suffixe}"
            for f, appel in ordonner(etapes):
                if en_pause(f):
                    erreurs.append((f"{f.nom} en pause (quota épuisé ou clé refusée)", True))
                    continue
                if not reserver(f):
                    erreurs.append((f"{f.nom} : quota gratuit atteint ({f.limite()})", True))
                    continue
                try:
                    produits = appel(self, q, limite)
                except QuotaEpuise as e:
                    mettre_en_pause(f)
                    erreurs.append((str(e)[:120], True))
                    continue
                except requests.HTTPError as e:
                    code = e.response.status_code if e.response is not None else None
                    if code in (401, 403):
                        mettre_en_pause(f, 3600)      # clé refusée : on réessaiera dans 1 h
                    erreurs.append((f"{f.nom} : HTTP {code}", False))
                    continue
                except Exception as e:               # panne, délai, JSON inattendu : suivant
                    erreurs.append((f"{f.nom} : {type(e).__name__}: {e}"[:120], False))
                    continue
                return self._finaliser(produits, f, filtre)[:limite]
        detail = "; ".join(m for m, _ in erreurs) or "aucune clé configurée"
        if erreurs and all(epuise for _, epuise in erreurs):
            raise RuntimeError(f"{self.libelle} : {MESSAGE_EPUISE} ({detail})")
        raise RuntimeError(f"{self.libelle} : aucun fournisseur n'a répondu ({detail})")


class SheinPool(_Pool):
    nom = "shein_pool"
    libelle = "SHEIN"
    remplace = ("shein",)
    groupes = ((SHEIN_DIRECT, None, ""), (GOOGLE, "shein", "SHEIN"))

    def _domaine(self, p, boutique):
        return domaine_marchand(p.url, boutique) or _domaine_shein()


class AlibabaPool(_Pool):
    nom = "alibaba_pool"
    libelle = "Alibaba.com"
    remplace = ("alibaba",)
    groupes = ((ALIBABA_DIRECT, None, ""), (GOOGLE, "alibaba", "Alibaba"))

    def _domaine(self, p, boutique):
        return "alibaba.com"


class GooglePool(_Pool):
    nom = "google_pool"
    libelle = "Google Shopping (multi-fournisseurs)"
    remplace = ("google_shopping",)
    groupes = ((GOOGLE, None, ""),)
