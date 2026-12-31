"""Interface que chaque boutique implémente."""
from __future__ import annotations

import os

import requests

from comparateur.modele import Produit

UA = "Mozilla/5.0 (compatible; Comparateur/0.1)"
DELAI_HTTP = 12  # secondes


class Source:
    nom: str = ""             # identifiant court, ex. "ebay" (= nom du fichier)
    libelle: str = ""         # nom affiché, ex. "eBay"
    variables_env: tuple = () # clés nécessaires ; la source est inactive tant qu'il en manque une
    inscription: str = ""     # URL où obtenir les clés
    demo: bool = False
    # False : jamais utilisée en mode production (COMPARATEUR_MODE=production) — navigateur local,
    # extension de collecte (CGU des boutiques : usage personnel local seulement), démo fictive.
    autorisee_en_production: bool = True
    delai: int = 15           # secondes que la recherche accepte d'attendre cette source
    # Coût : "gratuit" (API officielle / affiliation gratuite), "quota_gratuit" (gratuit jusqu'à
    # quota_mensuel appels par mois, ensuite payant : la recherche s'arrête avant), "payant" (jamais
    # utilisé sauf si COMPARATEUR_AUTORISER_PAYANT=1).
    cout: str = "gratuit"
    quota_mensuel: int | None = None
    langue: str = "fr"        # "zh" : la requête est traduite en chinois avant l'appel
    marches: tuple = ("fr",)  # marchés couverts : "fr" (France, EUR), "cn" (Chine, CNY)

    def disponible(self) -> bool:
        return all(os.environ.get(v) for v in self.variables_env)

    def manquantes(self) -> list[str]:
        return [v for v in self.variables_env if not os.environ.get(v)]

    def rechercher(self, requete: str, limite: int = 20) -> list[Produit]:
        raise NotImplementedError

    # Aide HTTP commune
    def get(self, url: str, **kw) -> requests.Response:
        kw.setdefault("timeout", DELAI_HTTP)
        h = {"User-Agent": UA, **kw.pop("headers", {})}
        r = requests.get(url, headers=h, **kw)
        r.raise_for_status()
        return r

    def post(self, url: str, **kw) -> requests.Response:
        kw.setdefault("timeout", DELAI_HTTP)
        h = {"User-Agent": UA, **kw.pop("headers", {})}
        r = requests.post(url, headers=h, **kw)
        r.raise_for_status()
        return r


def nombre(v) -> float | None:
    """'1 234,50 €' / '$12.99' / 12 -> float, ou None."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = "".join(c for c in str(v) if c.isdigit() or c in ".,")
    if not s:
        return None
    if "," in s and "." in s:
        s = s.replace(",", "") if s.rfind(".") > s.rfind(",") else s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".") if len(s.split(",")[-1]) <= 2 else s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


def entier(v) -> int | None:
    """'1,2k' / '10 000+ vendus' / 35 -> int, ou None."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return int(v)
    s = str(v).lower().replace(" ", "").replace("\u202f", "")
    mult = 1
    if "k" in s:
        mult, s = 1000, s.split("k")[0]
    elif "m" in s and any(c.isdigit() for c in s.split("m")[0]):
        mult, s = 1_000_000, s.split("m")[0]
    f = nombre(s)
    return None if f is None else int(f * mult)
