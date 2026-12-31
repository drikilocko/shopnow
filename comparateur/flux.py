"""Index local des flux produits d'affiliation (boutiques françaises) : gratuit, illimité, instantané.

Les marchands (Cdiscount, Fnac, Darty, Boulanger, Rakuten, ManoMano, Decathlon...) publient
leurs catalogues aux éditeurs des réseaux d'affiliation (Awin, Effiliation, Kwanko, CJ,
Tradedoubler, Rakuten Advertising) sous forme de fichiers CSV / XML, souvent compressés.
Ce module les télécharge, les traduit dans un format commun et les range dans SQLite + FTS5 :
la recherche se fait ensuite en local, en quelques millisecondes, sans quota.

    python -m comparateur.flux importer <url_ou_fichier> [--reseau awin|effiliation|tradedoubler|csv]
                                        [--boutique "Nom"]
    python -m comparateur.flux mettre_a_jour      # retélécharge FLUX_URLS / comparateur/flux_urls.txt
    python -m comparateur.flux chercher "aspirateur sans fil"
    python -m comparateur.flux stats

Variables d'environnement :
    FLUX_DB    chemin de la base (défaut : $COMPARATEUR_DONNEES/flux.db, sinon comparateur/donnees/flux.db)
    FLUX_URLS  URL de flux séparées par des virgules (sinon comparateur/flux_urls.txt, une par ligne)

Mémoire bornée : le fichier est lu en flux (téléchargé d'abord sur disque, jamais en RAM),
les lignes sont insérées par lots, et tout l'import tient dans une seule transaction (WAL) :
les recherches en cours voient l'ancien catalogue jusqu'au commit.
"""
from __future__ import annotations

import argparse
import contextlib
import csv
import gzip
import hashlib
import io
import os
import re
import sqlite3
import sys
import tempfile
import threading
import time
import unicodedata
import zipfile
from pathlib import Path
from typing import Iterable, Iterator
from urllib.parse import urlparse
from xml.etree.ElementTree import iterparse

from comparateur.sources.base import UA, nombre

ICI = Path(__file__).resolve().parent
LOT = 5000
csv.field_size_limit(min(sys.maxsize, 2**31 - 1))


def chemin_db() -> Path:
    return Path(os.environ.get("FLUX_DB") or Path(os.environ.get("COMPARATEUR_DONNEES") or ICI / "donnees") / "flux.db")


# --------------------------------------------------------------------------- correspondances
# champ commun -> colonnes possibles, par ordre de préférence (comparaison insensible à la casse,
# préfixes d'espace de noms retirés : « g:price » -> « price »).
CHAMPS = ("id", "titre", "prix", "prix_promo", "devise", "url", "image", "prix_barre",
          "frais_livraison", "note", "nb_avis", "en_stock", "boutique", "marque", "categorie",
          "ean", "delai")

AWIN = {
    "id": ["aw_product_id", "merchant_product_id", "product_id"],
    "titre": ["product_name"],
    "prix": ["search_price", "store_price", "display_price", "price"],
    "devise": ["currency"],
    "url": ["aw_deep_link", "deep_link", "merchant_deep_link"],
    "image": ["merchant_image_url", "aw_image_url", "large_image", "image_url", "merchant_thumb_url"],
    "prix_barre": ["rrp_price", "product_price_old"],
    "frais_livraison": ["delivery_cost"],
    "note": ["average_rating", "rating"],
    "nb_avis": ["reviews", "number_of_reviews"],
    "en_stock": ["in_stock", "stock_status", "is_for_sale"],
    "boutique": ["merchant_name"],
    "marque": ["brand_name"],
    "categorie": ["merchant_category", "category_name", "merchant_product_category_path"],
    "ean": ["ean", "product_gtin", "upc"],
    "delai": ["delivery_time"],
}

