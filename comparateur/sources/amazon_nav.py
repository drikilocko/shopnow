"""Amazon.fr — page publique de résultats https://www.amazon.fr/s?k=<q>, lue par le navigateur local.

Active par défaut (NAVIGATEUR_SOURCES restreint la liste, « aucune » la coupe). Règles strictes (aucune
résolution de captcha, aucun camouflage du navigateur, faible volume, arrêt + pause 30 min sur
vérification) : voir comparateur/navigateur.py et docs/sources/navigateur.md.

Lecture du DOM : un bloc par élément `data-component-type="s-search-result"` (ASIN, titre, prix,
prix barré, note « 4,5 sur 5 étoiles », nombre d'évaluations, photo m.media-amazon.com, livraison).
Les résultats sponsorisés sont écartés (AMAZON_NAV_SPONSORISES=1 pour les garder).
"""
from __future__ import annotations

import html as html_mod
import os
import re
from urllib.parse import quote_plus

from comparateur import navigateur
from comparateur.modele import Produit
from comparateur.sources.base import Source, entier, nombre

DOMAINE = "amazon.fr"
URL_RECHERCHE = "https://www.amazon.fr/s?k={q}"
PRET_JS = ("document.querySelectorAll('[data-component-type=\"s-search-result\"]').length >= 8"
           " || !!document.querySelector('.s-no-outline, .s-no-results-filler')"
           " && document.readyState === 'complete'")

_DEBUT = re.compile(r'<div\b[^>]*\bdata-component-type="s-search-result"[^>]*>')
_FIN = re.compile(r'data-component-type="s-pagination"|<div[^>]+class="[^"]*s-desktop-toolbar|'
                  r'id="rhf"|<!-- sp:end-feature:search-results')


def _texte(s: str) -> str:
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = html_mod.unescape(s).replace("\xa0", " ").replace("\u202f", " ")
    return re.sub(r"\s+", " ", s).strip()


def _attr(balise: str, nom: str) -> str | None:
    m = re.search(rf'\b{nom}="([^"]*)"', balise)
    return html_mod.unescape(m.group(1)) if m else None


def blocs(page: str) -> list[str]:
    """HTML de chaque résultat (du début de son bloc au début du suivant)."""
    debuts = [m.start() for m in _DEBUT.finditer(page or "")]
    out = []
    for i, d in enumerate(debuts):
        f = debuts[i + 1] if i + 1 < len(debuts) else None
        if f is None:
            m = _FIN.search(page, d)
            f = m.start() if m else min(len(page), d + 60_000)
        out.append(page[d:f])
    return out


def _image(bloc: str) -> str | None:
    m = re.search(r'<img\b[^>]*class="s-image"[^>]*>', bloc)
    if not m:
        return None
    balise = m.group(0)
    meilleure, densite = _attr(balise, "src"), 0.0
    for morceau in (_attr(balise, "srcset") or "").split(","):
        parts = morceau.strip().split()
        if len(parts) == 2 and parts[1].endswith("x"):
            try:
                d = float(parts[1][:-1])
            except ValueError:
                continue
            if d > densite:
                meilleure, densite = parts[0], d
    if meilleure and meilleure.startswith("//"):
        meilleure = "https:" + meilleure
    return meilleure if meilleure and meilleure.startswith("http") else None


def _prix_principal(bloc: str) -> float | None:
    for m in re.finditer(r'<span class="a-price"(?![^>]*data-a-strike)[^>]*>\s*<span class="a-offscreen">([^<]+)<', bloc):
        p = nombre(_texte(m.group(1)))
        if p and p > 0:
            return p
    m = re.search(r'class="a-price-whole">([\d\s.\u202f&nbsp;]+)<.*?class="a-price-fraction">(\d+)<', bloc, re.S)
    if m:
        entiere = re.sub(r"\D", "", html_mod.unescape(m.group(1)))
        if entiere:
            return float(f"{entiere}.{m.group(2)}")
    return None


def _prix_barre(bloc: str) -> float | None:
    m = re.search(r'<span class="a-price a-text-price"[^>]*data-a-strike="true"[^>]*>\s*'
                  r'<span class="a-offscreen">([^<]+)<', bloc)
    return nombre(_texte(m.group(1))) if m else None


def _titre(bloc: str) -> tuple[str, str | None]:
    """(titre, marque) : le h2 porteur d'aria-label est le titre ; un h2 « a-size-mini » seul = marque."""
    titre, marque = "", None
    for m in re.finditer(r"<h2\b([^>]*)>(.*?)</h2>", bloc, re.S):
        attrs, contenu = m.group(1), _texte(m.group(2))
        aria = _attr(attrs, "aria-label")
        if aria:
            titre = _texte(aria)
        elif "a-size-mini" in attrs and not titre and len(contenu) < 60:
            marque = contenu
        elif not titre:
            titre = contenu
    titre = re.sub(r"^(Publicité sponsorisée|Sponsorisé|Sponsored(?: Ad)?)\s*[-–:]\s*", "", titre).strip()
    if marque and titre == marque:
        marque = None
    return titre, marque


