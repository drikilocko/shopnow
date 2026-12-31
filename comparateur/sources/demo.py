"""Source fictive : permet de faire tourner l'app sans aucune clé. Clairement marquée « démo »."""
from __future__ import annotations

import hashlib
import random

from comparateur.modele import Produit
from comparateur.sources.base import Source

_BOUTIQUES = [("Boutique A (démo)", "USD"), ("Boutique B (démo)", "EUR"), ("Boutique C (démo)", "CNY")]
_VARIANTES = ["Standard", "Pro", "Lite", "Premium", "2025", "Max", "Mini", "Plus"]


class Demo(Source):
    nom = "demo"
    libelle = "Démo (données fictives)"
    demo = True
    autorisee_en_production = False   # jamais de produits fictifs devant de vrais utilisateurs

    def rechercher(self, requete: str, limite: int = 20) -> list[Produit]:
        graine = int(hashlib.md5(requete.lower().encode()).hexdigest()[:8], 16)
        rnd = random.Random(graine)
        base = rnd.uniform(8, 60)
        out = []
        for i in range(min(limite, 18)):
            boutique, devise = _BOUTIQUES[i % 3]
            facteur = {"USD": 1, "EUR": 0.92, "CNY": 7.2}[devise]
            prix = round(base * rnd.uniform(0.5, 2.2) * facteur, 2)
            avis = rnd.choice([0, 3, 12, 80, 450, 2300, 15000])
            out.append(Produit(
                source=self.nom,
                id=f"demo-{graine}-{i}",
                titre=f"{requete.title()} {rnd.choice(_VARIANTES)} — modèle {i + 1}",
                prix=prix,
                devise=devise,
                prix_barre=round(prix * rnd.uniform(1.1, 2), 2) if rnd.random() < 0.5 else None,
                frais_livraison=rnd.choice([0, 0, round(3 * facteur, 2), None]),
                note=round(rnd.uniform(3.2, 4.9), 1) if avis else None,
                nb_avis=avis,
                nb_ventes=avis * rnd.randint(2, 6),
                vendeur=boutique,
                note_vendeur=round(rnd.uniform(0.85, 0.99), 2),
                delai_livraison_jours=rnd.choice([3, 7, 12, 20, 30]),
                url="#",
                image=None,
            ))
        return out