TRADEDOUBLER = {
    "id": ["tdproductid", "sourceproductid", "productid", "sku"],
    "titre": ["name", "productname"],
    "prix": ["price", "productprice"],
    "devise": ["currency"],
    "url": ["producturl", "url"],
    "image": ["imageurl", "productimage", "productimage@url"],
    "prix_barre": ["previousprice", "regularprice"],
    "frais_livraison": ["shippingcost"],
    "en_stock": ["instock", "availability"],
    "boutique": ["programname", "merchantname"],
    "marque": ["brand", "manufacturer"],
    "categorie": ["merchantcategoryname", "tdcategoryname", "categoryname"],
    "ean": ["ean", "gtin"],
    "delai": ["deliverytime"],
}

EFFILIATION = {
    "id": ["id_produit", "identifiant_unique", "id_product", "product_id", "sku", "reference", "id"],
    "titre": ["nom_produit", "nom", "titre", "name", "title", "product_name"],
    "prix": ["prix_ttc", "prix", "price", "prix_vente"],
    "prix_promo": ["prix_promo", "prix_soldes", "sale_price"],
    "devise": ["devise", "currency"],
    "url": ["url_produit", "lien_produit", "url_tracking", "url", "link", "product_url"],
    "image": ["url_image", "image", "image_url", "lien_image", "url_image_grande", "image_link"],
    "prix_barre": ["prix_barre", "prix_original", "ancien_prix", "old_price", "prix_avant_remise"],
    "frais_livraison": ["frais_de_port", "frais_port", "frais_livraison", "shipping_cost", "shipping"],
    "note": ["note", "note_moyenne", "rating", "average_rating"],
    "nb_avis": ["nb_avis", "nombre_avis", "reviews", "review_count"],
    "en_stock": ["disponibilite", "stock", "en_stock", "availability", "in_stock"],
    "boutique": ["boutique", "marchand", "nom_programme", "programme", "annonceur", "merchant", "merchant_name"],
    "marque": ["marque", "brand", "fabricant"],
    "categorie": ["categorie", "category", "rayon", "categorie_marchand", "product_type"],
    "ean": ["ean", "code_ean", "gtin", "ean13"],
    "delai": ["delai_livraison", "delai_de_livraison", "delivery_time"],
}

# Format Google Merchant (utilisé par CJ, Kwanko, Rakuten Advertising, beaucoup de flux marchands)
GOOGLE = {
    "id": ["id"],
    "titre": ["title"],
    "prix": ["price"],
    "prix_promo": ["sale_price"],
    "url": ["link"],
    "image": ["image_link"],
    "frais_livraison": ["shipping_price", "shipping"],
    "en_stock": ["availability"],
    "boutique": ["program_name", "advertiser_name", "advertiser-name", "store"],
    "marque": ["brand"],
    "categorie": ["product_type", "google_product_category"],
    "ean": ["gtin"],
}


def _fusion(*maps: dict) -> dict:
    out: dict[str, list[str]] = {}
    for m in maps:
        for k, cols in m.items():
            lst = out.setdefault(k, [])
            lst.extend(c for c in cols if c not in lst)
    return out


GENERIQUE = _fusion(AWIN, TRADEDOUBLER, EFFILIATION, GOOGLE, {
    "id": ["ean", "gtin", "mpn"],
    "titre": ["designation", "libelle", "product title", "nom du produit"],
    "prix": ["prix de vente", "price_ttc", "sale price"],
    "url": ["lien", "deeplink", "deep_link", "tracking_url", "url_produit_tracke"],
})

RESEAUX = {"awin": AWIN, "tradedoubler": TRADEDOUBLER, "effiliation": EFFILIATION,
           "google": GOOGLE, "csv": GENERIQUE}


def _cle_col(nom: str) -> str:
    nom = nom.strip().strip("\ufeff").lower()
    if ":" in nom:                       # g:price -> price
        nom = nom.rsplit(":", 1)[1]
    return nom


def detecter_reseau(colonnes: Iterable[str]) -> str:
    cols = {_cle_col(c) for c in colonnes}
    if "aw_product_id" in cols or "aw_deep_link" in cols:
        return "awin"
    if "tdproductid" in cols or "programname" in cols:
        return "tradedoubler"
    if cols & {"id_produit", "nom_produit", "url_produit", "frais_de_port", "prix_barre"}:
        return "effiliation"
    if {"title", "link", "price"} <= cols or "image_link" in cols:
        return "google"
    return "csv"


