"""Alibaba.com — page publique de résultats par mot-clé, lue par le navigateur local.

Active par défaut (NAVIGATEUR_SOURCES restreint la liste, « aucune » la coupe ; reste visible si
l'extension de collecte l'a alimentée récemment). Règles strictes (aucune résolution de captcha ni du curseur
Alibaba, aucun camouflage du navigateur, faible volume, arrêt + pause 30 min sur vérification) :
voir comparateur/navigateur.py et docs/sources/navigateur.md.

Page lue : https://french.alibaba.com/g/<mots-cles>.html (où mène www.alibaba.com/showroom/<q>.html) —
la page publique par mot-clé, autorisée par le robots.txt d'Alibaba (« Allow: /g/ », « Allow:
/showroom/ »), en français et en euros. La recherche /trade/search est, elle, interdite par ce même
robots.txt (« Disallow: /trade/ ») et renvoie le curseur anti-robot : on ne l'utilise pas.

Lecture du JSON embarqué `window._PAGE_DATA_` (products.items) : titre, fourchette de prix (palier le
plus bas -> prix), MOQ -> quantite_min, fournisseur (nom, années, pays, note de la boutique) ->
note_vendeur, photo s.alicdn.com / sc04.alicdn.com. La note est celle du FOURNISSEUR
(extra["note_de"] = "fournisseur"), comme pour la source alibaba.
"""
from __future__ import annotations

import html as html_mod
import json
import re
import unicodedata
from urllib.parse import quote, quote_plus

from comparateur import navigateur
from comparateur.modele import Produit
from comparateur.sources.alibaba import note_fournisseur
from comparateur.sources.base import Source, entier, nombre

DOMAINE = "alibaba.com"
URL_RECHERCHE = "https://french.alibaba.com/g/{slug}.html"
# Page de recherche complète (toutes requêtes) : en secours quand la page /g/ n'existe pas ou est vide
URL_RECHERCHE_LIBRE = "https://www.alibaba.com/trade/search?SearchText={q}"
PRET_JS_LIBRE = "document.querySelectorAll('.fy26-product-card-wrapper, .searchx-product-e-title').length > 5"
PRET_JS = "typeof window._PAGE_DATA_ !== 'undefined' && !!window._PAGE_DATA_"
_SYMBOLES = (("€", "EUR"), ("US$", "USD"), ("$", "USD"), ("FCFA", "XOF"), ("CFA", "XOF"), ("£", "GBP"),
             ("¥", "CNY"))


