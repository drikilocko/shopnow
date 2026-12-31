"""Boutiques indépendantes WooCommerce (FR) : « Store API » publique des vitrines WooCommerce.

WooCommerce (WordPress) expose sans clé ni compte `GET /wp-json/wc/store/v1/products?search=...`
(l'API que les blocs du thème utilisent pour afficher le catalogue ; anciennes versions :
`/wp-json/wc/store/products`). Prix en entiers dans l'unité mineure de la devise
(`"4700"` + `currency_minor_unit: 2` = 47,00 €), photo hébergée par la boutique elle-même.
Doc : https://developer.woocommerce.com/docs/apis/store-api/resources-endpoints/products/

PrestaShop n'est pas intégré : sa recherche JSON publique (`controller=search&ajax=1`) est interdite
par le robots.txt par défaut de PrestaShop (`Disallow: /*controller=search`). Voir docs/sources/woocommerce.md.
"""
from __future__ import annotations

import html
import json
import os
import re
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from requests.utils import requote_uri

from comparateur.modele import Produit
from comparateur.sources.base import UA, Source, entier, nombre

FICHIER_BOUTIQUES = Path(__file__).with_name("boutiques_woocommerce.json")
ROUTES = ("/wp-json/wc/store/v1/products", "/wp-json/wc/store/products")
DELAI_BOUTIQUE = 3.0     # secondes par boutique
DELAI_GLOBAL = 4.0       # secondes pour l'ensemble des boutiques
PAUSE_BLOCAGE = 3600     # boutique ignorée 1 h après 429 / 403 / page de contrôle
PAR_BOUTIQUE = 10
PRIX_MAX = 100_000.0
ENTETES = {"User-Agent": UA, "Accept": "application/json"}

_BALISES = re.compile(r"<[^>]+>")


class _AdaptateurTLS(HTTPAdapter):
    """Un seul contexte TLS pour toutes les boutiques.

    Charger le magasin de certificats coûte ~0,35 s de CPU sous Windows, et requests le recharge à
    chaque nouvelle connexion (cert_verify -> ca_certs). Pour ~30 boutiques en parallèle (GIL), cela
    dépassait à lui seul le délai de 4 s de la première recherche. Ici : chargé une fois, vérification
    du certificat toujours obligatoire (CERT_REQUIRED + nom d'hôte).
    """
    _ctx = None
    _verrou_ctx = threading.Lock()

    @classmethod
    def contexte(cls):
        with cls._verrou_ctx:
            if cls._ctx is None:
                import ssl
                try:
                    import certifi
                    cls._ctx = ssl.create_default_context(cafile=certifi.where())
                except ImportError:
                    cls._ctx = ssl.create_default_context()
            return cls._ctx

    def init_poolmanager(self, *args, **kw):
        kw["ssl_context"] = self.contexte()
        return super().init_poolmanager(*args, **kw)

    def cert_verify(self, conn, url, verify, cert):
        super().cert_verify(conn, url, verify, cert)
        if verify is True:              # certificats déjà dans le contexte partagé : pas de rechargement
            conn.ca_certs = None
            conn.ca_cert_dir = None


# --------------------------------------------------------------------------- conversion (pure)
def _texte(v) -> str:
    """Retire balises et entités HTML (« Robe &#8211; lin » -> « Robe – lin »)."""
    s = html.unescape(_BALISES.sub(" ", str(v or "")))
    return " ".join(s.replace("\u200b", "").split())


def _montant(v, mineur: int) -> float | None:
    """'4700' avec 2 décimales -> 47.0 ; None si absent ou illisible."""
    if v in (None, ""):
        return None
    try:
        return round(int(str(v).strip()) / (10 ** mineur), 2)
    except ValueError:
        f = nombre(v)
        return None if f is None else round(f / (10 ** mineur), 2)


def _domaine(boutique: dict) -> str:
    d = (boutique.get("domaine") or "").strip().lower()
    d = re.sub(r"^https?://", "", d).split("/")[0]
    return d[4:] if d.startswith("www.") else d


def _image(p: dict) -> str | None:
    for im in p.get("images") or []:
        if isinstance(im, dict):
            u = im.get("src") or im.get("thumbnail")
            if u and str(u).startswith(("http://", "https://")):
                return requote_uri(str(u).strip())   # certains noms de fichiers contiennent des espaces / U+200B
    return None