def correspondance(colonnes: Iterable[str], reseau: str) -> dict[str, str]:
    """{champ commun: colonne réelle} ; le réseau d'abord, puis le générique pour compléter."""
    reelles = {}
    for c in colonnes:
        reelles.setdefault(_cle_col(c), c)
    out = {}
    for table in (RESEAUX.get(reseau, GENERIQUE), GENERIQUE):
        for champ, candidats in table.items():
            if champ in out:
                continue
            for cand in candidats:
                if cand.lower() in reelles:
                    out[champ] = reelles[cand.lower()]
                    break
    return out


# --------------------------------------------------------------------------- normalisation
def _nombre(v) -> float | None:
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    v = v.strip()
    if not v:
        return None
    try:
        return float(v)          # cas courant « 12.99 » : rapide
    except ValueError:
        return nombre(v)         # « 12,99 € », « 1 234,50 », « 12.99 EUR »


_DEVISE = re.compile(r"\b([A-Z]{3})\b")
_STOCK_NON = ("0", "false", "non", "no", "n", "out of stock", "out_of_stock", "outofstock",
              "rupture", "épuisé", "epuise", "indisponible", "discontinued")


def _stock(v) -> int | None:
    if v is None:
        return None
    s = str(v).strip().lower()
    if not s:
        return None
    if s in _STOCK_NON or s.startswith(("rupture", "out of", "indispo", "épuis")):
        return 0
    try:
        return 1 if float(s) > 0 else 0
    except ValueError:
        return 1


def _note(v) -> float | None:
    n = _nombre(v)
    if n is None or n <= 0:
        return None
    if n > 10:
        n /= 20          # sur 100
    elif n > 5:
        n /= 2           # sur 10
    return round(min(n, 5.0), 2)


def _jours(v) -> int | None:
    if not v:
        return None
    nums = [int(x) for x in re.findall(r"\d+", str(v))]
    if not nums:
        return None
    j = max(nums[:2])
    if re.search(r"semaine|week", str(v), re.I):
        j *= 7
    elif re.search(r"\d\s*h\b|heure|hour", str(v), re.I) and not re.search(r"jour|day", str(v), re.I):
        j = max(1, round(j / 24))
    return j if j < 365 else None


def normaliser(ligne: dict, carte: dict[str, str], boutique_defaut: str | None) -> dict | None:
    def g(champ):
        v = ligne.get(carte.get(champ, ""))
        return v.strip() if v.__class__ is str else v

    titre, url = g("titre"), g("url")
    prix_brut = g("prix")
    prix = _nombre(prix_brut)
    promo = _nombre(g("prix_promo"))
    if not titre or not url or prix is None:
        return None
    prix_barre = _nombre(g("prix_barre"))
    if promo and promo < prix:
        prix_barre, prix = prix_barre or prix, promo
    if not prix or prix <= 0:
        return None
    if prix_barre is not None and prix_barre <= prix:
        prix_barre = None
    devise = (g("devise") or "").upper()[:3]
    if not devise:
        m = _DEVISE.search(str(prix_brut or ""))
        devise = m.group(1) if m else "EUR"
    boutique = g("boutique") or boutique_defaut or urlparse(url).hostname or "Boutique"
    pid = g("id") or g("ean") or hashlib.sha1(url.encode()).hexdigest()[:16]
    return {
        "pid": str(pid), "titre": titre[:500], "prix": prix, "devise": devise, "url": url,
        "image": g("image") or None, "prix_barre": prix_barre,
        "frais_livraison": _nombre(g("frais_livraison")), "note": _note(g("note")),
        "nb_avis": (lambda n: int(n) if n is not None else None)(_nombre(g("nb_avis"))),
        "en_stock": _stock(g("en_stock")), "boutique": boutique[:120],
        "marque": (g("marque") or None), "categorie": (g("categorie") or None),
        "ean": (g("ean") or None), "delai": _jours(g("delai")),
    }


