"""Score « rapport qualité/prix », transparent : chaque produit reçoit ses raisons et ses alertes.

Résumé (détails et justification : comparateur/docs/score.md) :

1. Prix total = (prix + livraison) converti dans la devise d'affichage (EUR par défaut, ou CNY).
   Si la livraison est inconnue, une estimation (10 % du prix, entre 1,50 € et 9 €) est ajoutée
   *pour le calcul seulement*.
2. Qualité (0 à 1) :
   - note « recentrée » par boutique : AliExpress/Temu/SHEIN notent tout vers 4,7-4,9, Amazon
     autour de 4,3. On compare chaque note au niveau habituel de sa boutique (a priori fixe,
     corrigé par la médiane observée dans les résultats quand il y en a assez) ;
   - lissage bayésien : une note de 5/5 sur 3 avis ne bat pas 4,7 sur 5 000 ;
   - un peu de volume de ventes, un peu de fiabilité vendeur (eBay : % d'avis vendeur positifs,
     ce n'est pas une note produit).
3. Facteur prix = (prix médian des offres comparables / prix effectif) ^ ALPHA, borné.
4. Multiplicateurs explicables : hors sujet, accessoire, prix anormalement bas, prix « à partir
   de », vente en gros (MOQ), délai de livraison, note parfaite sur trop peu d'avis.
5. Score = qualité x facteur prix x multiplicateurs, ramené sur 100 (100 = meilleur de la recherche).
Le prix barré n'entre jamais dans le score : les fausses remises sont courantes.
"""
from __future__ import annotations

import math
import re
import statistics
import unicodedata

from comparateur.devises import depuis_eur, formater, vers_affichage
from comparateur.modele import Produit

# --- Notes -------------------------------------------------------------------
NOTE_A_PRIORI = 3.9      # note supposée d'un produit sans avis (référence toutes boutiques)
POIDS_A_PRIORI = 25      # nb d'avis « fictifs » à la note a priori
NOTE_REFERENCE = 4.3     # niveau « normal » d'une boutique qui ne gonfle pas ses notes
# Niveau habituel des notes produit par boutique (médiane approximative constatée).
CENTRES_SOURCE = {
    "aliexpress": 4.65, "temu": 4.7, "shein": 4.7, "alibaba": 4.7, "dhgate": 4.6,
    "banggood": 4.6, "wish": 4.2, "amazon": 4.35, "ebay": 4.5, "etsy": 4.8,
    "jumia": 4.1, "cdiscount": 4.2, "walmart": 4.2, "google": 4.4, "demo": 4.1,
    # Chine : JD donne un vrai nombre d'avis + % positifs ; Taobao et Pinduoduo surtout des ventes.
    "taobao": 4.7, "tmall": 4.7, "jd": 4.7, "pinduoduo": 4.6, "pdd": 4.6,
    # Marchands français via flux d'affiliation : notes du type Amazon.
    "flux": 4.35, "fnac": 4.35, "darty": 4.3, "boulanger": 4.4,
}
# Boutiques dont la « note » est une satisfaction vendeur et non une note produit.
SOURCES_NOTE_VENDEUR = {"ebay"}
POIDS_CENTRE = 5         # nb de produits observés valant l'a priori de la boutique
MIN_OBSERVES = 4         # produits notés (>= 10 avis) nécessaires pour corriger l'a priori
AVIS_PEU = 20            # en dessous : « peu d'avis »
# AliExpress donne un % d'avis positifs (converti sur 5) sans nombre d'avis : poids estimé
# d'après les ventes (environ 30 % des acheteurs laissent un avis, plafonné à 150).
VENTES_MAX_PROXY, PART_AVIS_PROXY = 500, 0.3
# Un % d'avis positifs converti sur 5 (96 % -> 4,8) surestime la moyenne en étoiles :
# son centre est placé un peu au-dessus de celui de la boutique.
DECALAGE_TAUX = 0.15
M_OCCASION = 0.9

# --- Prix --------------------------------------------------------------------
ALPHA = 0.6              # importance du prix face à la qualité
SEUIL_PERTINENCE = 0.5
SEUIL_PRIX_SUSPECT = 0.25
LIVRAISON_ESTIMEE_PART = 0.10
LIVRAISON_ESTIMEE_MIN_EUR, LIVRAISON_ESTIMEE_MAX_EUR = 1.5, 9.0   # en euros, convertis à l'affichage