def convertir(donnees: list, boutique: dict) -> list[Produit]:
    """Réponse JSON de /wc/store/v1/products -> list[Produit]. Pur, testable hors ligne.

    `boutique` : {"domaine": "maboutique.fr", "nom": "Ma Boutique", ...}. Les produits en rupture,
    sans prix ou à 0 € sont écartés.
    """
    dom = _domaine(boutique)
    nom_boutique = boutique.get("nom") or dom
    out: list[Produit] = []
    for p in donnees if isinstance(donnees, list) else []:
        if not isinstance(p, dict) or p.get("is_in_stock") is False:
            continue
        prix_obj = p.get("prices") or {}
        mineur = entier(prix_obj.get("currency_minor_unit"))
        mineur = 2 if mineur is None else mineur
        plage = prix_obj.get("price_range") or {}
        prix = _montant(prix_obj.get("price"), mineur)
        if prix is None and plage:
            prix = _montant(plage.get("min_amount"), mineur)
        url = p.get("permalink")
        titre = _texte(p.get("name"))
        if not prix or prix <= 0 or prix > PRIX_MAX or not url or not titre:
            continue
        devise = (prix_obj.get("currency_code") or "EUR").upper()

        regulier = _montant(prix_obj.get("regular_price"), mineur)
        prix_barre = regulier if regulier and regulier > prix else None

        note = nombre(p.get("average_rating"))
        nb_avis = entier(p.get("review_count")) or 0

        extra = {
            "boutique": nom_boutique,
            "domaine": dom,
            "plateforme": "woocommerce",
            "categories": [_texte(c.get("name")) for c in p.get("categories") or [] if isinstance(c, dict)],
        }
        if boutique.get("categories"):
            extra["rayons_boutique"] = list(boutique["categories"])
        if plage and plage.get("min_amount") != plage.get("max_amount"):
            extra["prix_a_partir_de"] = True
            haut = _montant(plage.get("max_amount"), mineur)
            if haut:
                extra["prix_max"] = haut
        if p.get("on_sale") and prix_barre:
            extra["remise_pct"] = round((1 - prix / prix_barre) * 100)
        if p.get("type") == "external":   # fiche vitrine qui renvoie vers le site de la marque
            lien = ((p.get("add_to_cart") or {}).get("url") or "").replace("&#038;", "&")
            if lien.startswith("http"):
                extra["lien_marque"] = lien
        if p.get("sku"):
            extra["sku"] = str(p["sku"])

        out.append(Produit(
            source="woocommerce",
            id=f"{dom}:{p.get('id')}",
            titre=titre,
            prix=prix,
            devise=devise,
            url=url,
            image=_image(p),
            prix_barre=prix_barre,
            frais_livraison=None,       # la Store API ne donne pas la livraison sans panier
            note=note if nb_avis > 0 and note and 0 < note <= 5 else None,
            nb_avis=nb_avis if nb_avis > 0 else None,
            vendeur=nom_boutique,
            extra=extra,
        ))
    return out