# --------------------------------------------------------------------------- lecture des fichiers
def _ouvrir_binaire(chemin: Path) -> io.BufferedReader:
    """Fichier local -> flux binaire décompressé (gzip / zip / brut), lisible ligne à ligne."""
    f = open(chemin, "rb")
    tete = f.read(4)
    f.seek(0)
    if tete[:2] == b"\x1f\x8b":
        f.close()
        return io.BufferedReader(gzip.open(chemin, "rb"), 1 << 16)
    if tete == b"PK\x03\x04":
        f.close()
        z = zipfile.ZipFile(chemin)
        membres = [i for i in z.infolist() if not i.is_dir()]
        membres.sort(key=lambda i: (not i.filename.lower().endswith((".csv", ".xml", ".txt", ".tsv")), -i.file_size))
        lecteur = io.BufferedReader(z.open(membres[0]), 1 << 16)
        fermer = lecteur.close
        lecteur.close = lambda: (fermer(), z.close())  # type: ignore[method-assign]
        return lecteur
    return io.BufferedReader(f, 1 << 16)


def _encodage(echantillon: bytes) -> str:
    if echantillon.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    try:
        echantillon.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError as e:
        # coupure au milieu d'un caractère en fin d'échantillon : c'est quand même de l'UTF-8
        return "utf-8" if e.start >= len(echantillon) - 3 else "cp1252"


def lire_csv(flux: io.BufferedReader) -> tuple[list[str], Iterator[dict]]:
    ech = flux.peek(1 << 16)[: 1 << 16]
    texte = io.TextIOWrapper(flux, encoding=_encodage(ech), errors="replace", newline="")
    debut = ech.decode("utf-8", "replace").lstrip("\ufeff")
    premiere = debut.splitlines()[0] if debut else ""
    sep = max(",;|\t", key=premiere.count)
    lecteur = csv.DictReader(texte, delimiter=sep)
    return list(lecteur.fieldnames or []), lecteur


_BALISES_PRODUIT = {"product", "item", "produit", "entry", "offer", "article", "prod"}


def _nom(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].rsplit(":", 1)[-1]


def lire_xml(flux) -> Iterator[dict]:
    """Chaque <product>/<item>/<produit>... devient un dict {balise feuille: texte} (+ balise@attr)."""
    pile, balise_produit = [], None
    for evt, el in iterparse(flux, events=("start", "end")):
        nom = _nom(el.tag).lower()
        if evt == "start":
            if balise_produit is None and nom in _BALISES_PRODUIT:
                balise_produit = nom
            pile.append(el)
            continue
        pile.pop()
        if nom != balise_produit:
            continue
        # un produit imbriqué dans un produit (ex. <offer> dans <product>) reste dans son parent
        if any(_nom(p.tag).lower() == balise_produit for p in pile):
            continue
        d: dict[str, str] = {}
        for sous in el.iter():
            if sous is el:
                continue
            n = _nom(sous.tag)
            txt = (sous.text or "").strip()
            for a, v in sous.attrib.items():
                d.setdefault(f"{n}@{_nom(a)}", v)
                if not txt and _nom(a).lower() in ("url", "href", "src", "value"):
                    txt = v
            if txt and not len(sous):
                d.setdefault(n, txt)
        for a, v in el.attrib.items():
            d.setdefault(_nom(a), v)
        yield d
        el.clear()
        if pile:
            pile[-1].remove(el)


def lignes(flux: io.BufferedReader) -> tuple[list[str] | None, Iterator[dict]]:
    """Flux binaire décompressé -> (colonnes CSV ou None pour XML, itérateur de dicts)."""
    if flux.peek(512)[:512].lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"<"):
        return None, lire_xml(flux)
    return lire_csv(flux)


