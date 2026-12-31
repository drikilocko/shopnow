const $ = (s) => document.querySelector(s);
let devise = "EUR";
const montant = (x) => x == null ? "?" :
  new Intl.NumberFormat("fr-FR", { style: "currency", currency: devise, maximumFractionDigits: x >= 100 ? 0 : 2 }).format(x);
let recherche = 0; // identifiant de la recherche en cours (une nouvelle annule l'ancienne)

async function lancer(ev) {
  ev && ev.preventDefault();
  const q = $("#q").value.trim();
  if (q.length < 2) return;
  const id = ++recherche;
  const marche = $("#marche").value, tri = $("#tri").value;
  history.replaceState(null, "", `?q=${encodeURIComponent(q)}&marche=${marche}`);
  $("#etat").textContent = "Recherche…";
  // 1er appel court : on affiche ce qui est prêt ; puis on complète tant que des sources travaillent
  let attente = 2.5;
  for (let tour = 0; tour < 70 && id === recherche; tour++) {
    let d;
    try {
      const r = await fetch(`/api/recherche?q=${encodeURIComponent(q)}&tri=${tri}&marche=${marche}&attente=${attente}`);
      d = await r.json();
    } catch (e) { $("#etat").textContent = "Erreur réseau : " + e; return; }
    if (id !== recherche) return;
    afficher(d, tri);
    if (!d.en_cours.length) break;
    attente = 4;
  }
}

const NOMS_VERIF = { shein: "SHEIN", alibaba: "Alibaba", amazon: "Amazon" };
function bandeauVerif(d) {
  let b = $("#verif");
  if (!b) { b = document.createElement("div"); b.id = "verif"; b.className = "verif"; $("#etat").after(b); }
  const v = d.verifications || [];
  b.hidden = !v.length;
  b.textContent = v.length ? `${v.map((m) => NOMS_VERIF[m] || m).join(" et ")} demande une vérification : `
    + "une fenêtre Chrome vient de s'ouvrir, coche la case ou fais le puzzle. Les produits arrivent ensuite tout seuls." : "";
}

function afficher(d, tri) {
  devise = d.devise;
  bandeauVerif(d);
  afficherEtat(d);
  $("#choix").innerHTML = ""; $("#liste").innerHTML = "";
  if (!d.produits.length) {
    $("#liste").innerHTML = d.en_cours.length ? "" : "<p class='vide'>Aucun produit trouvé.</p>";
    return;
  }
  if (tri === "score") {
    $("#choix").append(titre("Meilleur choix"), carte(d.produits[0], d.libelles, true));
    $("#liste").append(titre(`Tous les résultats (${d.produits.length})`));
    d.produits.slice(1).forEach((p) => $("#liste").append(carte(p, d.libelles)));
  } else {
    $("#liste").append(titre(`${d.produits.length} résultats`));
    d.produits.forEach((p) => $("#liste").append(carte(p, d.libelles)));
  }
}

