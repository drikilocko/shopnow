"""Boutiques Shopify (FR) : API publique « Predictive Search » des vitrines Shopify.

Chaque boutique Shopify expose, sans clé ni compte, `GET /search/suggest.json?q=...&resources[type]=product`
(l'API que les thèmes utilisent pour la barre de recherche). Prix en décimal (« 25.99 ») dans la devise
de la vitrine, photo hébergée par la boutique sur cdn.shopify.com.
Doc : https://shopify.dev/docs/api/ajax/reference/predictive-search
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import requests
from requests.adapters import HTTPAdapter

from comparateur.modele import Produit
from comparateur.sources.base import UA, Source, nombre

FICHIER_BOUTIQUES = Path(__file__).with_name("boutiques_shopify.json")
DELAI_BOUTIQUE = 3.0     # secondes par boutique
DELAI_GLOBAL = 4.0       # secondes pour l'ensemble
PAUSE_BLOCAGE = 3600     # boutique ignorée 1 h après 429 / 403 / page de contrôle
PAR_BOUTIQUE = 10        # maximum de resources[limit] accepté par Shopify
PRIX_MAX = 100_000.0     # au-delà : prix « bouche-trou » (ex. 9999999.99 pour un produit non vendu)
_SUIVI = {"_pos", "_psq", "_psid", "_ss", "_sid"}   # paramètres de suivi ajoutés par la recherche
MAX_BOUTIQUES = 16       # boutiques interrogées par recherche (SHOPIFY_MAX_BOUTIQUES)
PAUSE_GLOBALE = 900      # 15 min sans aucun appel si plusieurs boutiques répondent 429 en même temps
SEUIL_GLOBAL = 3         # (Shopify limite par adresse IP sur toute sa plateforme, pas par boutique)

# Mots de la requête -> catégories de boutiques à interroger (racines sans accents, comparées en préfixe)
MOTS_CATEGORIES = {
    "coques": ["coque", "etui", "housse", "protection", "verre", "iphone", "samsung", "galaxy", "pixel", "magsafe"],
    "electronique": ["chargeur", "cable", "batterie", "powerbank", "usb", "hub", "adaptateur", "camera",
                     "iphone", "samsung", "magsafe", "station", "alarme", "aspirateur", "sonnette"],
    "chargeurs": ["chargeur", "batterie", "powerbank", "magsafe"],
    "audio": ["ecouteur", "casque", "enceinte", "airpods", "audio", "oreillette", "earbuds", "bluetooth", "son"],
    "mode": ["robe", "jupe", "pantalon", "jean", "chemise", "pull", "veste", "manteau", "tshirt", "t", "sweat",
             "short", "blouson", "polo", "chaussette", "culotte", "slip", "boxer", "pyjama", "vetement", "top",
             "gilet", "doudoune", "parka", "impermeable", "cardigan", "lin", "laine", "coton"],
    "chaussures": ["chaussure", "basket", "sneaker", "bottine", "botte", "sandale", "mocassin", "ballerine",
                   "espadrille", "tennis", "derby"],
    "sacs": ["sac", "cabas", "pochette", "sacoche", "valise", "bagage", "tote", "banane", "portefeuille", "trousse"],
    "accessoires": ["montre", "lunette", "bonnet", "echarpe", "casquette", "bijou", "ceinture", "portefeuille"],
    "maison": ["lampe", "luminaire", "suspension", "applique", "vase", "coussin", "bougie", "deco", "plaid",
               "tapis", "assiette", "tasse", "mug", "miroir", "linge", "rideau", "bol", "verre"],
    "luminaires": ["lampe", "luminaire", "suspension", "applique", "lampadaire", "ampoule", "veilleuse", "abat"],
    "beaute": ["creme", "serum", "shampo", "savon", "deodorant", "maquillage", "vernis", "rouge", "parfum",
               "soin", "cosmetique", "gel", "dentifrice", "baume", "huile", "mascara", "ongle", "visage",
               "cheveux", "trousse"],
    "sport": ["sport", "running", "legging", "brassiere", "velo", "cyclisme", "yoga", "fitness", "maillot",
              "gourde", "training", "course"],
    "enfants": ["bebe", "enfant", "naissance", "couche", "doudou", "peluche", "jouet", "biberon", "fille",
                "garcon", "kid", "puericulture"],
    "jouets": ["jouet", "peluche", "doudou", "poupee", "jeu", "souris"],
}


def _sans_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def _mots(requete: str) -> list[str]:
    """Racines (4 premières lettres) des mots significatifs : 'écouteurs' -> 'ecou'."""
    return [m[:4] for m in re.findall(r"[a-z0-9]+", _sans_accents(requete or "")) if len(m) >= 3]


def _pertinent(p: dict, racines: list[str]) -> bool:
    if not racines:
        return True
    tags = p.get("tags") or []
    texte = _sans_accents(" ".join([str(p.get("title") or ""), str(p.get("type") or ""),
                                    str(p.get("vendor") or ""), " ".join(map(str, tags))]))
    return any(r in texte for r in racines)


def categories_de(requete: str) -> set[str]:
    """Catégories de boutiques concernées par la requête ('écouteurs sans fil' -> {'audio'})."""
    mots = re.findall(r"[a-z0-9]+", _sans_accents(requete or ""))
    cats = set()
    for cat, cles in MOTS_CATEGORIES.items():
        for m in mots:
            if any((len(c) >= 3 and m.startswith(c[:5])) or (len(m) >= 4 and c.startswith(m)) or m == c
                   for c in cles):
                cats.add(cat)
                break
    return cats


def choisir_boutiques(boutiques: list[dict], requete: str, maximum: int = MAX_BOUTIQUES) -> list[dict]:
    """Boutiques dont une catégorie correspond à la requête ; sinon (requête inconnue) toutes.
    Au plus `maximum` : chaque recherche reste à quelques appels légers. Les boutiques ajoutées
    par SHOPIFY_BOUTIQUES sans catégorie sont toujours interrogées."""
    cats = categories_de(requete)
    if cats:
        choix = [b for b in boutiques if not b["categories"] or cats & set(b["categories"])]
    else:
        choix = list(boutiques)
    if len(choix) > maximum:
        # les boutiques qui couvrent le plus de catégories demandées passent d'abord (tri stable)
        choix.sort(key=lambda b: -len(cats & set(b["categories"])))
        choix = choix[:maximum]
    return choix


def _boutique(b) -> dict:
    if isinstance(b, str):
        b = {"domaine": b}
    dom = (b.get("domaine") or "").strip().lower()
    dom = re.sub(r"^https?://", "", dom).strip("/")
    chemin = b.get("chemin") or ""
    if "/" in dom:
        dom, reste = dom.split("/", 1)
        chemin = chemin or "/" + reste
    chemin = ("/" + chemin.strip("/")) if chemin.strip("/") else ""
    return {"domaine": dom, "chemin": chemin, "nom": b.get("nom") or dom.removeprefix("www."),
            "categories": list(b.get("categories") or []), "devise": b.get("devise") or "EUR"}


def _url_produit(url: str, domaine: str) -> str | None:
    if not url:
        return None
    if url.startswith("//"):
        url = "https:" + url
    elif url.startswith("/"):
        url = f"https://{domaine}{url}"
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        return None
    q = [(k, v) for k, v in parse_qsl(parts.query) if k not in _SUIVI]
    return urlunsplit(("https", parts.netloc, parts.path, urlencode(q), ""))


def _image(p: dict, domaine: str) -> str | None:
    url = p.get("image") or (p.get("featured_image") or {}).get("url")
    if not url or not isinstance(url, str):
        return None
    if url.startswith("//"):
        url = "https:" + url
    elif url.startswith("/"):
        url = f"https://{domaine}{url}"
    elif url.startswith("http:"):
        url = "https:" + url[5:]
    hote = urlsplit(url).hostname or ""
    # Le CDN Shopify redimensionne avec ?width= (aussi sur /cdn/shop/ servi par le domaine de la boutique)
    if (hote.endswith("cdn.shopify.com") or "/cdn/shop/" in url) and "width=" not in url:
        url += ("&" if "?" in url else "?") + "width=400"
    return url


def _prix(v) -> float | None:
    """suggest.json donne des chaînes décimales ('25.99') ; /products/x.js donne des centimes (2599)."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, int):
        return v / 100
    return nombre(v)


