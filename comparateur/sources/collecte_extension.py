"""Sources alimentées par l'extension « Comparateur — compagnon » (voir comparateur/collecte.py).

Ces sources n'appellent rien : les produits arrivent dans le cache quand l'utilisateur consulte la
boutique dans son propre navigateur (extension activée pour cette boutique). `rechercher` renvoie donc
[] ; la recherche lit le cache de la source avant de l'appeler. Une source est « active » quand
l'extension lui a envoyé des produits dans les 30 derniers jours.

Toujours définies ici : aliexpress_nav, temu_nav. amazon_nav, shein_nav et alibaba_nav appartiennent
au module navigateur (sources/amazon_nav.py...) ; elles ne sont définies ici, en secours, que si ces
fichiers n'existent pas.
"""
from __future__ import annotations

import importlib.util
import time

from comparateur.sources.base import Source

_memo: dict = {}          # source -> (instant, actif) : évite une requête SQLite par recherche
_MEMO_S = 30


def _actif(source: str) -> bool:
    t, v = _memo.get(source, (0.0, False))
    if time.time() - t < _MEMO_S:
        return v
    try:
        from comparateur import collecte
        v = collecte.active_recemment(source)
    except Exception:
        v = False
    _memo[source] = (time.time(), v)
    return v


class _Collecte(Source):
    cout = "gratuit"
    autorisee_en_production = False   # extension de collecte : usage personnel local seulement
    inscription = "comparateur/extension/README.md"
    delai = 1
    marches = ("fr",)

    def disponible(self) -> bool:
        return _actif(self.nom)

    def manquantes(self) -> list[str]:
        return [] if self.disponible() else ["extension « Comparateur — compagnon » (aucune collecte récente)"]

    def rechercher(self, requete: str, limite: int = 20):
        return []                                     # les données arrivent par le cache


class AliexpressNav(_Collecte):
    nom, libelle = "aliexpress_nav", "AliExpress (votre navigateur)"


class TemuNav(_Collecte):
    nom, libelle = "temu_nav", "Temu (votre navigateur)"


def _existe(module: str) -> bool:
    try:
        return importlib.util.find_spec(f"comparateur.sources.{module}") is not None
    except (ImportError, ValueError):
        return False


if not _existe("amazon_nav"):
    class AmazonNav(_Collecte):
        nom, libelle = "amazon_nav", "Amazon.fr (votre navigateur)"

if not _existe("shein_nav"):
    class SheinNav(_Collecte):
        nom, libelle = "shein_nav", "SHEIN (votre navigateur)"

if not _existe("alibaba_nav"):
    class AlibabaNav(_Collecte):
        nom, libelle = "alibaba_nav", "Alibaba.com (votre navigateur)"
