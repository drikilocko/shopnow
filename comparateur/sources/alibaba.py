"""Alibaba.com (gros / B2B) via SearchApi.io, fournisseur de données sous licence.

Pourquoi pas l'API officielle : l'Alibaba.com Open Platform (openapi.alibaba.com) est réservée
aux partenaires approuvés (vendeurs, ISV, dropshipping sur dossier) ; aucune clé « acheteur »
n'est délivrée en libre-service. SearchApi.io expose la recherche Alibaba.com en JSON documenté
(100 recherches gratuites, sans carte). Voir comparateur/docs/sources/alibaba.md.

Particularités Alibaba : prix par paliers de quantité et commande minimale (MOQ).
- prix = prix unitaire le plus bas du palier qui contient la MOQ (ce que paie un acheteur
  qui commande la quantité minimale) ;
- quantite_min = MOQ ; la fourchette et les paliers complets restent dans `extra`.
- Il n'y a pas d'avis par produit : note / nb_avis sont ceux du FOURNISSEUR (extra["note_de"]).
"""
from __future__ import annotations

import os
import re

from comparateur.modele import Produit
from comparateur.sources.base import Source, entier, nombre

URL_SEARCHAPI = "https://www.searchapi.io/api/v1/search"
MAX_PAR_PAGE = 100

_SYMBOLES = {"US$": "USD", "$": "USD", "€": "EUR", "£": "GBP", "¥": "CNY", "₹": "INR", "₩": "KRW"}


def _devise(texte, defaut: str) -> str:
    s = str(texte or "")
    for sym, code in _SYMBOLES.items():
        if sym in s:
            return code
    m = re.search(r"\b([A-Z]{3})\b", s)
    return m.group(1) if m else defaut


def _taux(v) -> float | None:
    """'100.0%' / '95%' / 0.95 / 95 -> 0..1."""
    f = nombre(v)
    if f is None:
        return None
    if f > 1:
        f /= 100
    return max(0.0, min(1.0, f))


def _prix_palier(paliers: list, moq: int) -> float | None:
    """Prix unitaire du palier qui contient la MOQ (sinon le palier de plus petite quantité)."""
    valides = []
    for t in paliers or []:
        if not isinstance(t, dict):
            continue
        p = nombre(t.get("extracted_price"))
        if p is None:
            p = nombre(t.get("price"))
        if p is None or p <= 0:
            continue
        qmin = entier(t.get("min_quantity")) or 1
        qmax = entier(t.get("max_quantity"))
        valides.append((qmin, qmax, p))
    if not valides:
        return None
    contenant = [p for qmin, qmax, p in valides if qmin <= moq and (qmax is None or moq <= qmax)]
    if contenant:
        return min(contenant)
    return min(valides, key=lambda t: (t[0], t[2]))[2]


def note_fournisseur(s: dict) -> float | None:
    """Fiabilité du fournisseur, 0 à 1, moyenne pondérée des signaux disponibles."""
    signaux = []  # (valeur 0..1, poids)
    note = nombre(s.get("rating"))
    if note is not None and (entier(s.get("reviews")) or 0) > 0:
        signaux.append((max(0.0, min(1.0, note / 5)), 0.35))
    annees = entier(s.get("years_on_platform"))
    if annees is not None:
        signaux.append((min(annees, 10) / 10, 0.2))
    if any(k in s for k in ("is_verified", "is_verified_pro")):
        v = 1.0 if s.get("is_verified_pro") else 0.8 if s.get("is_verified") else 0.0
        signaux.append((v, 0.2))
    if "has_trade_assurance" in s:
        signaux.append((1.0 if s.get("has_trade_assurance") else 0.0, 0.1))
    if "is_gold_supplier" in s:
        signaux.append((1.0 if s.get("is_gold_supplier") else 0.0, 0.05))
    taux = _taux(s.get("response_rate"))
    if taux is not None:
        signaux.append((taux, 0.1))
    if not signaux:
        return None
    total = sum(w for _, w in signaux)
    return round(sum(v * w for v, w in signaux) / total, 3)