def convertir(donnees: dict, boutique, requete: str | None = None) -> list[Produit]:
    """Réponse JSON de /search/suggest.json -> list[Produit]. Pur, testable hors ligne.

    Les produits indisponibles, sans prix ou à prix « bouche-trou » sont écartés. Si `requete` est donnée,
    les produits dont ni le titre, ni le type, ni la marque, ni les tags ne contiennent un mot de la requête
    sont écartés (la recherche prédictive de certaines boutiques est très floue).
    """
    b = _boutique(boutique)
    res = ((donnees or {}).get("resources") or {}).get("results") or {}
    racines = _mots(requete) if requete else []
    out: list[Produit] = []
    for p in res.get("products") or []:
        if not isinstance(p, dict) or p.get("available") is False:
            continue
        prix = _prix(p.get("price") if p.get("price") is not None else p.get("price_min"))
        url = _url_produit(p.get("url") or (f"{b['chemin']}/products/{p['handle']}" if p.get("handle") else ""),
                           b["domaine"])
        if prix is None or prix <= 0 or prix >= PRIX_MAX or not url or not _pertinent(p, racines):
            continue
        barre = _prix(p.get("compare_at_price_min"))
        if not barre or barre <= prix:
            barre = None
        pmin, pmax = _prix(p.get("price_min")), _prix(p.get("price_max"))
        extra = {"boutique": b["nom"], "domaine": b["domaine"], "categories": b["categories"]}
        if p.get("vendor"):
            extra["marque"] = p["vendor"]
        if p.get("type"):
            extra["type"] = p["type"]
        if pmin is not None and pmax is not None and pmax > pmin:
            extra["prix_min"], extra["prix_max"] = pmin, pmax
        if barre:
            extra["remise_pct"] = round((1 - prix / barre) * 100)
        out.append(Produit(
            source="shopify",
            id=f"{b['domaine']}:{p.get('id') or p.get('handle')}",
            titre=(p.get("title") or "").strip() or "(sans titre)",
            prix=prix,
            devise=b["devise"],
            url=url,
            image=_image(p, b["domaine"]),
            prix_barre=barre,
            frais_livraison=None,     # non exposé par la vitrine
            note=None,                # Shopify n'a pas d'avis natifs
            vendeur=b["nom"],
            extra=extra,
        ))
    return out


