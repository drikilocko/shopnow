/* Pont entre la page du comparateur (http://127.0.0.1:5050) et l'extension.
 * Messages acceptés de la page (même origine uniquement) :
 *   {type:"comparateur-chercher-partout", requete}  -> ouvre les recherches des boutiques activées
 *   {type:"comparateur-associer", jeton}            -> enregistre le jeton (clic de l'utilisateur)
 * Messages envoyés à la page : comparateur-compagnon-pret / -lance / -collecte / -verification / -fin */
(() => {
  "use strict";
  const ORIGINE = location.origin;
  const vers = (m) => window.postMessage(m, ORIGINE);

  async function annoncer() {
    const s = await chrome.storage.local.get(["boutiques", "jeton"]);
    const actives = Object.entries(s.boutiques || {}).filter(([, v]) => v).map(([k]) => k);
    vers({ type: "comparateur-compagnon-pret", version: chrome.runtime.getManifest().version,
      boutiques: actives, apparie: !!s.jeton });
  }

  window.addEventListener("message", (e) => {
    if (e.source !== window || e.origin !== ORIGINE || !e.data || typeof e.data !== "object") return;
    const m = e.data;
    if (m.type === "comparateur-chercher-partout" && typeof m.requete === "string") {
      chrome.runtime.sendMessage({ type: "chercher_partout", requete: m.requete.slice(0, 200) })
        .then((rep) => vers({ type: "comparateur-compagnon-lance", ...(rep || {}) }))
        .catch((err) => vers({ type: "comparateur-compagnon-lance", ok: false, erreur: String(err) }));
    } else if (m.type === "comparateur-associer" && typeof m.jeton === "string" && /^[\w-]{20,100}$/.test(m.jeton)) {
      chrome.storage.local.set({ jeton: m.jeton }).then(annoncer);
    } else if (m.type === "comparateur-compagnon-question") {
      annoncer();
    }
  });

  chrome.runtime.onMessage.addListener((m) => {
    if (m && typeof m.type === "string" && m.type.startsWith("page-")) {
      vers({ ...m, type: "comparateur-compagnon-" + m.type.slice(5) });
    }
  });
  chrome.storage.onChanged.addListener((ch, zone) => { if (zone === "local") annoncer(); });
  annoncer();
})();
