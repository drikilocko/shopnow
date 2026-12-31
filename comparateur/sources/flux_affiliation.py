"""Boutiques françaises via les flux produits d'affiliation, indexés en local (SQLite FTS5).

Gratuit, sans quota, sans appel réseau au moment de la recherche : quelques millisecondes.
Le catalogue se remplit avec `python -m comparateur.flux importer ...` (voir docs/sources/flux.md).
"""
from __future__ import annotations

import sqlite3

from comparateur import flux
from comparateur.modele import Produit
from comparateur.sources.base import Source


def convertir(ligne: dict) -> Produit:
    boutique = ligne.get("boutique") or "Boutique"
    extra = {"boutique": boutique, "reseau": ligne.get("reseau")}
    try:  # domaine du marchand (les liens Awin awin1.com ne le contiennent pas) : sert au contrôle photo
        from comparateur import plateformes
        domaine = plateformes.domaine_pour(boutique, ligne.get("url"))
        if domaine:
            extra["domaine"] = domaine
    except Exception:
        pass
    for k in ("marque", "categorie", "ean"):
        if ligne.get(k):
            extra[k] = ligne[k]
    if ligne.get("en_stock") is not None:
        extra["en_stock"] = bool(ligne["en_stock"])
    return Produit(
        source="flux",
        id=ligne.get("cle") or str(ligne.get("rowid")),
        titre=ligne["titre"],
        prix=float(ligne["prix"]),
        devise=ligne.get("devise") or "EUR",
        url=ligne["url"],
        image=ligne.get("image"),
        prix_barre=ligne.get("prix_barre"),
        frais_livraison=ligne.get("frais_livraison"),
        note=ligne.get("note"),
        nb_avis=ligne.get("nb_avis"),
        vendeur=boutique,
        delai_livraison_jours=ligne.get("delai"),
        extra=extra,
    )


class FluxAffiliation(Source):
    nom = "flux"
    libelle = "Boutiques françaises (flux)"
    inscription = "https://www.awin.com/fr/editeurs"
    cout = "gratuit"
    marches = ("fr",)
    delai = 3

    def disponible(self) -> bool:
        chemin = flux.chemin_db()
        if not chemin.exists():
            return False
        try:
            con = flux.connecter(chemin, lecture_seule=True)
            try:
                return con.execute("SELECT 1 FROM produits LIMIT 1").fetchone() is not None
            finally:
                con.close()
        except sqlite3.Error:
            return False

    def manquantes(self) -> list[str]:
        if self.disponible():
            return []
        return ["importer un flux : python -m comparateur.flux importer <url_ou_fichier> "
                "[--reseau awin|effiliation|tradedoubler|csv] (voir comparateur/docs/sources/flux.md)"]

    def rechercher(self, requete: str, limite: int = 20) -> list[Produit]:
        return [convertir(l) for l in flux.chercher(requete, limite)]
