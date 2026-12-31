"""Regroupe les offres quasi identiques (même article chez AliExpress, Temu, SHEIN, Google Shopping…).

Deux offres sont « le même article » si :
- leurs titres normalisés se ressemblent (indice de Jaccard sur les jetons >= SEUIL_JACCARD,
  après retrait des mots publicitaires : « new », « hot », « 2025 », « livraison gratuite »…) ;
- leurs nombres/unités sont compatibles (« 128gb » et « 256gb » ne sont pas le même article) ;
- leurs prix sont proches (le plus cher <= ECART_PRIX_MAX x le moins cher) ;
- l'une n'est pas un accessoire et l'autre le produit principal.

On garde l'offre au meilleur score (la liste doit déjà être triée par `score.noter`) et on range
les autres dans extra["autres_offres"] : [{source, prix_total, url, titre, score, boutique}]
(boutique = extra["boutique"] des agrégateurs comme Google Shopping, sinon le vendeur).
Bibliothèque standard uniquement.
"""
from __future__ import annotations

from comparateur.modele import Produit
from comparateur.devises import formater
from comparateur.score import mots

SEUIL_JACCARD = 0.6
ECART_PRIX_MAX = 1.6

MOTS_PUB = {
    "new", "nouveau", "nouvelle", "hot", "sale", "promo", "best", "top", "quality", "qualite",
    "haute", "high", "free", "gratuit", "gratuite", "shipping", "livraison", "original", "officiel",
    "genuine", "authentique", "2023", "2024", "2025", "2026", "2027", "fashion", "mode", "style",
    "cheap", "pas", "cher", "discount", "offre", "deal", "edition", "version", "upgraded",
    "seller", "vendeur", "store", "boutique",
}


def signature(titre: str) -> tuple[frozenset, frozenset]:
    """(jetons significatifs, jetons numériques) d'un titre."""
    j = {m for m in mots(titre) if m not in MOTS_PUB}
    nums = frozenset(m for m in j if any(c.isdigit() for c in m))
    return frozenset(j), nums


def jaccard(a: frozenset, b: frozenset) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def meme_article(a: Produit, b: Produit, sig_a=None, sig_b=None) -> bool:
    ja, na = sig_a or signature(a.titre)
    jb, nb = sig_b or signature(b.titre)
    if na and nb and na != nb:
        return False
    if bool(a.extra.get("accessoire")) != bool(b.extra.get("accessoire")):
        return False
    if jaccard(ja, jb) < SEUIL_JACCARD:
        return False
    pa, pb = a.prix_total, b.prix_total
    if pa and pb:
        if max(pa, pb) > ECART_PRIX_MAX * min(pa, pb):
            return False
    if (a.quantite_min or 1) > 1 or (b.quantite_min or 1) > 1:
        return (a.quantite_min or 1) == (b.quantite_min or 1)
    return True


def _libelle(o: dict) -> str:
    """« google_shopping (Jumia) » pour un agrégateur, sinon le nom de la source."""
    b = o.get("boutique")
    return f"{o['source']} ({b})" if b and o.get("_agregateur") else o["source"]


def _libelle_produit(p: Produit) -> str:
    return _libelle({"source": p.source, "boutique": p.extra.get("boutique"),
                     "_agregateur": "boutique" in p.extra})


def regrouper(produits: list[Produit]) -> list[Produit]:
    """Fusionne les doublons ; garde l'ordre (meilleur score en premier) et l'offre la mieux notée."""
    ordonnes = sorted(produits, key=lambda p: p.score if p.score is not None else -1, reverse=True)
    groupes: list[tuple[Produit, tuple]] = []
    for p in ordonnes:
        sig = signature(p.titre)
        for chef, sig_chef in groupes:
            if meme_article(chef, p, sig_chef, sig):
                chef.extra.setdefault("autres_offres", []).append({
                    "source": p.source,
                    "prix_total": p.prix_total,
                    "url": p.url,
                    "titre": p.titre,
                    "score": p.score,
                    "boutique": p.extra.get("boutique") or p.vendeur,
                    "_agregateur": "boutique" in p.extra,
                })
                break
        else:
            groupes.append((p, sig))

    sortie = []
    for chef, _ in groupes:
        autres = chef.extra.get("autres_offres")
        if autres:
            sources = sorted({_libelle(o) for o in autres} - {_libelle_produit(chef)})
            moins_cher = min((o for o in autres if o["prix_total"]),
                             key=lambda o: o["prix_total"], default=None)
            texte = f"même article trouvé dans {len(autres)} autre(s) offre(s)"
            if sources:
                texte += f" ({', '.join(sources)})"
            chef.raisons.append(texte)
            if moins_cher and chef.prix_total and moins_cher["prix_total"] < chef.prix_total:
                chef.raisons.append(f"aussi chez {_libelle(moins_cher)} à "
                                    f"{formater(moins_cher['prix_total'])} (offre moins bien notée)")
        for o in autres or []:
            o.pop("_agregateur", None)
        sortie.append(chef)
    return sortie