# --------------------------------------------------------------------------- base SQLite
SCHEMA = """
CREATE TABLE IF NOT EXISTS produits (
    rowid INTEGER PRIMARY KEY,
    cle TEXT UNIQUE NOT NULL,
    flux TEXT NOT NULL,
    reseau TEXT, pid TEXT, titre TEXT NOT NULL, prix REAL NOT NULL, devise TEXT, url TEXT,
    image TEXT, prix_barre REAL, frais_livraison REAL, note REAL, nb_avis INTEGER,
    en_stock INTEGER, boutique TEXT, marque TEXT, categorie TEXT, ean TEXT, delai INTEGER,
    maj INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS produits_flux ON produits(flux, maj);
CREATE TABLE IF NOT EXISTS flux (
    id TEXT PRIMARY KEY, origine TEXT, reseau TEXT, nb INTEGER, ignores INTEGER, maj INTEGER
);
"""
FTS = ("CREATE VIRTUAL TABLE IF NOT EXISTS produits_fts USING fts5("
       "titre, marque, boutique, categorie, content='produits', content_rowid='rowid', "
       "tokenize='unicode61 remove_diacritics 2', prefix='2 3')")


RANG = "bm25(10.0, 4.0, 1.0, 2.0)"  # poids titre, marque, boutique, catégorie (requêtes manuelles)


def connecter(chemin: Path | None = None, lecture_seule: bool = False) -> sqlite3.Connection:
    chemin = Path(chemin or chemin_db())
    if lecture_seule:
        con = sqlite3.connect(f"file:{chemin.as_posix()}?mode=ro", uri=True, check_same_thread=False)
        con.execute("PRAGMA mmap_size=1073741824")  # lecture par projection mémoire : accès aléatoires rapides
        con.execute("PRAGMA cache_size=-32000")
    else:
        chemin.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(chemin, check_same_thread=False)
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
        con.executescript(SCHEMA)
        try:
            if not a_fts(con):
                con.execute(FTS)
                con.execute("INSERT INTO produits_fts(produits_fts, rank) VALUES('rank', ?)", (RANG,))
                con.commit()
        except sqlite3.OperationalError:
            pass  # SQLite compilé sans FTS5 : la recherche passera par LIKE
    con.create_function("sans_accents", 1, sans_accents, deterministic=True)
    return con


def a_fts(con: sqlite3.Connection) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE name='produits_fts'").fetchone() is not None


def sans_accents(s: str | None) -> str:
    if not s:
        return ""
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)).lower()


def masquer(origine: str) -> str:
    """Retire les clés d'API des URL avant de les afficher ou de les stocker."""
    s = re.sub(r"(/apikey/)[^/]+", r"\1***", origine, flags=re.I)
    return re.sub(r"((?:api_?key|token|key|password|pwd|secret)=)[^&]+", r"\1***", s, flags=re.I)


def _telecharger(url: str, dossier: str) -> Path:
    import requests
    dest = Path(dossier) / "flux.bin"
    with requests.get(url, stream=True, timeout=(15, 300), headers={"User-Agent": UA}) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for bloc in r.iter_content(1 << 20):  # gzip HTTP (Content-Encoding) décodé ici
                f.write(bloc)
    return dest


