"""Moteur navigateur local partagé par les sources *_nav (amazon_nav, shein_nav, alibaba_nav).

Un seul Chromium Playwright, persistant (profil comparateur/donnees/profil_navigateur : cookies et
choix faits par l'utilisateur dans la fenêtre sont gardés), lancé à la première recherche — ou à
l'avance par `prechauffer()` au démarrage de l'app, sans bloquer — et réutilisé ensuite, fermé à la
sortie. Il vit dans un fil dédié avec sa propre boucle asyncio (API async de Playwright) : les sources
y soumettent leurs lectures, qui s'exécutent EN PARALLÈLE, un onglet par boutique, dans le même
contexte. Aucun objet Playwright ne sort de ce fil.

Sources actives par défaut (usage personnel local). NAVIGATEUR_SOURCES, facultative, restreint la
liste (« amazon_nav,alibaba_nav ») ; NAVIGATEUR_SOURCES=aucune les coupe toutes.
Sans fenêtre par défaut ; NAVIGATEUR_VISIBLE=1 affiche la fenêtre (pour valider soi-même une
vérification demandée par une boutique : le profil persistant la garde ensuite). Chromium normal de
Playwright, rien d'autre.

RÈGLES STRICTES (non négociables, voir docs/sources/navigateur.md) :
- aucune résolution de captcha, ni automatique ni par service tiers ;
- aucun plugin « stealth », aucune usurpation d'empreinte, aucune modification des propriétés de
  `navigator` (user-agent, webdriver...) : le navigateur se présente tel qu'il est ;
- aucune rotation de proxy, aucune connexion automatique à un compte ;
- faible volume : une seule page de résultats par boutique et par requête (le cache de 6 h de
  l'application évite les répétitions), au plus une recherche par boutique toutes les 10 s ;
- si la page affiche une vérification (captcha, « robot », page de risque SHEIN, curseur Alibaba),
  on S'ARRÊTE : erreur en français et boutique mise en pause 30 min. En mode visible, l'utilisateur
  peut valider la vérification lui-même dans la fenêtre : on attend alors qu'il le fasse ;
- bannière de cookies : on clique seulement « refuser » / « continuer sans accepter » s'il existe,
  sinon on la laisse.
"""
from __future__ import annotations

import asyncio
import atexit
import os
import re
import threading
import time
from pathlib import Path

DOSSIER_PROFIL = Path(__file__).resolve().parent / "donnees" / "profil_navigateur"
INTERVALLE_MIN = 10.0          # secondes entre deux recherches sur une même boutique
PAUSE_VERIFICATION = 30 * 60   # boutique laissée tranquille 30 min après une vérification
DELAI_PAGE_MS = 15_000         # chargement de la page de résultats
ATTENTE_VERIF_VISIBLE = 120    # mode visible : temps laissé à l'utilisateur pour valider lui-même

LIBELLES = {"amazon": "Amazon", "shein": "SHEIN", "alibaba": "Alibaba"}


class VerificationDemandee(Exception):
    """La boutique affiche une vérification anti-robot : on ne la contourne pas."""

    def __init__(self, magasin: str, detail: str = ""):
        self.magasin, self.detail = magasin, detail
        nom = LIBELLES.get(magasin, magasin)
        super().__init__(f"vérification demandée par {nom} : relancez avec NAVIGATEUR_VISIBLE=1 et "
                         f"validez-la vous-même" + (f" ({detail})" if detail else ""))


class NavigateurIndisponible(Exception):
    """Playwright / Chromium absent, ou profil déjà utilisé par un autre programme."""


def mode() -> str:
    """auto (défaut) : vrai Chrome/Edge réduit dans la barre des tâches, qui revient au premier plan
    quand une boutique demande une vérification ; invisible : sans fenêtre ; visible : fenêtre ouverte."""
    if os.environ.get("NAVIGATEUR_VISIBLE", "").strip().lower() in ("1", "true", "oui", "yes"):
        return "visible"
    m = os.environ.get("NAVIGATEUR_MODE", "auto").strip().lower()
    return m if m in ("auto", "invisible", "visible") else "auto"


def visible() -> bool:
    """Une fenêtre existe-t-elle, où l'utilisateur peut valider lui-même une vérification ?"""
    return mode() != "invisible"


