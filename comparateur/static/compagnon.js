/* Pied de page « extension compagnon » : jeton d'association, et bouton « Chercher partout » quand
 * l'extension est installée (elle ouvre alors les recherches des boutiques que VOUS avez activées,
 * dans votre navigateur, puis le comparateur se met à jour). Voir comparateur/extension/README.md. */
(() => {
  "use strict";
  const ORIGINE = location.origin;
  const NOMS = { amazon: "Amazon.fr", shein: "SHEIN", alibaba: "Alibaba", aliexpress: "AliExpress", temu: "Temu" };
  let jeton = null, extension = null, relance = null;

  const style = document.createElement("style");
  style.textContent = `#compagnon{margin:2rem auto 1rem;max-width:1100px;padding:.6rem 1rem;font-size:.85rem;color:#555;
    border-top:1px solid #ddd;display:flex;flex-wrap:wrap;gap:.6rem;align-items:center}
    #compagnon code{background:#f3f3f3;padding:.1rem .35rem;border-radius:4px;user-select:all}
    #compagnon button{font-size:.85rem;padding:.25rem .6rem;cursor:pointer}
    #compagnon .journal{flex-basis:100%;color:#333}`;
  const pied = document.createElement("footer");
  pied.id = "compagnon";
  // Monté seulement si le serveur gère l'extension (route absente en mode production : rien n'est affiché).
  const monter = () => { if (!pied.isConnected) { document.head.append(style); document.body.append(pied); } };

  function el(tag, texte, attrs = {}) {
    const e = document.createElement(tag);
    if (texte != null) e.textContent = texte;
    Object.assign(e, attrs);
    return e;
  }
  const journal = el("div", "", { className: "journal" });

  function noter(t) {
    const l = el("div", t);
    journal.prepend(l);
    while (journal.childElementCount > 6) journal.lastChild.remove();
  }

  function rendre() {
    pied.textContent = "";
    if (!extension) {
      pied.append(el("span", "Extension « Comparateur — compagnon » : non détectée (Amazon, SHEIN, Alibaba, AliExpress, Temu via votre navigateur — voir comparateur/extension/README.md)."));
    } else {
      const actives = extension.boutiques.map((b) => NOMS[b] || b);
      pied.append(el("span", `Extension compagnon détectée${actives.length ? " — boutiques activées : " + actives.join(", ") : " — aucune boutique activée (fenêtre de l'extension)"}.`));
      if (!extension.apparie && jeton) {
        const b = el("button", "Associer l'extension");
        b.onclick = () => window.postMessage({ type: "comparateur-associer", jeton }, ORIGINE);
        pied.append(b);
      }
      if (extension.apparie && actives.length) {
        const b = el("button", "Chercher partout (votre navigateur)");
        b.title = "Ouvre en arrière-plan une page de recherche par boutique activée, lit les produits affichés, puis la referme.";
        b.onclick = () => {
          const q = (document.querySelector("#q") || {}).value || "";
          if (q.trim().length < 2) { noter("Tapez d'abord une recherche."); return; }
          window.postMessage({ type: "comparateur-chercher-partout", requete: q.trim() }, ORIGINE);
        };
        pied.append(b);
      }
    }
    if (jeton) {
      pied.append(el("span", "Jeton de l'extension :"), el("code", jeton));
      const c = el("button", "Copier");
      c.onclick = () => navigator.clipboard && navigator.clipboard.writeText(jeton).then(() => noter("Jeton copié."));
      pied.append(c);
    }
    pied.append(journal);
  }

  function relancerRecherche() {
    if (relance) clearTimeout(relance);
    relance = setTimeout(() => {
      const f = document.querySelector("#f");
      if (f && (document.querySelector("#q") || {}).value) f.requestSubmit();
    }, 1500);
  }

  window.addEventListener("message", (e) => {
    if (e.source !== window || e.origin !== ORIGINE || !e.data || typeof e.data.type !== "string") return;
    const m = e.data, nom = NOMS[m.boutique] || m.boutique;
    switch (m.type) {
      case "comparateur-compagnon-pret":
        extension = { boutiques: Array.isArray(m.boutiques) ? m.boutiques : [], apparie: !!m.apparie };
        rendre();
        break;
      case "comparateur-compagnon-lance":
        if (!m.ok) noter(`Chercher partout : ${m.erreur || "échec"}`);
        else noter(`Recherche ouverte en arrière-plan : ${(m.lancees || []).map((b) => NOMS[b] || b).join(", ") || "rien de nouveau"}`
          + ((m.deja || []).length ? ` (déjà ouverte récemment : ${m.deja.map((b) => NOMS[b] || b).join(", ")})` : ""));
        break;
      case "comparateur-compagnon-collecte":
        noter(m.ok ? `${nom} : ${m.nb} produits reçus.` : `${nom} : envoi refusé (${m.erreur || "erreur"}).`);
        if (m.ok && m.nb) relancerRecherche();
        break;
      case "comparateur-compagnon-verification":
        noter(`${nom} demande une vérification : l'onglet est resté ouvert, répondez-y puis relancez la recherche.`);
        break;
      case "comparateur-compagnon-fin":
        if (m.raison === "aucun produit lu") noter(`${nom} : aucun produit lu (page vide ou modifiée).`);
        break;
    }
  });

  fetch("/api/collecte/jeton", { cache: "no-store" })
    .then((r) => { if (r.status === 404) return undefined; monter(); return r.ok ? r.json() : null; })
    .then((d) => { if (d === undefined) return; jeton = d && d.jeton; rendre(); })
    .catch(() => { monter(); rendre(); });
  rendre();
  window.postMessage({ type: "comparateur-compagnon-question" }, ORIGINE);
})();