def importer(origine: str, reseau: str | None = None, boutique: str | None = None,
             chemin: Path | None = None, journal=print, reconstruire: bool = True) -> dict:
    """Importe un flux (URL ou fichier local). Remplace les produits précédents de ce même flux."""
    t0 = time.time()
    if not re.match(r"https?://", origine, re.I):
        origine = str(Path(origine).resolve())
    fid = hashlib.sha1(origine.encode()).hexdigest()[:12]
    with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as pile:
        fichier = _telecharger(origine, tmp) if re.match(r"https?://", origine, re.I) else Path(origine)
        colonnes, it = lignes(pile.enter_context(_ouvrir_binaire(fichier)))
        premiere = None
        if colonnes is None:  # XML : les colonnes se découvrent sur le premier produit
            premiere = next(it, None)
            colonnes = list(premiere or {})
        res = reseau if reseau and reseau != "auto" else detecter_reseau(colonnes)
        carte = correspondance(colonnes, res)
        manque = [c for c in ("titre", "prix", "url") if c not in carte]
        if manque:
            raise ValueError(f"colonnes introuvables pour {manque} ; colonnes du flux : {colonnes[:40]}")
        journal(f"[flux] {masquer(origine)} : réseau {res}, colonnes {carte}")

        def source():
            if premiere is not None:
                yield premiere
            yield from it

        con = connecter(chemin)
        maj = time.time_ns()
        nb = ignores = 0
        sql = ("INSERT INTO produits (cle, flux, reseau, pid, titre, prix, devise, url, image, prix_barre,"
               " frais_livraison, note, nb_avis, en_stock, boutique, marque, categorie, ean, delai, maj)"
               " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
               " ON CONFLICT(cle) DO UPDATE SET flux=excluded.flux, reseau=excluded.reseau,"
               " titre=excluded.titre, prix=excluded.prix, devise=excluded.devise, url=excluded.url,"
               " image=excluded.image, prix_barre=excluded.prix_barre,"
               " frais_livraison=excluded.frais_livraison, note=excluded.note, nb_avis=excluded.nb_avis,"
               " en_stock=excluded.en_stock, boutique=excluded.boutique, marque=excluded.marque,"
               " categorie=excluded.categorie, ean=excluded.ean, delai=excluded.delai, maj=excluded.maj")
        lot = []
        try:
            con.execute("BEGIN")
            for brut in source():
                p = normaliser(brut, carte, boutique)
                if p is None:
                    ignores += 1
                    continue
                cle = f"{sans_accents(p['boutique'])}:{p['pid']}"
                lot.append((cle, fid, res, p["pid"], p["titre"], p["prix"], p["devise"], p["url"],
                            p["image"], p["prix_barre"], p["frais_livraison"], p["note"], p["nb_avis"],
                            p["en_stock"], p["boutique"], p["marque"], p["categorie"], p["ean"],
                            p["delai"], maj))
                if len(lot) >= LOT:
                    con.executemany(sql, lot)
                    nb += len(lot)
                    lot.clear()
                    if nb % 100_000 == 0:
                        journal(f"[flux]   {nb} produits...")
            if lot:
                con.executemany(sql, lot)
                nb += len(lot)
            if nb == 0:
                raise ValueError("aucun produit valide dans ce flux (titre, prix et URL requis)")
            # produits disparus du flux depuis le dernier import
            supprimes = con.execute("DELETE FROM produits WHERE flux=? AND maj<?", (fid, maj)).rowcount
            con.execute("INSERT OR REPLACE INTO flux VALUES (?,?,?,?,?,?)",
                        (fid, masquer(origine), res, nb, ignores, int(time.time())))
            if reconstruire and a_fts(con):
                con.execute("INSERT INTO produits_fts(produits_fts) VALUES('rebuild')")
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
        finally:
            con.close()
    stats = {"flux": fid, "reseau": res, "produits": nb, "ignores": ignores,
             "supprimes": supprimes, "secondes": round(time.time() - t0, 2)}
    journal(f"[flux] terminé : {stats}")
    return stats


def reconstruire_index(chemin: Path | None = None) -> None:
    con = connecter(chemin)
    if a_fts(con):
        con.execute("INSERT INTO produits_fts(produits_fts) VALUES('rebuild')")
        con.execute("INSERT INTO produits_fts(produits_fts) VALUES('optimize')")
        con.commit()
    con.close()


def urls_configurees() -> list[tuple[str, str | None]]:
    """FLUX_URLS (virgules) sinon comparateur/flux_urls.txt (« url [reseau] » par ligne, # = commentaire)."""
    brut = os.environ.get("FLUX_URLS")
    lignes_ = brut.split(",") if brut else []
    fichier = ICI / "flux_urls.txt"
    if not lignes_ and fichier.exists():
        lignes_ = fichier.read_text(encoding="utf-8").splitlines()
    out = []
    for l in lignes_:
        l = re.split(r"\s+#", l.strip(), maxsplit=1)[0].strip()
        if not l or l.startswith("#"):
            continue
        morceaux = l.split()
        out.append((morceaux[0], morceaux[1] if len(morceaux) > 1 else None))
    return out


def mettre_a_jour(chemin: Path | None = None, journal=print) -> list[dict]:
    resultats = []
    urls = urls_configurees()
    if not urls:
        journal("[flux] aucune URL : renseignez FLUX_URLS ou comparateur/flux_urls.txt")
    for url, reseau in urls:
        try:
            resultats.append(importer(url, reseau, chemin=chemin, journal=journal, reconstruire=False))
        except Exception as e:  # un flux cassé n'empêche pas les autres
            journal(f"[flux] ÉCHEC {masquer(url)} : {e}")
            resultats.append({"flux": masquer(url), "erreur": str(e)})
    if any("produits" in r for r in resultats):
        reconstruire_index(chemin)
    return resultats