# Vérifications qui attendent l'utilisateur en ce moment : {magasin: heure de début}
_verifs: dict[str, float] = {}
_verrou_verifs = threading.Lock()


def verifications_en_cours() -> list[str]:
    with _verrou_verifs:
        return sorted(_verifs)


_COUPE = {"aucune", "aucun", "none", "0", "non", "off"}


def sources_activees() -> set[str] | None:
    """None = pas de restriction (toutes actives) ; sinon l'ensemble listé dans NAVIGATEUR_SOURCES
    (vide si « aucune »)."""
    v = os.environ.get("NAVIGATEUR_SOURCES")
    if v is None or not v.strip():
        return None
    noms = {s.strip().lower() for s in re.split(r"[,;\s]+", v) if s.strip()}
    return set() if noms & _COUPE else noms


def autorisee(nom: str) -> bool:
    """La source *_nav peut-elle ouvrir le navigateur ? (active par défaut)"""
    liste = sources_activees()
    return liste is None or nom in liste


# --------------------------------------------------------------------------- détection des vérifications

_AMAZON = ("/errors/validatecaptcha", "captchacharacters", "opfcaptcha", "saisissez les caractères",
           "enter the characters you see", "make sure you're not a robot", "not a robot",
           "pas un robot", "toutes nos excuses", "sorry! something went wrong", "ref=cs_503")
_ALIBABA = ("captcha interception", "_____tmd_____", "x5sec", "nc_1_n1z", "/punish",
            "trafic inhabituel", "unusual traffic", "slide to verify", "faites glisser")
_SHEIN = ("/risk/challenge", "captcha_type=", "/risk/")


def verification(magasin: str, url: str, html: str, titre: str = "") -> str | None:
    """Raison si la page est une vérification anti-robot (et pas des résultats), sinon None. Pur."""
    u = (url or "").lower()
    t = (titre or "").lower()
    h = (html or "")[:400_000].lower()
    if magasin == "amazon":
        if 's-search-result' in h:
            return None
        if "awswafintegration" in h or "challenge-container" in h:
            return "contrôle AWS WAF"
        for m in _AMAZON:
            if m in u or m in t or m in h:
                return f"page « {m} »"
        return None
    if magasin == "shein":
        for m in _SHEIN:
            if m in u:
                return "page de risque SHEIN"
        if "geetest_" in h and "gbrawdata" not in h:
            return "captcha SHEIN"
        return None
    if magasin == "alibaba":
        if "captcha interception" in t:
            return "Captcha Interception"
        if "_page_data_" in h and '"items"' in h:
            return None
        for m in _ALIBABA:
            if m in u or m in h:
                return f"curseur / page « {m} »"
        return None
    return None


# --------------------------------------------------------------------------- limitation de débit

class Limiteur:
    """Une recherche par boutique toutes les INTERVALLE_MIN s ; pause de 30 min après vérification."""

    def __init__(self, intervalle: float = INTERVALLE_MIN, pause: float = PAUSE_VERIFICATION,
                 horloge=time.monotonic, dormir=time.sleep):
        self.intervalle, self.pause = intervalle, pause
        self._horloge, self._dormir = horloge, dormir
        self._verrou = threading.Lock()
        self._prochain: dict[str, float] = {}
        self._pause_jusqua: dict[str, float] = {}
        self._raison: dict[str, str] = {}

    def en_pause(self, magasin: str) -> float:
        """Secondes de pause restantes (0 si la boutique est disponible)."""
        with self._verrou:
            return max(0.0, self._pause_jusqua.get(magasin, 0.0) - self._horloge())

    def pauser(self, magasin: str, raison: str = "") -> None:
        with self._verrou:
            self._pause_jusqua[magasin] = self._horloge() + self.pause
            self._raison[magasin] = raison

    def lever_pause(self, magasin: str) -> None:
        with self._verrou:
            self._pause_jusqua.pop(magasin, None)

    def reserver(self, magasin: str) -> float:
        """Attend son tour (au plus `intervalle` s) puis réserve le créneau. Retourne l'attente faite.
        Lève VerificationDemandee si la boutique est en pause."""
        reste = self.en_pause(magasin)
        if reste > 0:
            raise VerificationDemandee(magasin, f"pause encore {max(1, -int(-reste // 60))} min"
                                       + (f", {self._raison.get(magasin)}" if self._raison.get(magasin) else ""))
        with self._verrou:
            maintenant = self._horloge()
            debut = max(maintenant, self._prochain.get(magasin, 0.0))
            self._prochain[magasin] = debut + self.intervalle
        attente = debut - maintenant
        if attente > 0:
            self._dormir(attente)
        return attente