# --------------------------------------------------------------------------- pertinence
def _plat(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def _mots(s: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", _plat(s))


def pertinent(p: Produit, requete: str) -> bool:
    """Chaque mot de la requête (≥ 3 lettres, pluriel retiré) commence un mot du titre ou d'une catégorie.

    La recherche WooCommerce cherche aussi dans les descriptions (« robe » trouve des dragées
    « robe ivoire ») : ce filtre garde les produits dont le nom correspond vraiment.
    """
    termes = [m[:-1] if len(m) > 3 and m.endswith(("s", "x")) else m for m in _mots(requete) if len(m) >= 3]
    if not termes:
        return True
    mots = _mots(p.titre + " " + " ".join(p.extra.get("categories") or []))
    return all(any(w.startswith(t) for w in mots) for t in termes)


# --------------------------------------------------------------------------- boutiques
def charger_boutiques() -> list[dict]:
    """Liste du fichier JSON + WOOCOMMERCE_BOUTIQUES="dom1.fr,dom2.fr|Nom affiché"."""
    try:
        liste = json.loads(FICHIER_BOUTIQUES.read_text(encoding="utf-8")).get("boutiques", [])
    except (OSError, ValueError):
        liste = []
    liste = [b for b in liste if isinstance(b, dict) and b.get("domaine")
             and b.get("type", "woocommerce") == "woocommerce" and b.get("actif", True)]
    vus = {_domaine(b) for b in liste}
    for brut in (os.environ.get("WOOCOMMERCE_BOUTIQUES") or "").split(","):
        dom, _, nom = brut.strip().partition("|")
        b = {"domaine": dom.strip(), "nom": nom.strip() or None}
        if b["domaine"] and _domaine(b) not in vus:
            vus.add(_domaine(b))
            liste.append(b)
    return liste


class _Bloque(Exception):
    pass


class WooCommerce(Source):
    nom = "woocommerce"
    libelle = "Boutiques indépendantes (FR)"
    variables_env = ()
    cout = "gratuit"
    marches = ("fr",)
    langue = "fr"
    delai = 5

    def __init__(self) -> None:
        self._verrou = threading.Lock()
        self._pause: dict[str, float] = {}     # domaine -> fin de pause (time.time())
        self._route: dict[str, str] = {}       # domaine -> route qui a répondu
        self._pool = ThreadPoolExecutor(max_workers=32, thread_name_prefix="woo")
        # Une session (connexions keep-alive par boutique) + un contexte TLS partagé
        self._http = requests.Session()
        self._http.headers.update(ENTETES)
        self._http.mount("https://", _AdaptateurTLS(pool_connections=64, pool_maxsize=4))

    def _session(self, dom: str) -> requests.Session:
        return self._http

    def _en_pause(self, dom: str) -> bool:
        with self._verrou:
            return self._pause.get(dom, 0) > time.time()

    def _bloquer(self, dom: str) -> None:
        with self._verrou:
            self._pause[dom] = time.time() + PAUSE_BLOCAGE

    def _hote(self, boutique: dict) -> str:
        d = re.sub(r"^https?://", "", boutique["domaine"].strip()).split("/")[0]
        return d

    def interroger(self, boutique: dict, requete: str) -> list[Produit]:
        hote, dom = self._hote(boutique), _domaine(boutique)
        routes = [self._route[dom]] if dom in self._route else list(ROUTES)
        for route in routes:
            r = self._session(dom).get(f"https://{hote}{route}",
                                       params={"search": requete, "per_page": PAR_BOUTIQUE},
                                       headers=ENTETES, timeout=DELAI_BOUTIQUE)
            if r.status_code in (403, 429, 503):
                self._bloquer(dom)
                raise _Bloque(f"{dom}: HTTP {r.status_code}")
            if r.status_code == 404 and route != routes[-1]:
                continue
            r.raise_for_status()
            if "json" not in r.headers.get("content-type", ""):
                self._bloquer(dom)          # page de contrôle anti-robot : on n'insiste pas
                raise _Bloque(f"{dom}: réponse non JSON")
            data = r.json()
            self._route[dom] = route
            return convertir(data, boutique)
        return []

    def rechercher(self, requete: str, limite: int = 20) -> list[Produit]:
        requete = (requete or "").strip()[:100]
        if not requete:
            return []
        boutiques = [b for b in charger_boutiques() if not self._en_pause(_domaine(b))]
        if not boutiques:
            return []
        taches = {self._pool.submit(self.interroger, b, requete): b for b in boutiques}
        faites, _ = wait(taches, timeout=DELAI_GLOBAL)
        par_boutique: list[list[Produit]] = []
        reponses = 0
        for f in faites:
            try:
                prods = [p for p in f.result() if pertinent(p, requete)]
            except Exception:
                continue            # boutique lente, en panne ou bloquée : les autres suffisent
            reponses += 1
            if prods:
                par_boutique.append(prods)
        if not reponses:
            # Aucune boutique n'a répondu à temps : erreur plutôt que « 0 résultat », pour que
            # l'application ne mette pas ce vide en cache 6 h.
            raise TimeoutError(f"aucune des {len(boutiques)} boutiques WooCommerce n'a répondu en {DELAI_GLOBAL:.0f} s")
        # Tourniquet : une grosse boutique ne monopolise pas la limite
        out: list[Produit] = []
        rang = 0
        while len(out) < limite and any(rang < len(l) for l in par_boutique):
            for l in par_boutique:
                if rang < len(l) and len(out) < limite:
                    out.append(l[rang])
            rang += 1
        return out
