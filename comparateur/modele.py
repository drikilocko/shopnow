"""Le format commun : chaque boutique traduit ses résultats en `Produit`."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional


@dataclass
class Produit:
    source: str                     # identifiant de la source, ex. "aliexpress"
    id: str                         # identifiant du produit chez la source
    titre: str
    prix: float                     # prix unitaire affiché, dans `devise`
    devise: str                     # code ISO 4217 : "USD", "EUR", "XAF"...
    url: str
    image: Optional[str] = None
    prix_barre: Optional[float] = None          # prix avant remise
    frais_livraison: Optional[float] = None     # None = inconnu, 0 = gratuit (même devise)
    note: Optional[float] = None                # note moyenne sur 5
    nb_avis: Optional[int] = None
    nb_ventes: Optional[int] = None
    vendeur: Optional[str] = None
    note_vendeur: Optional[float] = None        # fiabilité du vendeur, 0 à 1
    delai_livraison_jours: Optional[int] = None
    quantite_min: int = 1                       # commande minimale (Alibaba : MOQ)
    extra: dict = field(default_factory=dict)

    # Remplis par le score (score.py), pas par les sources
    prix_total: Optional[float] = None          # prix + livraison, dans la devise d'affichage
    score: Optional[float] = None
    qualite: Optional[float] = None
    raisons: list = field(default_factory=list)
    alertes: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)