def convertir(donnees: dict, nom_source: str = "alibaba") -> list[Produit]:
    """Réponse JSON SearchApi (engine=alibaba_search) -> liste de Produit. Fonction pure."""
    if not isinstance(donnees, dict):
        return []
    defaut = str((donnees.get("search_parameters") or {}).get("currency") or "USD").upper()
    out = []
    for r in donnees.get("organic_results") or []:
        if not isinstance(r, dict):
            continue
        pid = r.get("product_id") or r.get("id")
        titre = (r.get("title") or "").strip()
        lien = r.get("link") or ""
        if lien.startswith("//"):
            lien = "https:" + lien
        if not pid or not titre:
            continue

        moq = entier(r.get("extracted_minimum_order"))
        if moq is None:
            moq = entier(r.get("minimum_order"))
        moq = max(1, moq or 1)

        pmin = nombre(r.get("extracted_price_min"))
        pmax = nombre(r.get("extracted_price_max"))
        if pmin is None:
            pmin = nombre(str(r.get("price") or "").split("-")[0])
        paliers = r.get("price_tiers") or []
        prix = _prix_palier(paliers, moq)
        if prix is None:
            prix = pmin if pmin is not None else pmax
        if prix is None or prix <= 0:
            continue

        s = r.get("supplier") if isinstance(r.get("supplier"), dict) else {}
        notes = s.get("ratings") if isinstance(s.get("ratings"), dict) else {}
        nb_avis = entier(s.get("reviews"))
        note = nombre(notes.get("product"))
        if note is None:
            note = nombre(s.get("rating"))
        if not nb_avis:
            note = None

        image = r.get("thumbnail") or next(iter(r.get("images") or []), None)
        if isinstance(image, str) and image.startswith("//"):
            image = "https:" + image

        out.append(Produit(
            source=nom_source,
            id=str(pid),
            titre=titre,
            prix=round(prix, 4),
            devise=_devise(r.get("price"), defaut),
            url=lien or f"https://www.alibaba.com/product-detail/_{pid}.html",
            image=image,
            frais_livraison=None,   # jamais fourni en recherche : dépend de l'incoterm et du volume
            note=note,
            nb_avis=nb_avis,
            nb_ventes=None,
            vendeur=s.get("name"),
            note_vendeur=note_fournisseur(s),
            quantite_min=moq,
            extra={k: v for k, v in {
                "note_de": "fournisseur" if note is not None else None,
                "prix_affiche": r.get("price"),
                "prix_min": pmin,
                "prix_max": pmax,
                "paliers": [
                    {"min": t.get("min_quantity"), "max": t.get("max_quantity"),
                     "prix": t.get("extracted_price", t.get("price"))}
                    for t in paliers if isinstance(t, dict)
                ] or None,
                "moq_texte": r.get("minimum_order"),
                "unite": r.get("unit"),
                "cout_moq": round(prix * moq, 2),
                "categorie": r.get("category"),
                "certifications": r.get("certifications"),
                "sponsorise": r.get("is_sponsored"),
                "pays_fournisseur": s.get("country_code") or s.get("country"),
                "annees_fournisseur": s.get("years_on_platform"),
                "gold_supplier": s.get("is_gold_supplier"),
                "verifie": s.get("is_verified"),
                "verifie_pro": s.get("is_verified_pro"),
                "trade_assurance": s.get("has_trade_assurance"),
                "taux_reponse": s.get("response_rate"),
                "delai_reponse": s.get("response_time"),
                "audits": s.get("audits"),
                "lien_fournisseur": s.get("link"),
            }.items() if v is not None},
        ))
    return out


class Alibaba(Source):
    nom = "alibaba"
    libelle = "Alibaba.com (gros)"
    variables_env = ("SEARCHAPI_API_KEY",)
    cout = "quota_gratuit"
    quota_total = 95      # SearchApi : 100 recherches offertes à l'inscription, partagées
    compte_quota = "searchapi"
    inscription = "https://www.searchapi.io/users/sign_up"

    def rechercher(self, requete: str, limite: int = 20) -> list[Produit]:
        params = {
            "engine": "alibaba_search",
            "q": requete[:200],
            "num": max(1, min(limite, MAX_PAR_PAGE)),
            "currency": os.environ.get("ALIBABA_DEVISE", "USD"),
            "language": "en",
        }
        if os.environ.get("ALIBABA_VERIFIES_SEULEMENT", "").lower() in ("1", "true", "oui"):
            params["is_verified_supplier"] = "true"
        r = self.get(URL_SEARCHAPI, params=params,
                     headers={"Authorization": f"Bearer {os.environ['SEARCHAPI_API_KEY']}"})
        donnees = r.json()
        if isinstance(donnees, dict) and donnees.get("error"):
            raise RuntimeError(f"SearchApi : {donnees['error']}")
        return convertir(donnees, self.nom)[:limite]