# --- Multiplicateurs ---------------------------------------------------------
M_HORS_SUJET = 0.5
M_ACCESSOIRE = 0.35
M_PRIX_SUSPECT = 0.6
M_PRIX_VARIANTE = 0.85
M_NOTE_PARFAITE = 0.92

_MOTS_VIDES = {
    "pour", "avec", "sans", "les", "des", "une", "un", "de", "du", "la", "le", "en", "et", "au",
    "aux", "the", "and", "for", "with", "of", "to", "in", "on", "a",
}
ACCESSOIRES = {
    "coque", "case", "cover", "etui", "housse", "pochette", "protection", "protecteur",
    "protector", "film", "verre", "trempe", "tempered", "cable", "cordon", "chargeur",
    "charger", "adaptateur", "adapter", "support", "stand", "holder", "sticker", "autocollant",
    "skin", "strap", "embout", "eartip", "remplacement", "replacement", "piece", "spare",
    "couvercle", "capuchon", "accessoire", "foret", "meche",
}
_LIENS = {"pour", "for", "compatible", "fit", "fits"}
MOTS_GROS = {"gros", "grossiste", "wholesale", "bulk", "lot", "lots", "moq", "carton"}

_UNITES = {
    "go": "gb", "gb": "gb", "g": "g", "to": "tb", "tb": "tb", "mo": "mb", "mb": "mb",
    "mah": "mah", "w": "w", "kw": "kw", "hz": "hz", "khz": "khz", "mm": "mm", "cm": "cm",
    "m": "m", "ml": "ml", "l": "l", "kg": "kg", "v": "v", "pouces": "in", "pouce": "in",
    "inch": "in", "inches": "in", "pcs": "pcs", "pc": "pcs", "pieces": "pcs",
}
_RE_UNITE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(" + "|".join(sorted(_UNITES, key=len, reverse=True)) + r")(?![a-z])"
)