# --------------------------------------------------------------------------- recherche
_MOT = re.compile(r"\w+", re.UNICODE)
# mots vides ignorés (sauf si la requête ne contient qu'eux) : ils correspondent à tout le catalogue
MOTS_VIDES = frozenset("a au aux avec de des du en et l la le les d un une pour par sur sans".split())
COLONNES = ("rowid, cle, pid, titre, prix, devise, url, image, prix_barre, frais_livraison, note,"
            " nb_avis, en_stock, boutique, marque, categorie, ean, delai, reseau, maj")


def _requete_fts(mots: list[str], operateur: str) -> str:
    return f" {operateur} ".join(f'"{m}"*' if len(m) >= 2 else f'"{m}"' for m in mots)


CANDIDATS = 1500    # lignes notées au plus : le coût d'une recherche ne dépend plus de la taille
PLAFOND = 30_000    # rowid lus au plus pour une requête très courante


def _pertinence(ligne: tuple, mots: list[str]) -> float:
    """Plus petit = meilleur. Mot au début du titre > dans le titre > marque > catégorie ;
    à égalité, les titres courts (plus précis) passent devant."""
    titre = _MOT.findall(sans_accents(ligne[3]))
    marque, categorie = sans_accents(ligne[14]), sans_accents(ligne[15])
    s = 0.0
    for m in mots:
        if any(t.startswith(m) for t in titre[:3]):
            s -= 4
        elif any(t.startswith(m) for t in titre):
            s -= 3
        elif marque.startswith(m):
            s -= 2
        elif m in categorie:
            s -= 1
    return s + 0.03 * len(titre)


def _chercher_fts(con: sqlite3.Connection, match: str, mots: list[str], limite: int) -> list[tuple]:
    """Lignes correspondant à `match`, triées, en temps borné : une seule requête FTS5.

    On évite `ORDER BY rank` (bm25) : il coûte ~5 µs par ligne correspondante et refait un
    parcours des listes de documents. Sur 1 M de produits, un mot courant (« noir », une marque)
    correspond à plus de 100 000 lignes, ce qui dépasse 200 ms. À la place :
    - on lit au plus PLAFOND rowid (FTS5 les donne dans l'ordre, très vite) ;
    - s'il y en a plus de CANDIDATS, on en garde CANDIDATS pris à intervalles réguliers. Chaque
      flux importé occupe une plage de rowid, donc toutes les boutiques restent représentées ;
    - on lit ces lignes et on les trie par `_pertinence` (Python, ~15 µs par ligne).
    """
    ids = [r for (r,) in con.execute(
        "SELECT rowid FROM produits_fts WHERE produits_fts MATCH ? LIMIT ?", (match, PLAFOND))]
    if len(ids) > CANDIDATS:
        pas = len(ids) / CANDIDATS
        ids = [ids[int(i * pas)] for i in range(CANDIDATS)]
    lignes_ = []
    for i in range(0, len(ids), 900):  # limite du nombre de variables SQLite
        morceau = ids[i:i + 900]
        lignes_ += con.execute(f"SELECT {COLONNES} FROM produits WHERE rowid IN"
                               f" ({','.join('?' * len(morceau))})"
                               " AND (en_stock IS NULL OR en_stock != 0)", morceau).fetchall()
    lignes_.sort(key=lambda l: _pertinence(l, mots))
    return lignes_[:limite]


_local = threading.local()


def _lecture() -> sqlite3.Connection:
    """Connexion en lecture seule réutilisée par thread ; rouverte si la base a été recréée."""
    chemin = chemin_db()
    st = chemin.stat()
    cle = (str(chemin), st.st_ctime_ns, getattr(st, "st_ino", 0))
    if getattr(_local, "cle", None) != cle:
        if getattr(_local, "con", None) is not None:
            _local.con.close()
        _local.con, _local.cle = connecter(chemin, lecture_seule=True), cle
    return _local.con


