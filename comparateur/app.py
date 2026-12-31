"""Serveur web du comparateur.  Lancer :  python -m comparateur  puis ouvrir http://127.0.0.1:5050"""
from __future__ import annotations

import os
from pathlib import Path

from flask import Flask, jsonify, render_template, request

ICI = Path(__file__).parent


def _charger_env():
    """Lit comparateur/.env (CLE=valeur) sans dépendance externe ; l'environnement réel prime."""
    f = ICI / ".env"
    if f.exists():
        for ligne in f.read_text(encoding="utf-8").splitlines():
            ligne = ligne.strip()
            if ligne and not ligne.startswith("#") and "=" in ligne:
                k, v = ligne.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_charger_env()

from comparateur import production, recherche, sources  # noqa: E402  (après le chargement du .env)

app = Flask(__name__, template_folder=str(ICI / "templates"), static_folder=str(ICI / "static"))
production.installer(app)   # limites, débit par IP, en-têtes de sécurité, erreurs JSON, /sante

try:   # proxy d'images /img (CDN qui refusent l'affichage depuis un autre site)
    from comparateur import images_proxy  # noqa: E402
    app.register_blueprint(images_proxy.bp)
except ImportError:
    pass

# extension navigateur « compagnon » : reçoit les produits que l'utilisateur voit sur Amazon, SHEIN…
# Usage personnel local seulement : jamais en production (CGU des boutiques).
if not production.production():
    from comparateur import collecte  # noqa: E402
    app.register_blueprint(collecte.bp)

from comparateur import plateformes  # noqa: E402  (page /plateformes : état de chaque boutique)
app.register_blueprint(plateformes.bp)


@app.get("/")
def accueil():
    return render_template("index.html")


@app.get("/api/recherche")
def api_recherche():
    q = request.args.get("q", "").strip()
    if len(q) < 2:
        return jsonify({"erreur": "requête trop courte"}), 400
    filtre = [s for s in request.args.get("sources", "").split(",") if s] or None
    attente = request.args.get("attente", type=float)
    return jsonify(recherche.rechercher(
        q, tri=request.args.get("tri", "score"), filtre_sources=filtre,
        marche=request.args.get("marche", "fr"), devise=request.args.get("devise") or None,
        attente=attente))


@app.get("/api/sources")
def api_sources():
    return jsonify({
        "sources": [{"nom": s.nom, "libelle": s.libelle, "active": s.disponible(), "demo": s.demo,
                     "cout": s.cout, "marches": list(s.marches),
                     "manque": s.manquantes(), "inscription": s.inscription} for s in sources.toutes()],
        "erreurs_chargement": sources.erreurs_chargement,
    })


def _flux_automatiques():
    """Catalogues d'affiliation (Awin : SHEIN, Alibaba, AliExpress, Cdiscount…) : importés au démarrage
    s'ils datent de plus de 24 h, puis rafraîchis toutes les 24 h, en arrière-plan."""
    import threading
    import time

    from comparateur import flux

    def boucle():
        while True:
            try:
                if flux.urls_configurees():
                    db = flux.chemin_db()
                    age = time.time() - db.stat().st_mtime if db.exists() else None
                    if age is None or age > 24 * 3600:
                        print("[flux] mise à jour des catalogues d'affiliation…")
                        flux.mettre_a_jour()
            except Exception as e:
                print("[flux] mise à jour impossible :", e)
            time.sleep(3600)  # revérifie toutes les heures ; ne retélécharge qu'après 24 h

    # Un seul processus rafraîchit les flux (verrou de fichier dans le dossier de données) : sûr avec
    # plusieurs processus waitress / instances partageant le même disque.
    if not production.verrou_exclusif("flux-auto"):
        return False
    threading.Thread(target=boucle, name="flux-auto", daemon=True).start()
    return True


def demarrer() -> None:
    """Services de démarrage, communs à `python -m comparateur` et au serveur WSGI (wsgi.py)."""
    production.configurer_journal()
    production.valider_config()          # refuse de démarrer en production sans COMPARATEUR_SECRET
    if not production.production():
        try:  # navigateur local (Amazon, SHEIN, Alibaba) démarré en fond : 1re recherche plus rapide
            from comparateur import navigateur
            navigateur.prechauffer()
        except Exception as e:
            print("Navigateur local indisponible :", e)
    _flux_automatiques()


def main():
    port = int(os.environ.get("PORT") or os.environ.get("COMPARATEUR_PORT", "5050"))
    hote = os.environ.get("COMPARATEUR_HOTE", "0.0.0.0" if production.production() else "127.0.0.1")
    demarrer()
    if production.production():   # serveur de production (waitress), jamais le serveur de dév Flask
        from waitress import serve
        print(f"Comparateur (production) : http://{hote}:{port}")
        serve(app, host=hote, port=port, threads=int(os.environ.get("COMPARATEUR_FILS", "16")))
        return
    print(f"Comparateur : http://127.0.0.1:{port}")
    app.run(host=hote, port=port, debug=False, threaded=True)


if __name__ == "__main__":
    main()
