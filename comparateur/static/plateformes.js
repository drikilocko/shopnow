// Page « Plateformes » : état de connexion de chaque grande plateforme française (GET /api/plateformes).
(function () {
  "use strict";
  const ORDRE = { connectee: 0, partielle: 1, a_brancher: 2, aucun_acces: 3 };
  const LIBELLES = { connectee: "connectées", partielle: "partielles", a_brancher: "à brancher",
                     aucun_acces: "sans accès légal" };
  const ACCES = { flux: "flux d'affiliation", api: "API officielle", vitrine: "vitrine publique", aucun: "aucun" };
  let donnees = [];

  function el(tag, attrs, texte) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
    if (texte != null) e.textContent = texte;
    return e;
  }

  function lienSur(url, texte) {
    if (!/^https?:\/\//i.test(url || "")) return document.createTextNode(texte);
    return el("a", { href: url, target: "_blank", rel: "noopener" }, texte);
  }

  function carte(p) {
    const c = el("article", { class: "plat " + p.statut });
    const l = el("div", { class: "ligne" });
    const t = el("div");
    t.append(el("h3", null, p.nom), el("span", { class: "dom" }, p.domaine || ""));
    l.append(t, el("span", { class: "badge " + p.statut }, p.statut_libelle));
    c.append(l, el("div", { class: "cats" }, (p.categories || []).join(" · ")));
    c.append(el("div", { class: "det" }, p.detail));
    const acces = "Accès : " + (ACCES[p.acces_legal] || p.acces_legal) +
      (p.flux_produits === true ? " (flux produits annoncé)" : p.flux_produits === "à vérifier" ? " (flux à vérifier)" : "");
    c.append(el("div", { class: "det" }, acces));
    if (p.reseaux && p.reseaux.length) {
      const r = el("div", { class: "res" });
      r.append(document.createTextNode("Réseaux : "));
      p.reseaux.forEach(x => r.append(lienSur(x.inscription, x.libelle)));
      c.append(r);
    }
    if (p.a_faire || p.notes || p.inscription) {
      const d = el("details");
      d.append(el("summary", null, p.statut === "connectee" ? "Détails" : "Que faire pour la brancher ?"));
      if (p.a_faire) d.append(el("p", null, p.a_faire));
      if (p.inscription) { const q = el("p"); q.append("Lien : ", lienSur(p.inscription, p.inscription)); d.append(q); }
      if (p.notes && p.notes !== p.a_faire) d.append(el("p", null, p.notes));
      c.append(d);
    }
    return c;
  }

  function afficher() {
    const q = document.getElementById("filtre").value.trim().toLowerCase();
    const s = document.getElementById("statut").value;
    const zone = document.getElementById("plateformes");
    zone.replaceChildren();
    const liste = donnees.filter(p => (!s || p.statut === s) && (!q || [
      p.nom, p.domaine, (p.categories || []).join(" "), (p.reseaux || []).map(r => r.libelle).join(" ")
    ].join(" ").toLowerCase().includes(q)));
    liste.sort((a, b) => (ORDRE[a.statut] - ORDRE[b.statut]) || a.nom.localeCompare(b.nom, "fr"));
    if (!liste.length) zone.append(el("p", { class: "vide" }, "Aucune plateforme ne correspond."));
    liste.forEach(p => zone.append(carte(p)));
  }

  function resume(r) {
    const z = document.getElementById("resume");
    z.replaceChildren();
    for (const k of Object.keys(ORDRE)) {
      z.append(el("span", { class: "pastille" + (k === "connectee" ? " ok" : "") }, (r[k] || 0) + " " + LIBELLES[k]));
    }
  }

  fetch("/api/plateformes").then(r => r.json()).then(j => {
    donnees = j.plateformes || [];
    resume(j.resume || {});
    if (j.maj) document.getElementById("maj").textContent = "Catalogue des programmes vérifié le " + j.maj +
      ". Les programmes d'affiliation changent souvent : vérifier dans l'espace éditeur du réseau.";
    afficher();
  }).catch(() => {
    document.getElementById("plateformes").replaceChildren(el("p", { class: "vide" }, "Impossible de charger les plateformes."));
  });
  document.getElementById("filtre").addEventListener("input", afficher);
  document.getElementById("statut").addEventListener("change", afficher);
})();