limiteur = Limiteur()


# --------------------------------------------------------------------------- bannière de cookies

# Boutons « refuser » connus (identifiants stables), puis libellés génériques. Jamais « accepter ».
_REFUS_SELECTEURS = ("#sp-cc-rejectall-link", "#onetrust-reject-all-handler",
                     "button.cmpboxbtnno", "#didomi-notice-disagree-button")
_REFUS_TEXTES = re.compile(r"^\s*(tout refuser|refuser( tout| les cookies)?|rejeter( tout)?|"
                           r"continuer sans accepter|reject all|decline( all)?)\s*$", re.I)


async def refuser_cookies(page) -> bool:
    """Clique « refuser » / « continuer sans accepter » si visible. Sinon ne touche à rien."""
    try:
        for sel in _REFUS_SELECTEURS:
            el = await page.query_selector(sel)
            if el and await el.is_visible():
                await el.click(timeout=1500)
                return True
        for role in ("button", "link"):
            loc = page.get_by_role(role, name=_REFUS_TEXTES)
            if await loc.count() and await loc.first.is_visible():
                await loc.first.click(timeout=1500)
                return True
    except Exception:
        pass
    return False


# --------------------------------------------------------------------------- moteur

class _Moteur:
    """Fil unique propriétaire de Playwright (boucle asyncio dédiée) ; un onglet par lecture."""

    def __init__(self) -> None:
        self._verrou = threading.Lock()
        self._boucle: asyncio.AbstractEventLoop | None = None
        self._fil: threading.Thread | None = None
        self._pw = None
        self._contexte = None
        self._erreur: Exception | None = None
        self._pret = threading.Event()
        self.visible = False
        self.canal: str | None = None
        self.lancements = 0
        self.ms_lancement: int | None = None

    def actif(self) -> bool:
        return self._contexte is not None and bool(self._fil and self._fil.is_alive())

    def _demarrer(self, attendre: float = 60) -> None:
        from comparateur.production import production
        if production():
            raise NavigateurIndisponible("navigateur local désactivé en mode production")
        with self._verrou:
            if not (self._fil and self._fil.is_alive()):
                self._pret.clear()
                self._erreur = None
                self._boucle = asyncio.new_event_loop()
                self._fil = threading.Thread(target=self._tourner, name="navigateur", daemon=True)
                self._fil.start()
                asyncio.run_coroutine_threadsafe(self._lancer(), self._boucle)
        if not self._pret.wait(attendre):
            raise NavigateurIndisponible("le navigateur met trop de temps à démarrer")
        if self._erreur:
            err = self._erreur
            self.fermer()               # on retentera au prochain appel
            raise err

    def _tourner(self) -> None:
        asyncio.set_event_loop(self._boucle)
        self._boucle.run_forever()

    async def _lancer(self) -> None:
        t0 = time.time()
        try:
            try:
                from playwright.async_api import async_playwright
            except ImportError as e:
                raise NavigateurIndisponible(f"Playwright absent ({e}) : pip install playwright puis "
                                             "python -m playwright install chromium")
            self._pw = await async_playwright().start()
            DOSSIER_PROFIL.mkdir(parents=True, exist_ok=True)
            self.visible = visible()
            m = mode()
            options = dict(headless=not self.visible, locale="fr-FR", viewport={"width": 1366, "height": 900})
            if m == "auto":
                options["args"] = ["--start-minimized"]
            # Le Chrome (ou Edge) installé d'abord : c'est un navigateur ordinaire ; sinon Chromium.
            canaux = [c for c in (os.environ.get("NAVIGATEUR_CANAL"), "chrome", "msedge") if c] + [None]
            derniere = None
            for canal in dict.fromkeys(canaux):
                try:
                    self._contexte = await self._pw.chromium.launch_persistent_context(
                        str(DOSSIER_PROFIL), **({"channel": canal} if canal else {}), **options)
                    self.canal = canal or "chromium"
                    break
                except Exception as e:
                    derniere = e
            try:
                if self._contexte is None:
                    raise derniere or RuntimeError("aucun navigateur")
            except Exception as e:
                raise NavigateurIndisponible(
                    f"Chromium ne démarre pas ({type(e).__name__}: {str(e)[:200]}). Profil déjà ouvert "
                    f"par un autre programme ? Sinon : python -m playwright install chromium")
            self.lancements += 1
            self.ms_lancement = int((time.time() - t0) * 1000)
        except Exception as e:
            self._erreur = e if isinstance(e, NavigateurIndisponible) else NavigateurIndisponible(str(e))
        finally:
            self._pret.set()

    def executer(self, fabrique, delai: float):
        """Exécute `await fabrique(contexte)` dans le fil du navigateur ; attend au plus `delai` s.
        Plusieurs appels simultanés (depuis plusieurs fils) tournent en parallèle, un onglet chacun."""
        self._demarrer()
        fut = asyncio.run_coroutine_threadsafe(fabrique(self._contexte), self._boucle)
        try:
            return fut.result(timeout=delai)
        except TimeoutError:
            fut.cancel()                # la tâche referme son onglet
            raise TimeoutError(f"page trop lente (> {int(delai)} s)")

    async def _arreter(self) -> None:
        for objet, methode in ((self._contexte, "close"), (self._pw, "stop")):
            try:
                if objet:
                    await getattr(objet, methode)()
            except Exception:
                pass
        self._contexte = self._pw = None

    def fermer(self) -> None:
        with self._verrou:
            boucle, fil = self._boucle, self._fil
            if not (boucle and fil and fil.is_alive()):
                return
            try:
                asyncio.run_coroutine_threadsafe(self._arreter(), boucle).result(10)
            except Exception:
                pass
            boucle.call_soon_threadsafe(boucle.stop)
            fil.join(5)
            self._fil = self._boucle = None
            self._pret.clear()