def charger_boutiques() -> list[dict]:
    try:
        data = json.loads(FICHIER_BOUTIQUES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    liste = [_boutique(b) for b in data.get("boutiques") or []]
    connus = {b["domaine"] for b in liste}
    for d in (os.environ.get("SHOPIFY_BOUTIQUES") or "").split(","):
        if d.strip():
            b = _boutique(d)
            if b["domaine"] and b["domaine"] not in connus:
                b["ajoutee"] = True          # pas vérifiée à la main : robots.txt contrôlé à l'usage
                liste.append(b)
                connus.add(b["domaine"])
    return [b for b in liste if b["domaine"]]


class Blocage(Exception):
    """La boutique refuse (429 / 403 / page anti-robot) : on la laisse tranquille un moment."""


class Shopify(Source):
    nom = "shopify"
    libelle = "Boutiques Shopify (FR)"
    variables_env = ()
    cout = "gratuit"
    marches = ("fr",)
    langue = "fr"
    delai = 5

    def __init__(self) -> None:
        self._verrou = threading.Lock()
        self._pause: dict[str, float] = {}      # domaine -> fin de la pause (time.time())
        self._robots: dict[str, bool] = {}      # domaine ajouté par env -> /search autorisé ?
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": UA, "Accept": "application/json"})
        ad = HTTPAdapter(pool_connections=64, pool_maxsize=64, max_retries=0)
        self._session.mount("https://", ad)
        self._pool = ThreadPoolExecutor(max_workers=24, thread_name_prefix="shopify")
        self.dernier_bilan: dict = {}
        self._pause_globale = 0.0

    def _en_pause(self, dom: str) -> bool:
        with self._verrou:
            return self._pause.get(dom, 0) > time.time()

    def _pauser(self, dom: str) -> None:
        with self._verrou:
            self._pause[dom] = time.time() + PAUSE_BLOCAGE

    def _robots_ok(self, b: dict) -> bool:
        dom = b["domaine"]
        if dom in self._robots:
            return self._robots[dom]
        ok = True
        try:
            r = self._session.get(f"https://{dom}/robots.txt", timeout=DELAI_BOUTIQUE)
            if r.status_code == 200:
                rp = RobotFileParser()
                rp.parse(r.text.splitlines())
                ok = rp.can_fetch(UA, f"https://{dom}{b['chemin']}/search/suggest.json")
        except requests.RequestException:
            pass
        self._robots[dom] = ok
        return ok

    def _interroger(self, b: dict, requete: str) -> list[Produit]:
        if b.get("ajoutee") and not self._robots_ok(b):
            return []
        r = self._session.get(
            f"https://{b['domaine']}{b['chemin']}/search/suggest.json",
            params={"q": requete, "resources[type]": "product", "resources[limit]": str(PAR_BOUTIQUE),
                    "resources[options][unavailable_products]": "hide"},
            timeout=DELAI_BOUTIQUE,
        )
        if r.status_code in (403, 429, 503):
            raise Blocage(r.status_code)
        r.raise_for_status()
        if "json" not in (r.headers.get("content-type") or ""):
            raise Blocage("réponse non JSON (page de contrôle ?)")
        return convertir(r.json(), b, requete)

    def _tache(self, b: dict, requete: str):
        t = time.time()
        try:
            return self._interroger(b, requete), None, time.time() - t
        except Blocage as e:
            self._pauser(b["domaine"])
            return [], f"bloquée ({e}), pause 1 h", time.time() - t
        except (requests.RequestException, ValueError) as e:
            return [], type(e).__name__, time.time() - t

    def rechercher(self, requete: str, limite: int = 20) -> list[Produit]:
        requete = (requete or "").strip()[:100]
        if not requete:
            return []
        debut = time.time()
        if self._pause_globale > debut:
            self.dernier_bilan = {"interrogees": 0, "pause_globale_jusqua": self._pause_globale}
            return []
        try:
            maxi = int(os.environ.get("SHOPIFY_MAX_BOUTIQUES") or MAX_BOUTIQUES)
        except ValueError:
            maxi = MAX_BOUTIQUES
        boutiques = choisir_boutiques([b for b in charger_boutiques() if not self._en_pause(b["domaine"])],
                                      requete, maxi)
        futurs = {self._pool.submit(self._tache, b, requete): b for b in boutiques}
        faits, _ = wait(futurs, timeout=DELAI_GLOBAL)
        par_boutique: list[list[Produit]] = []
        bilan = {"interrogees": len(boutiques), "repondu": 0, "avec_produits": 0, "erreurs": {}}
        for f, b in futurs.items():
            if f not in faits:
                f.cancel()
                bilan["erreurs"][b["domaine"]] = "trop lente"
                continue
            prods, err, _ = f.result()
            if err:
                bilan["erreurs"][b["domaine"]] = err
                continue
            bilan["repondu"] += 1
            if prods:
                bilan["avec_produits"] += 1
                par_boutique.append(prods)
        if sum(1 for e in bilan["erreurs"].values() if "429" in e) >= SEUIL_GLOBAL:
            self._pause_globale = time.time() + PAUSE_GLOBALE
            bilan["pause_globale_s"] = PAUSE_GLOBALE
        # Tour de rôle entre boutiques (celles qui ont le plus de produits pertinents d'abord) :
        # aucune ne monopolise la liste
        par_boutique.sort(key=len, reverse=True)
        out: list[Produit] = []
        i = 0
        while len(out) < limite and any(i < len(l) for l in par_boutique):
            out.extend(l[i] for l in par_boutique if i < len(l))
            i += 1
        bilan["duree_s"] = round(time.time() - debut, 2)
        self.dernier_bilan = bilan
        return out[:limite]