// Vignette quand la boutique n'envoie pas de photo (ou qu'elle ne charge pas) : icône du rayon + couleur stable
const RAYONS = [
  [/ecouteur|casque|audio|enceinte|earbud|headphone|耳机|音箱/, "🎧"], [/telephone|smartphone|phone|iphone|手机/, "📱"],
  [/ordinateur|laptop|pc|clavier|souris|电脑/, "💻"], [/montre|watch|手表/, "⌚"], [/robe|jupe|chemise|t.?shirt|pull|veste|jean|pantalon|连衣裙|衣/, "👗"],
  [/chaussure|basket|sneaker|botte|sandale|鞋/, "👟"], [/sac|portefeuille|包/, "👜"], [/lampe|led|ampoule|灯/, "💡"],
  [/perceuse|visseuse|outil|电钻/, "🛠️"], [/jouet|peluche|lego|玩具/, "🧸"], [/velo|trottinette|车/, "🚲"],
  [/cafe|bouilloire|poele|casserole|cuisine|锅/, "🍳"], [/parfum|creme|maquillage|beaute/, "💄"],
];
function vignetteSecours(p) {
  const t = (p.titre || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  const icone = (RAYONS.find(([re]) => re.test(t)) || [, "🛍️"])[1];
  let h = 0; for (const ch of p.titre || "") h = (h * 31 + ch.charCodeAt(0)) % 360;
  const d = document.createElement("div");
  d.className = "vignette"; d.textContent = icone;
  d.style.background = `linear-gradient(135deg, hsl(${h} 70% 92%), hsl(${(h + 40) % 360} 65% 84%))`;
  d.title = p.image ? "Photo indisponible" : "Pas de photo fournie par la boutique";
  return d;
}

function titre(t) { const h = document.createElement("h2"); h.textContent = t; return h; }

function afficherEtat(d) {
  const e = $("#etat"); e.innerHTML = "";
  d.sources.forEach((s) => {
    const span = document.createElement("span");
    span.className = "pastille " + (s.ok ? "ok" : s.bloquee ? "bloquee" : "ko");
    span.textContent = `${d.libelles[s.source] || s.source} : ${s.ok ? s.nb + " produits" : s.bloquee ? "en pause" : "indisponible"}`;
    if (!s.ok) span.title = s.erreur;
    e.append(span);
  });
  d.en_cours.forEach((nom) => {
    const span = document.createElement("span");
    span.className = "pastille attente";
    span.textContent = `${d.libelles[nom] || nom} : en cours…`;
    e.append(span);
  });
  const ul = $("#inactives ul"); ul.innerHTML = "";
  d.inactives.forEach((s) => {
    const li = document.createElement("li");
    li.textContent = `${s.libelle} (${s.cout === "gratuit" ? "gratuit" : "quota gratuit"}) — à renseigner : ${s.manque.join(", ")} `;
    if (s.inscription) { const a = document.createElement("a"); a.href = s.inscription; a.target = "_blank"; a.rel = "noopener"; a.textContent = "obtenir les clés"; li.append(a); }
    ul.append(li);
  });
  $("#inactives").hidden = !d.inactives.length;
}

function carte(p, libelles, vedette) {
  const c = $("#carte").content.firstElementChild.cloneNode(true);
  if (vedette) c.classList.add("vedette");
  const cadre = c.querySelector(".img");
  const vignette = () => { cadre.innerHTML = ""; cadre.append(vignetteSecours(p)); };
  if (p.image) {
    const i = new Image(); i.src = p.image; i.loading = "lazy"; i.alt = p.titre; i.referrerPolicy = "no-referrer";
    i.onerror = vignette;
    if (p.extra && p.extra.image_verifiee) i.title = "Photo publiée par la boutique";
    cadre.append(i);
  } else vignette();
  const boutique = (p.extra && p.extra.boutique) || p.vendeur;
  c.querySelector(".boutique").textContent = (libelles[p.source] || p.source) + (boutique ? " · " + boutique : "");
  const sc = c.querySelector(".score");
  sc.textContent = Math.round(p.score) + "/100";
  sc.className = "score " + (p.score >= 75 ? "haut" : p.score >= 45 ? "moyen" : "bas");
  sc.title = "Score qualité/prix relatif à cette recherche (100 = meilleur)";
  const a = c.querySelector(".titre"); a.textContent = p.titre; a.href = p.url;
  const prix = c.querySelector(".prix");
  const b = document.createElement("b"); b.textContent = montant(p.prix_total); prix.append(b);
  let detail = p.devise !== devise ? ` (${p.prix} ${p.devise}` : " (";
  detail += p.frais_livraison === 0 ? (p.devise !== devise ? ", " : "") + "livraison gratuite)" :
            p.frais_livraison ? (p.devise !== devise ? " " : "") + `+ ${p.frais_livraison} ${p.devise} livraison)` :
            (p.devise !== devise ? ")" : "");
  if (detail === " (") detail = "";
  const sm = document.createElement("small"); sm.textContent = detail; prix.append(sm);
  if (p.prix_barre && p.prix_barre > p.prix) { const s = document.createElement("s"); s.textContent = ` ${p.prix_barre} ${p.devise}`; prix.append(s); }
  if (p.delai_livraison_jours) { const s = document.createElement("small"); s.textContent = ` · ~${p.delai_livraison_jours} j`; prix.append(s); }
  p.raisons.forEach((r) => { const li = document.createElement("li"); li.textContent = r; c.querySelector(".raisons").append(li); });
  p.alertes.forEach((r) => { const li = document.createElement("li"); li.textContent = r; c.querySelector(".alertes").append(li); });
  const autres = (p.extra && p.extra.autres_offres) || [];
  if (autres.length) {
    const d = document.createElement("details"); d.className = "autres";
    const s = document.createElement("summary"); s.textContent = `Aussi vendu ailleurs (${autres.length})`; d.append(s);
    autres.forEach((o) => {
      const l = document.createElement("a"); l.href = o.url || "#"; l.target = "_blank"; l.rel = "noopener";
      l.textContent = `${libelles[o.source] || o.source}${o.boutique ? " · " + o.boutique : ""} — ${montant(o.prix_total)}`;
      d.append(l);
    });
    c.querySelector(".corps").append(d);
  }
  return c;
}

$("#f").addEventListener("submit", lancer);
$("#tri").addEventListener("change", () => $("#q").value && lancer());
$("#marche").addEventListener("change", () => $("#q").value && lancer());
const params = new URLSearchParams(location.search);
if (params.get("marche")) $("#marche").value = params.get("marche");
if (params.get("q")) { $("#q").value = params.get("q"); lancer(); }