moteur = _Moteur()
atexit.register(moteur.fermer)


def prechauffer() -> threading.Thread | None:
    """Lance Chromium en arrière-plan (sans bloquer) pour que la première recherche soit rapide.
    À appeler au démarrage de l'app. Ne fait rien si aucune source *_nav n'est autorisée."""
    from comparateur.production import production
    if production() or not any(autorisee(n) for n in ("amazon_nav", "shein_nav", "alibaba_nav")):
        return None

    def _go():
        try:
            moteur._demarrer()
        except Exception:
            pass                        # l'erreur ressortira, claire, à la première recherche

    t = threading.Thread(target=_go, name="navigateur-prechauffage", daemon=True)
    t.start()
    return t


async def _fenetre(page, etat: str) -> None:
    """Met la fenêtre du navigateur au premier plan ("normal") ou la réduit ("minimized")."""
    try:
        s = await page.context.new_cdp_session(page)
        w = await s.send("Browser.getWindowForTarget")
        await s.send("Browser.setWindowBounds", {"windowId": w["windowId"], "bounds": {"windowState": etat}})
        await s.detach()
    except Exception:
        pass
    if etat == "normal":
        try:
            await page.bring_to_front()
        except Exception:
            pass


async def _contenu(page) -> tuple[str, str]:
    try:
        return await page.content(), await page.title()
    except Exception:
        return "", ""


