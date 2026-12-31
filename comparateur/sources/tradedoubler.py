"""Tradedoubler : Products API éditeurs, recherche par mot-clé dans les flux des programmes acceptés.

GET https://api.tradedoubler.com/1.0/products.json;q=<mot-clé>;fid=<id_flux>;limit=<n>?token=<jeton>
(paramètres « matrice » séparés par « ; », jeton en paramètre de requête ; HTTP et HTTPS acceptés).
Doc : https://dev.tradedoubler.com/products/publisher/
Jeton : Account > Manage tokens, système « PRODUCTS » (40 caractères hexadécimaux).

Chaque produit peut porter plusieurs offres (une par flux / programme) : une offre = un `Produit`.
Le jeton n'apparaît jamais dans les messages d'erreur ni les journaux.
"""
from __future__ import annotations

import os
import re
from urllib.parse import parse_qs, quote, unquote, urlsplit

import requests

from comparateur.modele import Produit
from comparateur.sources.base import DELAI_HTTP, UA, Source, nombre

API = "https://api.tradedoubler.com/1.0/products.json"
LIMITE_MAX = 1000  # une recherche renvoie au plus 1 000 produits (doc)

_INDISPONIBLE = re.compile(r"out of stock|not in stock|unavailable|rupture|épuisé|epuise|indisponible"
                           r"|nicht verf|non disponible|sold out", re.I)
_GRATUIT = re.compile(r"gratuit|free|kostenlos|gratis|offert", re.I)


class ErreurTradedoubler(RuntimeError):
    pass


def _hote(url) -> str | None:
    if not url or not isinstance(url, str):
        return None
    try:
        h = (urlsplit(url.strip()).hostname or "").lower().rstrip(".")
    except ValueError:
        return None
    return h or None


def _cible(url_suivi: str | None) -> str | None:
    """URL marchande cachée dans un lien de suivi : …url(https%3A…) ou ?url=…"""
    if not url_suivi:
        return None
    m = re.search(r"url\((https?[^)]+)\)", url_suivi, re.I)
    if m:
        return unquote(m.group(1))
    try:
        qs = parse_qs(urlsplit(url_suivi).query)
    except ValueError:
        return None
    for cle in ("url", "u", "target"):
        for v in qs.get(cle) or []:
            v = unquote(v)
            if v.startswith(("http://", "https://")):
                return v
    return None


def _prix(offre: dict, produit: dict) -> tuple[float | None, str | None]:
    """Prix le plus récent de priceHistory, sinon champ `price` (offre puis produit)."""
    hist = [h for h in offre.get("priceHistory") or [] if isinstance(h, dict) and h.get("price")]
    if hist:
        dernier = max(hist, key=lambda h: h.get("date") or 0)["price"]
        return nombre(dernier.get("value")), dernier.get("currency")
    for src in (offre, produit):
        p = src.get("price")
        if isinstance(p, dict):
            return nombre(p.get("value")), p.get("currency")
        if p is not None:
            return nombre(p), src.get("currency")
    return None, None


def _frais(v) -> float | None:
    if v is None:
        return None
    if isinstance(v, dict):
        v = v.get("value")
    if isinstance(v, str) and _GRATUIT.search(v):
        return 0.0
    return nombre(v)