def _normal(t: str) -> str:
    t = unicodedata.normalize("NFKD", (t or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


_INVARIABLES = {
    "gros", "bras", "pas", "fois", "prix", "choix", "noix", "croix", "plus", "bus", "gps", "ios",
    "tennis", "jus", "mois", "bois", "corps", "temps", "dos", "paris", "mars", "lens", "glass",
    "series", "abs", "jeans", "airpods", "pods", "plexus", "cactus", "virus", "bonus", "atlas",
}


def _singulier(m: str) -> str:
    if m.isdigit() or len(m) <= 3 or m in _INVARIABLES or any(c.isdigit() for c in m):
        return m
    if m.endswith("aux") and len(m) > 4:
        return m[:-3] + "al"
    if m[-1] in "sx" and not m.endswith("ss"):
        return m[:-1]
    return m


def mots(t: str) -> list[str]:
    """Jetons normalisés : sans accents, au singulier, nombres collés à leur unité (« 64 Go » -> « 64gb »)."""
    t = _normal(t)
    t = _RE_UNITE.sub(lambda r: r.group(1).replace(",", ".") + _UNITES[r.group(2)], t)
    out = []
    for m in re.findall(r"[a-z0-9.]+", t):
        m = m.strip(".")
        if not m or m in _MOTS_VIDES:
            continue
        if len(m) < 2 and not m.isdigit():
            continue
        out.append(_singulier(m))
    return out


def _est_numerique(m: str) -> bool:
    return any(c.isdigit() for c in m)


def _correspond(q: str, jetons: set[str]) -> bool:
    if q in jetons:
        return True
    if _est_numerique(q):
        return False  # « 128gb » ne doit pas trouver « 1280gb »
    # racine commune de 5 lettres : « ecouteurs » trouve « ecouteur », « chaussure » trouve « chaussures »
    if len(q) >= 5:
        return any(len(j) >= 5 and j[:5] == q[:5] for j in jetons)
    return False


def _pertinence_chinoise(requete: str, titre: str) -> float:
    """Titre chinois (Taobao, JD, Pinduoduo) : on compare à la requête traduite. Les termes chinois
    sont cherchés tels quels dans le titre (pas d'espaces en chinois) ; les termes latins (marques,
    références) gardent la comparaison habituelle."""
    from comparateur.traduction import vers_chinois
    termes = vers_chinois(requete).split()
    if not termes:
        return 1.0
    jetons = set(mots(titre))
    ok = 0
    for t in termes:
        if re.search(r"[\u4e00-\u9fff]", t):
            # « 蓝牙耳机 » trouve « 蓝牙 耳机 » ou « 蓝牙降噪耳机 » : moitié des caractères au moins
            ok += t in titre or sum(c in titre for c in t) >= max(2, len(t) * 0.6)
        else:
            ok += any(_correspond(m, jetons) for m in mots(t)) if mots(t) else 1
    return ok / len(termes)


def pertinence(requete: str, titre: str) -> float:
    if re.search(r"[\u4e00-\u9fff]", titre or ""):
        return _pertinence_chinoise(requete, titre)
    q = mots(requete)
    if not q:
        return 1.0
    jetons = set(mots(titre))
    taux = sum(1 for m in q if _correspond(m, jetons)) / len(q)
    # En français, le premier mot non numérique désigne le produit (« coque iphone », « robe d'été ») :
    # s'il manque au titre, c'est un autre produit qui partage un détail (« câble pour iPhone »).
    noyau = next((m for m in q if not _est_numerique(m)), None)
    if len(q) >= 2 and noyau and not _correspond(noyau, jetons):
        taux = min(taux, SEUIL_PERTINENCE - 0.1)
    return taux


def est_accessoire(requete: str, titre: str) -> bool:
    """Titre d'accessoire (coque, câble…) alors que la recherche n'en demande pas."""
    q = set(mots(requete))
    if q & ACCESSOIRES:
        return False
    # « Coque pour iPhone » : l'accessoire est en tête ou précède « pour/for/compatible ».
    # « Écouteurs Bluetooth avec étui de charge » : l'accessoire n'est qu'un complément.
    jetons = [_singulier(m) for m in re.findall(r"[a-z0-9]+", _normal(titre))]
    # « Couvercle anti-poussière pour perceuse » (recherche « perceuse ») : le produit cherché
    # n'apparaît qu'après « pour / for / compatible » -> c'est un article fait POUR lui.
    noyau = next((m for m in mots(requete) if not _est_numerique(m)), None)
    if noyau:
        pos_noyau = next((i for i, m in enumerate(jetons) if _correspond(noyau, {m})), None)
        if pos_noyau and jetons[pos_noyau - 1] in _LIENS:
            return True
        # « 49 pièces Ensemble de forets … » : un mot d'accessoire avant le produit cherché (ou sans lui)
        avant = jetons[:pos_noyau] if pos_noyau is not None else jetons
        if any(m in ACCESSOIRES and m not in ("piece",) for m in avant):
            return True
    pos_acc = next((i for i, m in enumerate(jetons) if m in ACCESSOIRES), None)
    if pos_acc is None:
        return False
    if pos_acc == 0:
        return True
    pos_lien = next((i for i, m in enumerate(jetons) if m in _LIENS and i > pos_acc), None)
    if pos_lien is None:
        return False
    # « Silicone Case for iPhone 15 » : ce qui suit « for » est le produit cherché -> accessoire.
    # « Earbuds with charging case for iPhone » (recherche « earbuds ») : non.
    apres = set(jetons[pos_lien + 1:])
    return any(_correspond(m, apres) for m in q) if q else True


def requete_gros(requete: str) -> bool:
    return bool(set(mots(requete)) & MOTS_GROS)


def _source_cle(source: str) -> str:
    s = _normal(source)
    for cle in CENTRES_SOURCE:
        if cle in s:
            return cle
    return s


def note_bayesienne(note: float | None, nb_avis: int | None, centre: float | None = None) -> float:
    """Note lissée sur 5. `centre` = niveau habituel de la boutique (None = référence commune).

    L'a priori est placé 0,4 sous le centre : sans preuve, un produit est supposé un peu moins
    bon que la moyenne de sa boutique, ce qui pénalise les notes parfaites sur 3 avis.
    """
    a_priori = NOTE_A_PRIORI if centre is None else centre - 0.4
    n = nb_avis or 0
    if note is None or n <= 0:
        return a_priori - 0.3  # inconnu : légèrement pénalisé
    note = min(5.0, max(0.0, float(note)))
    return (POIDS_A_PRIORI * a_priori + n * note) / (POIDS_A_PRIORI + n)


def _avis(p: Produit) -> tuple[float | None, int, float | None, str | None]:
    """(note produit sur 5, nb d'avis effectif, fiabilité vendeur 0-1, nature de la note).

    nature : "produit" (vraie note produit), "taux" (% positifs converti, nb d'avis estimé
    d'après les ventes), None (pas de note produit). Les notes vendeur (eBay, pourcentage > 5)
    et fournisseur (Alibaba, extra["note_de"] == "fournisseur") sont reversées dans la fiabilité.
    """
    note, vendeur, nb = p.note, p.note_vendeur, p.nb_avis or 0
    if note is None and p.extra.get("taux_avis_positifs") not in (None, ""):
        note = _taux_sur_5(p.extra["taux_avis_positifs"])  # ex. JD : seulement le % positifs
    if note is None:
        return None, 0, vendeur, None
    note_vendeur_source = (_source_cle(p.source) in SOURCES_NOTE_VENDEUR
                           or p.extra.get("note_type") == "vendeur"
                           or p.extra.get("note_de") in ("fournisseur", "vendeur"))
    if note > 5 or note_vendeur_source:
        if vendeur is None:
            vendeur = note / 100 if note > 5 else note / 5
        return None, 0, vendeur, None
    if "taux_avis_positifs" in p.extra or (not nb and p.nb_avis is None):
        if not nb:
            nb = int(min(p.nb_ventes or 0, VENTES_MAX_PROXY) * PART_AVIS_PROXY)
        return (note, nb, vendeur, "taux") if nb > 0 else (None, 0, vendeur, None)
    return (note, nb, vendeur, "produit") if nb > 0 else (None, 0, vendeur, None)


def _taux_sur_5(v) -> float | None:
    """'97%', '97', 97, 0.97 -> 4.85 ; None si illisible."""
    try:
        f = float(str(v).strip().rstrip("%").replace(",", "."))
    except ValueError:
        return None
    f = f * 100 if f <= 1 else f
    return round(min(5.0, max(0.0, f / 20)), 2) if 0 <= f <= 100 else None


def _note_produit(p: Produit) -> tuple[float | None, float | None]:
    note, _, vendeur, _ = _avis(p)
    return note, vendeur


def _cle_centre(p: Produit) -> str:
    cle = _source_cle(p.source)
    return cle + ":taux" if _avis(p)[3] == "taux" and "taux_avis_positifs" in p.extra else cle


def centres_observes(produits: list[Produit]) -> dict[str, float]:
    """Centre de notation par boutique : a priori fixe, corrigé par la médiane des résultats.

    On ne fait pas confiance à la seule médiane (une recherche de 6 produits ne dit rien), on
    mélange : (POIDS_CENTRE x a priori + n x médiane) / (POIDS_CENTRE + n).
    """
    par_source: dict[str, list[float]] = {}
    for p in produits:
        note, nb, _, _ = _avis(p)
        if note is not None and nb >= 10:
            par_source.setdefault(_cle_centre(p), []).append(note)
    centres = {}
    for p in produits:
        cle = _cle_centre(p)
        if cle in centres:
            continue
        base = cle.split(":")[0]
        a_priori = CENTRES_SOURCE.get(base, NOTE_REFERENCE) + (DECALAGE_TAUX if cle.endswith(":taux") else 0)
        obs = par_source.get(cle, [])
        if len(obs) >= MIN_OBSERVES:
            n = len(obs)
            centres[cle] = (POIDS_CENTRE * a_priori + n * statistics.median(obs)) / (POIDS_CENTRE + n)
        else:
            centres[cle] = a_priori
    return centres


def qualite(p: Produit, centre: float | None = None) -> float:
    """Qualité 0-1. Sur l'échelle de la boutique : centre - 1,0 -> 0 ; centre + 0,4 -> 1."""
    c = NOTE_REFERENCE if centre is None else centre
    note, nb, vendeur, _ = _avis(p)
    q_note = min(1.0, max(0.0, (note_bayesienne(note, nb, c) - (c - 1.0)) / 1.4))
    q_ventes = min(1.0, math.log10(1 + (p.nb_ventes or 0)) / 5)
    q_vendeur = min(1.0, max(0.0, vendeur)) if vendeur is not None else 0.5
    return 0.7 * q_note + 0.15 * q_ventes + 0.15 * q_vendeur


def facteur_delai(jours: int | None) -> float:
    """Délai de livraison : léger bonus si rapide, léger malus si très lent (0,90 à 1,03)."""
    if jours is None:
        return 0.98
    if jours <= 7:
        return 1.03
    if jours <= 15:
        return 1.0
    return max(0.90, 1.0 - (jours - 15) * 0.004)


def facteur_moq(moq: int) -> float:
    """Vente en gros sur une recherche de détail : 2 -> 0,77 ; 10 -> 0,5 ; 100 -> 0,33."""
    return 1.0 if moq <= 1 else 1.0 / (1.0 + math.log10(moq))


def livraison_estimee(prix: float) -> float:
    """Estimation des frais inconnus, dans la devise d'affichage : 10 % du prix, 1,50 € à 9 €."""
    return min(depuis_eur(LIVRAISON_ESTIMEE_MAX_EUR),
               max(depuis_eur(LIVRAISON_ESTIMEE_MIN_EUR), LIVRAISON_ESTIMEE_PART * prix))


def _fmt(x: float) -> str:
    """Nombre entier lisible (avis, ventes) ; les montants passent par devises.formater."""
    return f"{x:,.0f}".replace(",", " ")


def noter(requete: str, produits: list[Produit]) -> list[Produit]:
    """Remplit prix_total, qualite, score, raisons, alertes. Renvoie les produits notables triés."""
    gros = requete_gros(requete)
    valides = []
    for p in produits:
        p.raisons, p.alertes = [], []
        if not p.prix or p.prix <= 0:
            continue
        total = vers_affichage(p.prix + (p.frais_livraison or 0), p.devise)
        if total is None:
            p.alertes.append(f"devise {p.devise} non convertie")
            continue
        p.prix_total = round(total, 2)
        effectif = total
        if p.frais_livraison is None:
            est = livraison_estimee(total)
            p.extra["livraison_estimee"] = round(est, 2)
            effectif += est
        p.extra["_effectif"] = effectif
        p.extra["pertinence"] = round(pertinence(requete, p.titre), 2)
        p.extra["accessoire"] = est_accessoire(requete, p.titre)
        valides.append(p)
    if not valides:
        return []

    # Médiane sur les offres comparables : pertinentes, pas des accessoires, pas du gros,
    # pas un prix « à partir de ». À défaut, on élargit progressivement.
    pertinents = [p for p in valides if p.extra["pertinence"] >= SEUIL_PERTINENCE]
    comparables = [p for p in pertinents if not p.extra["accessoire"]
                   and (gros or (p.quantite_min or 1) <= 1) and not p.extra.get("prix_min_variante")]
    base = comparables or [p for p in pertinents if not p.extra["accessoire"]] or pertinents or valides
    mediane = statistics.median(p.extra["_effectif"] for p in base)
    centres = centres_observes(valides)

    for p in valides:
        centre = centres.get(_cle_centre(p), NOTE_REFERENCE)
        note, nb, vendeur, nature = _avis(p)
        effectif = p.extra.pop("_effectif")
        moq = p.quantite_min or 1

        p.qualite = round(qualite(p, centre), 3)
        facteur = min(2.5, max(0.3, (mediane / effectif) ** ALPHA))
        if moq > 1 and not gros:
            facteur = min(facteur, 1.2)  # un prix unitaire de gros ne doit pas écraser le détail
        brut = p.qualite * facteur

        # --- multiplicateurs et alertes ---
        if p.extra["pertinence"] < SEUIL_PERTINENCE:
            brut *= M_HORS_SUJET
            p.alertes.append("peut-être hors sujet par rapport à la recherche")
        if p.extra["accessoire"]:
            brut *= M_ACCESSOIRE
            p.alertes.append("accessoire probable (coque, câble, housse…), pas le produit recherché")
        if p.extra.get("prix_min_variante"):
            brut *= M_PRIX_VARIANTE
            p.alertes.append("prix « à partir de » : c'est la variante la moins chère, "
                             "le modèle voulu peut coûter plus")
        if effectif < SEUIL_PRIX_SUSPECT * mediane:
            brut *= M_PRIX_SUSPECT
            p.extra["prix_suspect"] = True
            p.alertes.append("prix anormalement bas : accessoire, variante ou annonce douteuse ?")
        if moq > 1:
            minimum = p.prix_total * moq
            if gros:
                p.raisons.append(f"vente en gros : {moq} unités minimum ({formater(minimum)})")
            else:
                brut *= facteur_moq(moq)
                p.alertes.append(f"vente en gros : commande minimale de {moq} unités, "
                                 f"soit au moins {formater(minimum)} à payer")
        if note is not None and note >= 4.95 and nb < AVIS_PEU:
            brut *= M_NOTE_PARFAITE
            p.alertes.append(f"note parfaite sur seulement {nb} avis : peu fiable")
        elif note is not None and nb < AVIS_PEU:
            p.alertes.append(f"peu d'avis ({nb}) : note peu fiable")
        if p.extra.get("occasion"):
            brut *= M_OCCASION
            p.alertes.append("article d'occasion ou reconditionné")
        if p.nb_avis and p.nb_ventes and p.nb_avis > 2 * p.nb_ventes:
            p.alertes.append("plus d'avis que de ventes : avis peut-être gonflés")
        if p.frais_livraison is None:
            p.alertes.append(f"frais de livraison inconnus (environ "
                             f"{formater(p.extra['livraison_estimee'])} estimés dans le calcul)")
        brut *= facteur_delai(p.delai_livraison_jours)
        if p.delai_livraison_jours is not None and p.delai_livraison_jours > 25:
            p.alertes.append(f"livraison lente (environ {p.delai_livraison_jours} jours)")
        if note is None:
            if p.extra.get("note_de") == "fournisseur" and p.note is not None:
                p.alertes.append("pas d'avis sur ce produit (seulement sur le fournisseur)")
            else:
                p.alertes.append("aucun avis client sur le produit")
        p.extra["_brut"] = brut

        # --- raisons ---
        ecart = (effectif - mediane) / mediane
        if ecart <= -0.1:
            p.raisons.append(f"{-ecart:.0%} moins cher que le prix médian ({formater(mediane)})")
        elif ecart >= 0.1:
            p.raisons.append(f"{ecart:.0%} plus cher que le prix médian ({formater(mediane)})")
        if nature == "taux":
            taux = p.extra.get("taux_avis_positifs")
            r = (f"{taux} d'avis positifs" if taux not in (None, "") else f"note {note:.1f}/5")
            if p.nb_avis:
                r += f" sur {_fmt(p.nb_avis)} avis"
            else:
                r += " (nombre d'avis inconnu, estimé d'après les ventes)"
            p.raisons.append(r)
        elif note is not None:
            r = f"note {note:.1f}/5 sur {_fmt(nb)} avis"
            if abs(centre - NOTE_REFERENCE) >= 0.2:
                r += f" (moyenne habituelle sur cette boutique : {centre:.1f})"
            p.raisons.append(r)
        if p.nb_ventes and p.nb_ventes >= 100:
            p.raisons.append(f"{_fmt(p.nb_ventes)} ventes")
        if p.frais_livraison == 0:
            p.raisons.append("livraison gratuite")
        if p.delai_livraison_jours is not None and p.delai_livraison_jours <= 7:
            p.raisons.append(f"livraison rapide ({p.delai_livraison_jours} j)")
        if p.extra.get("note_de") == "fournisseur" and p.note is not None and p.note <= 5:
            p.raisons.append(f"fournisseur noté {p.note:.1f}/5"
                             + (f" sur {_fmt(p.nb_avis)} avis" if p.nb_avis else ""))
        elif vendeur is not None and vendeur >= 0.95:
            p.raisons.append(f"vendeur fiable ({vendeur:.0%})")
        boutique = p.extra.get("boutique")
        if boutique:
            p.raisons.append(f"vendu par {boutique}")
        p.extra["note_lissee"] = round(note_bayesienne(note, nb, centre), 2)

    meilleur = max(p.extra["_brut"] for p in valides) or 1
    for p in valides:
        p.score = round(100 * p.extra.pop("_brut") / meilleur, 1)
    return sorted(valides, key=lambda p: p.score, reverse=True)