async def _lire(contexte, magasin: str, url: str, pret_js: str, attente_ms: int, voir: bool) -> dict:
    """Dans le fil du navigateur : ouvre l'URL dans un nouvel onglet, refuse les cookies si possible,
    attend les résultats (condition JS `pret_js`) ou une vérification, renvoie le HTML. L'onglet est
    refermé après."""
    page = await contexte.new_page()
    t0 = time.time()
    try:
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=DELAI_PAGE_MS)
        except Exception as e:
            if "Timeout" not in type(e).__name__:
                raise
        refuse = await refuser_cookies(page)
        limite = time.time() + attente_ms / 1000
        fin_attente_utilisateur = None
        while True:
            try:
                if await page.evaluate(pret_js):
                    break
            except Exception:
                pass          # page en cours de navigation (ex. contrôle JS qui recharge)
            html, titre = await _contenu(page)
            raison = verification(magasin, page.url, html, titre)
            if raison and not raison.startswith("contrôle AWS WAF"):
                if voir:
                    # Mode visible : l'utilisateur valide lui-même dans la fenêtre ; on attend.
                    if fin_attente_utilisateur is None:
                        fin_attente_utilisateur = time.time() + ATTENTE_VERIF_VISIBLE
                        with _verrou_verifs:
                            _verifs[magasin] = time.time()
                        await _fenetre(page, "normal")
                    if time.time() < fin_attente_utilisateur:
                        await page.wait_for_timeout(1000)
                        continue
                raise VerificationDemandee(magasin, raison)
            if fin_attente_utilisateur is not None:
                # Vérification validée par l'utilisateur : on recharge une fois la page demandée
                fin_attente_utilisateur = None
                with _verrou_verifs:
                    _verifs.pop(magasin, None)
                if mode() == "auto":
                    await _fenetre(page, "minimized")
                limite = time.time() + attente_ms / 1000
                try:
                    await page.goto(url, wait_until="domcontentloaded", timeout=DELAI_PAGE_MS)
                except Exception:
                    pass
                continue
            if time.time() > limite:
                break
            await page.wait_for_timeout(300)
        await page.wait_for_timeout(200)          # dernières vignettes
        html, titre = await _contenu(page)
        if not html:
            await page.wait_for_timeout(1000)
            html, titre = await _contenu(page)
        raison = verification(magasin, page.url, html, titre)
        if raison:
            raise VerificationDemandee(magasin, raison)
        return {"html": html, "url": page.url, "titre": titre, "ms": int((time.time() - t0) * 1000),
                "cookies_refuses": refuse}
    finally:
        with _verrou_verifs:
            _verifs.pop(magasin, None)
        try:
            await page.close()
        except Exception:
            pass


def charger(magasin: str, url: str, pret_js: str = "true", attente_s: float = 8.0,
            delai_total: float | None = None) -> dict:
    """Charge une page de résultats publique avec le navigateur local, en respectant les règles.

    `pret_js` : expression JS vraie quand les résultats sont rendus. Retourne {html, url, titre, ms}.
    Lève VerificationDemandee (la boutique est alors mise en pause 30 min) ou NavigateurIndisponible.
    """
    limiteur.reserver(magasin)
    voir = visible()
    if delai_total is None:
        delai_total = DELAI_PAGE_MS / 1000 + attente_s + 5 + (2 * ATTENTE_VERIF_VISIBLE if voir else 0)
    try:
        return moteur.executer(lambda ctx: _lire(ctx, magasin, url, pret_js, int(attente_s * 1000), voir),
                               delai_total)
    except VerificationDemandee as e:
        limiteur.pauser(magasin, e.detail)
        raise


# --------------------------------------------------------------------------- intégration app

def source_active(nom: str) -> bool:
    """Source *_nav active : autorisée (par défaut oui, voir NAVIGATEUR_SOURCES), ou alimentée
    récemment par l'extension de collecte (comparateur/collecte.py)."""
    if autorisee(nom):
        return True
    try:
        from comparateur import collecte
        return bool(collecte.active_recemment(nom))
    except Exception:
        return False


def fusionner_cache(nom: str, requete: str, produits: list) -> list:
    """Ajoute aux produits frais ceux déjà en cache pour (nom, requête) — par ex. reçus de l'extension —
    union par id, les valeurs fraîches l'emportent. recherche._appeler réécrit ensuite le cache."""
    try:
        from dataclasses import fields
        from comparateur import cache
        from comparateur.modele import Produit
        anciens = cache.lire(nom, requete) or []
    except Exception:
        return produits
    champs = {f.name for f in fields(Produit)}
    ids = {p.id for p in produits}
    out = list(produits)
    for d in anciens:
        if isinstance(d, dict) and d.get("id") and d["id"] not in ids:
            try:
                out.append(Produit(**{k: v for k, v in d.items() if k in champs}))
                ids.add(d["id"])
            except TypeError:
                continue
    return out