def fermer_lecture() -> None:
    if getattr(_local, "con", None) is not None:
        _local.con.close()
    _local.con = _local.cle = None


def chercher(requete: str, limite: int = 20, chemin: Path | None = None,
             con: sqlite3.Connection | None = None) -> list[dict]:
    """Tous les mots (préfixes) d'abord ; si rien, on retire les derniers mots un à un, puis on tente
    chaque mot seul : une requête trop précise rend quand même quelque chose. Ruptures exclues."""
    mots = list(dict.fromkeys(_MOT.findall(sans_accents(requete))))
    mots = ([m for m in mots if m not in MOTS_VIDES] or mots)[:8]
    if not mots:
        return []
    ferme = False
    if con is None:
        if chemin is None:
            if not chemin_db().exists():
                return []
            con = _lecture()       # connexion gardée par thread : cache SQLite déjà chaud
        else:
            con, ferme = connecter(chemin, lecture_seule=True), True
    try:
        lignes_ = []
        if a_fts(con):
            essais = [mots[:k] for k in range(len(mots), 0, -1)] + [[m] for m in mots[1:]]
            for essai in essais:
                lignes_ = _chercher_fts(con, _requete_fts(essai, "AND"), essai, limite)
                if lignes_:
                    break
        else:
            conds = " AND ".join("sans_accents(titre) LIKE ?" for _ in mots)
            lignes_ = con.execute(
                f"SELECT {COLONNES} FROM produits WHERE {conds} AND (en_stock IS NULL OR en_stock != 0)"
                " LIMIT ?", [f"%{m}%" for m in mots] + [limite]).fetchall()
        noms = [c.strip() for c in COLONNES.split(",")]
        return [dict(zip(noms, l)) for l in lignes_]
    finally:
        if ferme:
            con.close()


def statistiques(chemin: Path | None = None) -> dict:
    con = connecter(chemin, lecture_seule=True)
    try:
        return {
            "produits": con.execute("SELECT count(*) FROM produits").fetchone()[0],
            "fts5": a_fts(con),
            "boutiques": con.execute("SELECT boutique, count(*) FROM produits GROUP BY boutique"
                                     " ORDER BY 2 DESC LIMIT 50").fetchall(),
            "flux": con.execute("SELECT origine, reseau, nb, ignores, datetime(maj,'unixepoch')"
                                " FROM flux").fetchall(),
        }
    finally:
        con.close()


# --------------------------------------------------------------------------- CLI
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m comparateur.flux", description=__doc__.split("\n")[0])
    sous = ap.add_subparsers(dest="cmd", required=True)
    imp = sous.add_parser("importer", help="importer un flux (URL ou fichier)")
    imp.add_argument("origine")
    imp.add_argument("--reseau", choices=["auto", *RESEAUX], default="auto")
    imp.add_argument("--boutique", help="nom du marchand si le flux ne le contient pas")
    sous.add_parser("mettre_a_jour", help="retélécharger tous les flux de FLUX_URLS / flux_urls.txt")
    ch = sous.add_parser("chercher", help="tester une recherche")
    ch.add_argument("requete")
    ch.add_argument("--limite", type=int, default=10)
    sous.add_parser("stats", help="contenu de la base")
    a = ap.parse_args(argv)

    if a.cmd == "importer":
        importer(a.origine, a.reseau, a.boutique)
    elif a.cmd == "mettre_a_jour":
        res = mettre_a_jour()
        return 1 if res and all("erreur" in r for r in res) else 0
    elif a.cmd == "chercher":
        t = time.perf_counter()
        res = chercher(a.requete, a.limite)
        ms = (time.perf_counter() - t) * 1000
        for r in res:
            print(f"{r['prix']:>9.2f} {r['devise']}  {r['boutique'][:20]:<20} {r['titre'][:80]}")
        print(f"{len(res)} résultat(s) en {ms:.1f} ms")
    elif a.cmd == "stats":
        for k, v in statistiques().items():
            print(f"{k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