def slug(requete: str) -> str:
    """'Écouteurs Bluetooth' -> 'ecouteurs-bluetooth' (forme des URL /g/ d'Alibaba)."""
    t = unicodedata.normalize("NFKD", (requete or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    mots = re.findall(r"[^\W_]+", t)
    return quote("-".join(mots)[:80], safe="-")


def donnees_page(page: str) -> dict | None:
    """Objet `window._PAGE_DATA_` de la page, ou None. Pur."""
    m = re.search(r"window\._PAGE_DATA_\s*=\s*", page or "")
    if not m:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(page, m.end())
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


def _devise(texte: str, defaut: str = "EUR") -> str:
    for sym, code in _SYMBOLES:
        if sym in (texte or ""):
            return code
    m = re.search(r"\b(EUR|USD|XOF|CNY|GBP)\b", texte or "")
    return m.group(1) if m else defaut


def fourchette(texte) -> tuple[float | None, float | None]:
    """'3,78-4,46 €' -> (3.78, 4.46) ; '3,15 €' -> (3.15, None)."""
    if not texte:
        return None, None
    morceaux = [nombre(x) for x in re.split(r"\s*[-–~]\s*", str(texte)) if re.search(r"\d", x)]
    morceaux = [x for x in morceaux if x and x > 0]
    if not morceaux:
        return None, None
    bas, haut = min(morceaux), max(morceaux)
    return bas, (haut if haut > bas else None)


def _https(u) -> str | None:
    if not u or not isinstance(u, str):
        return None
    if u.startswith("//"):
        u = "https:" + u
    return u if u.startswith("http") else None


def _url_produit(it: dict) -> str | None:
    for cle in ("action", "buttonUrl", "url"):
        u = _https(it.get(cle))
        if u and "/product-detail/" in u:
            u = u.split("?")[0]
            return re.sub(r"^https://[a-z]+\.alibaba\.com/", "https://www.alibaba.com/", u)
    return None


def convertir_json(data: dict) -> list[Produit]:
    """Objet _PAGE_DATA_ -> list[Produit]. Pur. Les annonces payantes (ad / p4p) sont écartées."""
    items = (((data or {}).get("products") or {}).get("items")) or []
    out, vus = [], set()
    for it in items:
        if not isinstance(it, dict) or it.get("ad") or it.get("p4p") or it.get("newAd"):
            continue
        if (it.get("itemType") or "normal") != "normal":
            continue
        pid = str(it.get("id") or "").strip()
        titre = re.sub(r"\s+", " ", (it.get("title") or "")).strip()
        url = _url_produit(it)
        if not pid or not titre or not url or pid in vus:
            continue
        texte_prix = it.get("promotionPrice") or it.get("price")
        bas, haut = fourchette(texte_prix)
        if not bas:
            continue
        vus.add(pid)
        devise = _devise(str(texte_prix))
        barre_bas = fourchette(it.get("price"))[0] if it.get("promotionPrice") else None
        moq = entier(it.get("moq")) or 1
        s = it.get("supplier") or {}
        r = it.get("review") or {}
        note = nombre(r.get("score"))
        nb = entier(r.get("count"))
        verifie = bool(it.get("productAuthTags"))   # badges de certification affichés sur la carte
        signaux = {"rating": note, "reviews": nb, "years_on_platform": s.get("years")}
        if verifie:
            signaux["is_verified"] = True
        if s.get("tradeAssurance") is not None:
            signaux["has_trade_assurance"] = bool(s.get("tradeAssurance"))
        extra = {
            "domaine": DOMAINE, "lu_par": "navigateur", "note_de": "fournisseur" if note is not None else None,
            "prix_texte": texte_prix, "moq_texte": it.get("moq"), "annees_fournisseur": s.get("years"),
            "pays_fournisseur": s.get("country"), "verifie": verifie,
            "boutique_fournisseur": _https(s.get("href")),
        }
        if haut:
            extra["prix_min"], extra["prix_max"] = bas, haut
        if it.get("discount"):
            extra["remise_texte"] = it["discount"]
        if it.get("bbProductTag"):
            extra["etiquettes"] = list(it["bbProductTag"])[:6]
        out.append(Produit(
            source="alibaba_nav",
            id=pid,
            titre=titre,
            prix=bas,
            devise=devise,
            url=url,
            image=_https(it.get("image") or it.get("productImage")),
            prix_barre=barre_bas if barre_bas and barre_bas > bas else None,
            frais_livraison=None,
            note=note if note and 0 < note <= 5 else None,
            nb_avis=nb,
            nb_ventes=entier(s.get("orderCount")),
            vendeur=(s.get("name") or "").strip() or None,
            note_vendeur=note_fournisseur(signaux),
            quantite_min=moq,
            extra=extra,
        ))
    return out


def convertir_html(page: str) -> list[Produit]:
    """HTML d'une page Alibaba par mot-clé -> list[Produit]. Pur, testable hors ligne."""
    return convertir_json(donnees_page(page) or {})


def _texte(fragment: str) -> str:
    t = re.sub(r"<[^>]+>", " ", fragment or "")
    return re.sub(r"\s+", " ", html_mod.unescape(t)).strip()


def _premier(motif: str, texte: str, groupe: int = 1) -> str | None:
    m = re.search(motif, texte, re.S)
    return m.group(groupe) if m else None


def convertir_recherche_html(page: str) -> list[Produit]:
    """HTML de la page de recherche www.alibaba.com/trade/search -> list[Produit]. Pur.
    Les annonces payantes (is_ad / is_p4p) sont écartées."""
    out, vus = [], set()
    for carte in (page or "").split("fy26-product-card-wrapper")[1:]:
        offre = html_mod.unescape(_premier(r'data-aplus-auto-offer="([^"]*)"', carte) or "")
        if "is_ad=true" in offre or "is_p4p=true" in offre:
            continue
        lien = _premier(r'href="((?:https:)?//[a-z]+\.alibaba\.com/product-detail/[^"?]+)', carte)
        if not lien:
            continue
        url = re.sub(r"^(?:https:)?//[a-z]+\.alibaba\.com/", "https://www.alibaba.com/", lien)
        pid = _premier(r"productId=(\d+)", offre) or _premier(r"_(\d{6,})\.html", url)
        titre = _texte(_premier(r'class="searchx-product-e-title"[^>]*>(.*?)</h2>', carte) or "")
        texte_prix = _texte(_premier(r'searchx-product-price-price-main"[^>]*>(.*?)</div>', carte) or "")
        bas, haut = fourchette(texte_prix)
        if not pid or not titre or not bas or pid in vus:
            continue
        vus.add(pid)
        image = _premier(r'<img src="([^"]+)" class="searchx-product-e-slider__img', carte)
        moq_texte = _texte(_premier(r'class="searchx-moq"[^>]*>(.*?)</div>', carte) or "")
        vendeur = _texte(_premier(r'class="searchx-product-e-company"[^>]*>(.*?)</a>', carte) or "") or None
        note = nombre(_premier(r'searchx-review-score">([\d.,]+)<', carte))
        nb = entier(_premier(r"searchx-review-score\">[\d.,]+</span>/5\.0</span><span>\((\d[\d\s.,]*)\)", carte))
        annees = entier(_premier(r'searchx-product-e-supplier__year"[^>]*><span>(\d+)', carte))
        verifie = "searchx-product-e-certification" in carte
        signaux = {"rating": note, "reviews": nb, "years_on_platform": annees}
        if verifie:
            signaux["is_verified"] = True
        extra = {"domaine": DOMAINE, "lu_par": "navigateur", "page": "recherche",
                 "note_de": "fournisseur" if note is not None else None, "prix_texte": texte_prix,
                 "moq_texte": moq_texte or None, "annees_fournisseur": annees, "verifie": verifie}
        if haut:
            extra["prix_min"], extra["prix_max"] = bas, haut
        out.append(Produit(
            source="alibaba_nav", id=pid, titre=titre, prix=bas, devise=_devise(texte_prix), url=url,
            image=_https(image), frais_livraison=None,
            note=note if note and 0 < note <= 5 else None, nb_avis=nb, vendeur=vendeur,
            note_vendeur=note_fournisseur(signaux), quantite_min=entier(moq_texte) or 1, extra=extra,
        ))
    return out


class AlibabaNav(Source):
    nom = "alibaba_nav"
    autorisee_en_production = False   # navigateur local : usage personnel seulement
    libelle = "Alibaba.com"
    variables_env = ()   # active par défaut ; NAVIGATEUR_SOURCES restreint / coupe
    inscription = ""
    cout = "gratuit"
    marches = ("fr",)
    langue = "fr"
    delai = 45

    def disponible(self) -> bool:
        return navigateur.source_active(self.nom)

    def manquantes(self) -> list[str]:
        return [] if self.disponible() else ["NAVIGATEUR_SOURCES (la liste ne contient pas cette source)"]

    def rechercher(self, requete: str, limite: int = 20) -> list[Produit]:
        requete = (requete or "").strip()[:100]
        s = slug(requete)
        if not s:
            return []
        if not navigateur.autorisee(self.nom):   # alimentée par l'extension seulement
            return navigateur.fusionner_cache(self.nom, requete, [])
        url = URL_RECHERCHE.format(slug=s)
        res = navigateur.charger("alibaba", url, PRET_JS, attente_s=8)
        produits = convertir_html(res["html"])
        if not produits:
            # pas de page /g/ pour ces mots (ou page vide) : la vraie page de recherche d'Alibaba
            res = navigateur.charger("alibaba", URL_RECHERCHE_LIBRE.format(q=quote_plus(requete)),
                                     PRET_JS_LIBRE, attente_s=12)
            produits = convertir_recherche_html(res["html"])
        return navigateur.fusionner_cache(self.nom, requete, produits[:limite])