def _note(bloc: str) -> float | None:
    m = re.search(r"(\d(?:[.,]\d)?)\s*sur\s*5(?:&nbsp;|\s|\xa0)*étoiles", bloc)
    if not m:
        m = re.search(r"(\d(?:[.,]\d)?) out of 5 stars", bloc)
    n = nombre(m.group(1)) if m else None
    return n if n is not None and 0 <= n <= 5 else None


def _nb_avis(bloc: str) -> int | None:
    m = re.search(r'aria-label="([\d][^"<>]{0,24}?)(?:&nbsp;|\s|\xa0)*(?:évaluations?|ratings?)"', bloc)
    if not m:
        m = re.search(r's-underline-text">\(?([\d][^<()]{0,12})\)?<', bloc)
    if not m:
        return None
    v = html_mod.unescape(m.group(1)).replace("\xa0", "").replace("\u202f", "").replace(" ", "").lower()
    if "k" in v:
        return entier(v.replace(",", "."))
    return entier(re.sub(r"\D", "", v) or None)


def _ventes(bloc: str) -> int | None:
    m = re.search(r"Plus de ([\d\s.,]+(?:&nbsp;)?\s*k?)\s*achetés", bloc)
    if not m:
        return None
    v = html_mod.unescape(m.group(1)).replace("\xa0", "").replace(" ", "")
    return entier(v.replace(",", ".")) if "k" in v else entier(v.replace(".", ""))


def _livraison(bloc: str) -> str | None:
    m = re.search(r'data-cy="delivery-recipe"[^>]*>(.*?)(?:<div[^>]*data-cy="(?!delivery)|$)', bloc, re.S)
    if not m:
        return None
    t = _texte(m.group(1)[:3000])
    return t[:160] or None


def sponsorise(bloc: str) -> bool:
    tete = bloc[:1500]
    return ("AdHolder" in tete or "puis-sponsored-label" in bloc or "/sspa/click" in bloc
            or "Publicité sponsorisée" in bloc)


def convertir_html(page: str, garder_sponsorises: bool | None = None) -> list[Produit]:
    """HTML d'une page de résultats amazon.fr -> list[Produit]. Pur, testable hors ligne."""
    if garder_sponsorises is None:
        garder_sponsorises = os.environ.get("AMAZON_NAV_SPONSORISES") == "1"
    out, vus = [], set()
    for bloc in blocs(page):
        asin = _attr(bloc[:600], "data-asin") or ""
        if not re.fullmatch(r"[A-Z0-9]{10}", asin) or asin in vus:
            continue
        pub = sponsorise(bloc)
        if pub and not garder_sponsorises:
            continue
        titre, marque = _titre(bloc)
        prix = _prix_principal(bloc)
        if not titre or not prix:
            continue                       # sans prix affiché : indisponible ou « voir les options »
        vus.add(asin)
        barre = _prix_barre(bloc)
        if barre is not None and barre <= prix:
            barre = None
        extra = {"domaine": DOMAINE, "sponsorise": pub, "asin": asin, "lu_par": "navigateur"}
        if marque:
            extra["marque"] = marque
        liv = _livraison(bloc)
        if liv:
            extra["livraison"] = liv
        extra["prime"] = bool(re.search(r"a-icon-prime|aria-label=\"Amazon Prime\"", bloc))
        if barre:
            extra["remise_pct"] = round((1 - prix / barre) * 100)
        out.append(Produit(
            source="amazon_nav",
            id=asin,
            titre=titre,
            prix=prix,
            devise="EUR",
            url=f"https://www.amazon.fr/dp/{asin}",
            image=_image(bloc),
            prix_barre=barre,
            frais_livraison=None,   # le texte dépend de l'adresse détectée : gardé dans extra
            note=_note(bloc),
            nb_avis=_nb_avis(bloc),
            nb_ventes=_ventes(bloc),
            vendeur="Amazon.fr",
            extra=extra,
        ))
    return out


class AmazonNav(Source):
    nom = "amazon_nav"
    autorisee_en_production = False   # navigateur local : usage personnel seulement
    libelle = "Amazon.fr"
    variables_env = ()   # active par défaut ; NAVIGATEUR_SOURCES restreint / coupe
    inscription = ""
    cout = "gratuit"
    marches = ("fr",)
    langue = "fr"
    delai = 20

    def disponible(self) -> bool:
        return navigateur.source_active(self.nom)

    def manquantes(self) -> list[str]:
        return [] if self.disponible() else ["NAVIGATEUR_SOURCES (la liste ne contient pas cette source)"]

    def rechercher(self, requete: str, limite: int = 20) -> list[Produit]:
        requete = (requete or "").strip()[:100]
        if not requete:
            return []
        if not navigateur.autorisee(self.nom):   # alimentée par l'extension seulement
            return navigateur.fusionner_cache(self.nom, requete, [])
        res = navigateur.charger("amazon", URL_RECHERCHE.format(q=quote_plus(requete)), PRET_JS,
                                 attente_s=8)
        return navigateur.fusionner_cache(self.nom, requete, convertir_html(res["html"])[:limite])