def convertir(donnees: dict) -> list[Produit]:
    """Réponse JSON de /1.0/products.json -> list[Produit]. Pur, testable hors ligne."""
    out: list[Produit] = []
    for pr in (donnees or {}).get("products") or []:
        if not isinstance(pr, dict):
            continue
        image = (pr.get("productImage") or {}).get("url") if isinstance(pr.get("productImage"), dict) \
            else pr.get("productImage")
        offres = pr.get("offers") or [pr]          # repli : champs d'offre posés sur le produit
        for i, of in enumerate(offres):
            if not isinstance(of, dict):
                continue
            dispo = str(of.get("availability") or pr.get("availability") or "").strip()
            if dispo and _INDISPONIBLE.search(dispo):
                continue
            prix, devise = _prix(of, pr)
            url = of.get("productUrl") or pr.get("productUrl")
            if prix is None or not url:
                continue
            programme = (of.get("programName") or pr.get("programName") or "").strip() or None
            landing = of.get("sourceProductUrl") or pr.get("sourceProductUrl") or _cible(url)
            ident = of.get("id") or of.get("sourceProductId") or (pr.get("identifiers") or {}).get("sku")
            if not ident:
                ident = f"{of.get('feedId', '')}:{url}"
            ids = pr.get("identifiers") or {}
            extra = {
                "boutique": programme,
                "domaine": _hote(landing),
                "lien_affilie": True,
                "disponibilite": dispo or None,
                "marque": pr.get("brand") or of.get("brand"),
                "ean": ids.get("ean"),
                "flux_id": of.get("feedId"),
                "etat": of.get("condition"),
                "delai_texte": of.get("deliveryTime"),
            }
            if landing:
                extra["url_marchand"] = landing
            out.append(Produit(
                source="tradedoubler",
                id=str(ident),
                titre=(pr.get("name") or "").strip() or "(sans titre)",
                prix=prix,
                devise=(devise or "EUR").upper(),
                url=url,
                image=image or None,
                frais_livraison=_frais(of.get("shippingCost")),
                vendeur=programme,
                extra={k: v for k, v in extra.items() if v not in (None, "")},
            ))
    return out


def _matrice(v: str) -> str:
    """Valeur de paramètre matrice : « ; », « = », « ? », « / » et espaces encodés."""
    return quote(v, safe="")


class Tradedoubler(Source):
    nom = "tradedoubler"
    libelle = "Tradedoubler (boutiques affiliées)"
    variables_env = ("TRADEDOUBLER_JETON", "TRADEDOUBLER_FLUX")
    inscription = "https://www.tradedoubler.com/fr/"
    cout = "gratuit"
    marches = ("fr",)
    delai = 6

    @staticmethod
    def flux() -> list[str]:
        return [f for f in (x.strip() for x in os.environ.get("TRADEDOUBLER_FLUX", "").split(","))
                if f.isdigit()]

    def url_recherche(self, requete: str, limite: int) -> str:
        """URL sans le jeton (qui part dans `params`)."""
        return (f"{API};q={_matrice(requete)};fid={','.join(self.flux())}"
                f";limit={max(1, min(int(limite), LIMITE_MAX))}")

    def rechercher(self, requete: str, limite: int = 20) -> list[Produit]:
        requete = (requete or "").strip()
        if not requete:
            return []
        if not self.flux():
            raise ErreurTradedoubler("Tradedoubler : TRADEDOUBLER_FLUX ne contient aucun identifiant de "
                                     "flux numérique (ex. 12345,67890).")
        try:
            r = requests.get(self.url_recherche(requete, limite),
                             params={"token": os.environ["TRADEDOUBLER_JETON"]},
                             headers={"User-Agent": UA, "Accept": "application/json"},
                             timeout=DELAI_HTTP)
        except requests.RequestException as e:   # le message de requests contient l'URL (et le jeton)
            raise ErreurTradedoubler(f"Tradedoubler injoignable : {type(e).__name__}") from None
        if r.status_code == 429:
            raise ErreurTradedoubler("Tradedoubler : trop de requêtes (HTTP 429). Réessayer plus tard.")
        if r.status_code in (401, 403):
            raise ErreurTradedoubler(f"Tradedoubler : jeton refusé (HTTP {r.status_code}). Vérifier "
                                     "TRADEDOUBLER_JETON (système PRODUCTS) et l'accès aux flux.")
        if r.status_code >= 400:
            raise ErreurTradedoubler(f"Tradedoubler : erreur HTTP {r.status_code}.")
        try:
            data = r.json()
        except ValueError:
            raise ErreurTradedoubler("Tradedoubler : réponse non JSON.") from None
        return convertir(data)[:limite]
