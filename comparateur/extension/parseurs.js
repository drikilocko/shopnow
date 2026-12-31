/* Comparateur — compagnon : lecture des produits AFFICHÉS sur une page de recherche ou une fiche produit.
 *
 * Fonctions pures (aucun accès au DOM, au réseau, aux cookies) : elles reçoivent le texte HTML de la
 * page et son URL, et renvoient les produits normalisés. Le même fichier sert dans l'extension
 * (globalThis.ComparateurParseurs) et dans les tests node (module.exports).
 *
 * Ne lit QUE les pages de recherche et les fiches produit (typePage) : jamais panier, compte, commandes.
 */
(function (racine) {
  "use strict";

  const BOUTIQUES = {
    amazon: { hotes: ["amazon.fr"], devise: "EUR", cdn: ["media-amazon.com", "images-amazon.com", "ssl-images-amazon.com"] },
    shein: { hotes: ["shein.com"], devise: "EUR", cdn: ["ltwebstatic.com", "shein.com"] },
    alibaba: { hotes: ["alibaba.com"], devise: "USD", cdn: ["alicdn.com", "alibaba.com"] },
    aliexpress: { hotes: ["aliexpress.com", "aliexpress.us"], devise: "EUR", cdn: ["alicdn.com", "aliexpress-media.com", "aliexpress.com"] },
    temu: { hotes: ["temu.com"], devise: "EUR", cdn: ["kwcdn.com", "temu.com"] },
  };
  const MAX_PRODUITS = 200;

  // ------------------------------------------------------------------ URL
  function hoteDe(url) {
    try { return new URL(url).hostname.toLowerCase().replace(/\.$/, ""); } catch (e) { return ""; }
  }
  function dans(hote, domaines) {
    return !!hote && domaines.some((d) => hote === d || hote.endsWith("." + d));
  }
  function boutiqueDepuisUrl(url) {
    const h = hoteDe(url);
    for (const [b, c] of Object.entries(BOUTIQUES)) if (dans(h, c.hotes)) return b;
    return null;
  }

  /** "recherche", "produit" ou null (toute autre page : on ne lit rien). */
  function typePage(boutique, url) {
    let u;
    try { u = new URL(url); } catch (e) { return null; }
    const p = u.pathname;
    switch (boutique) {
      case "amazon":
        if (p === "/s" || p.startsWith("/s/")) return "recherche";
        if (/\/(dp|gp\/product)\/[A-Z0-9]{10}(\/|$)/.test(p)) return "produit";
        return null;
      case "shein":
        if (/^\/pdsearch\//.test(p)) return "recherche";
        if (/-p-\d+(-cat-\d+)?\.html$/.test(p)) return "produit";
        return null;
      case "alibaba":
        if (/^\/(trade\/search|showroom\/)/.test(p)) return "recherche";
        if (/^\/product-detail\//.test(p)) return "produit";
        return null;
      case "aliexpress":
        if (/^\/(w\/|wholesale)/.test(p)) return "recherche";
        if (/^\/item\/\d+\.html$/.test(p)) return "produit";
        return null;
      case "temu":
        if (/(^|\/)search_result\.html$/.test(p)) return "recherche";
        if (/-g-\d+\.html$/.test(p)) return "produit";
        return null;
    }
    return null;
  }

  function nettoyerRequete(q) {
    if (!q) return null;
    const s = String(q).replace(/[\u0000-\u001f]/g, " ").replace(/\s+/g, " ").trim().toLowerCase();
    return s.length >= 2 ? s.slice(0, 200) : null;
  }

  /** Requête tapée par l'utilisateur, lue dans l'URL d'une page de recherche. */
  function requeteDepuisUrl(url) {
    const b = boutiqueDepuisUrl(url);
    if (!b) return null;
    let u;
    try { u = new URL(url); } catch (e) { return null; }
    const qs = u.searchParams;
    let q = null;
    if (b === "amazon") q = qs.get("k") || qs.get("field-keywords");
    else if (b === "shein") {
      const m = u.pathname.match(/^\/pdsearch\/([^/]+)/);
      q = m ? safeDecode(m[1]) : null;
    } else if (b === "alibaba") {
      q = qs.get("SearchText") || qs.get("searchText");
      const m = !q && u.pathname.match(/^\/showroom\/([^/.]+)/);
      if (m) q = safeDecode(m[1]).replace(/[-_]+/g, " ");
    } else if (b === "aliexpress") {
      q = qs.get("SearchText") || qs.get("searchText");
      const m = !q && u.pathname.match(/^\/w\/wholesale-([^/]+?)\.html$/);
      if (m) q = safeDecode(m[1]).replace(/-/g, " ");
    } else if (b === "temu") q = qs.get("search_key");
    return nettoyerRequete(q);
  }
  function safeDecode(s) { try { return decodeURIComponent(s.replace(/\+/g, " ")); } catch (e) { return s; } }

  /** URL de recherche d'une boutique (bouton « Chercher partout »). */
  function urlRecherche(boutique, requete) {
    const q = encodeURIComponent(String(requete || "").trim());
    switch (boutique) {
      case "amazon": return `https://www.amazon.fr/s?k=${q}`;
      case "shein": return `https://fr.shein.com/pdsearch/${q}/`;
      case "alibaba": return `https://www.alibaba.com/trade/search?SearchText=${q}`;
      case "aliexpress": return `https://fr.aliexpress.com/w/wholesale-${q.replace(/%20/g, "-")}.html?SearchText=${q}`;
      case "temu": return `https://www.temu.com/fr/search_result.html?search_key=${q}`;
    }
    return null;
  }

  // ------------------------------------------------------------------ nombres, textes
  const ENTITES = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " ", eacute: "é", egrave: "è",
    ecirc: "ê", euml: "ë", agrave: "à", acirc: "â", ccedil: "ç", ocirc: "ô", ucirc: "û", ugrave: "ù", icirc: "î",
    iuml: "ï", euro: "€", rsquo: "’", lsquo: "‘", laquo: "«", raquo: "»", hellip: "…", ndash: "–", mdash: "—",
    times: "×", deg: "°", reg: "®", trade: "™", copy: "©", Eacute: "É" };
  function decoder(s) {
    return String(s).replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/gi, (m, e) => {
      if (e[0] === "#") {
        const n = e[1] === "x" || e[1] === "X" ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10);
        return n > 0 && n < 0x110000 ? String.fromCodePoint(n) : "";
      }
      return ENTITES[e] !== undefined ? ENTITES[e] : m;
    });
  }
  function texte(html, max = 300) {
    if (html == null) return null;
    const s = decoder(String(html).replace(/<[^>]*>/g, " ")).replace(/[\u0000-\u001f\u200b-\u200f]/g, " ")
      .replace(/\s+/g, " ").trim();
    return s ? s.slice(0, max) : null;
  }

  /** '1 234,50 €' / 'US$12.99' / 12 -> 12.99 ; une fourchette '1,20-1,50' -> sa borne basse. */
  function nombre(v) {
    if (v == null || v === "") return null;
    if (typeof v === "number") return isFinite(v) ? v : null;
    let s = String(v).split(/\s[-–]\s|[-–~](?=\s*\D{0,4}\d)/)[0];
    s = s.replace(/[^\d.,]/g, "");
    if (!s) return null;
    if (s.includes(",") && s.includes(".")) {
      s = s.lastIndexOf(".") > s.lastIndexOf(",") ? s.replace(/,/g, "") : s.replace(/\./g, "").replace(",", ".");
    } else if (s.includes(",")) {
      s = s.split(",").pop().length <= 2 ? s.replace(",", ".") : s.replace(/,/g, "");
    } else if ((s.match(/\./g) || []).length > 1 || /\.\d{3}$/.test(s) && s.length > 5) {
      s = s.replace(/\./g, "");
    }
    const f = parseFloat(s);
    return isFinite(f) ? f : null;
  }
  /** '1,2k' / '10 000+ vendus' / '2 k+ achetés' / '1,5 M' -> entier. */
  function entier(v) {
    if (v == null || v === "") return null;
    if (typeof v === "number") return isFinite(v) ? Math.round(v) : null;
    const s = String(v).toLowerCase().replace(/[\s\u00a0\u202f]/g, "");
    const m = s.match(/(\d[\d.,]*)(mil|k|m|万)?/);
    if (!m) return null;
    const mult = m[2] === "k" || m[2] === "mil" ? 1000 : m[2] === "m" ? 1e6 : m[2] === "万" ? 1e4 : 1;
    let n;
    if (mult > 1) n = parseFloat(m[1].replace(",", "."));
    else n = parseFloat(m[1].replace(/[.,](?=\d{3}(\D|$))/g, "").replace(",", "."));
    return isFinite(n) ? Math.round(n * mult) : null;
  }
  function devise(s, defaut) {
    const t = String(s || "");
    if (/€|EUR/.test(t)) return "EUR";
    if (/US\$|USD/.test(t)) return "USD";
    if (/£|GBP/.test(t)) return "GBP";
    if (/CN¥|¥|CNY|RMB/.test(t)) return "CNY";
    if (/FCFA|XAF/.test(t)) return "XAF";
    if (/\$/.test(t)) return "USD";
    return defaut;
  }
  function note5(v) {
    const n = nombre(v);
    return n != null && n > 0 && n <= 5 ? Math.round(n * 10) / 10 : null;
  }

  function urlAbsolue(u, base) {
    if (!u || typeof u !== "string") return null;
    u = decoder(u.trim());
    if (u.startsWith("//")) u = "https:" + u;
    else if (u.startsWith("/")) u = base + u;
    try {
      const x = new URL(u);
      if (x.protocol === "http:") x.protocol = "https:";
      return x.protocol === "https:" ? x.href : null;
    } catch (e) { return null; }
  }
  /** URL d'image : https, sur le CDN de la boutique, pas une image générique ; sinon null. */
  function imageSure(boutique, u, base) {
    const x = urlAbsolue(u, base);
    if (!x || !dans(hoteDe(x), BOUTIQUES[boutique].cdn)) return null;
    if (/sprite|placeholder|no[-_]?image|blank|grey-pixel|transparent|loading|\/images\/G\/|\.svg(\?|$)|\.gif(\?|$)/i.test(x)) return null;
    return x;
  }
  function lienSur(boutique, u, base) {
    const x = urlAbsolue(u, base);
    return x && dans(hoteDe(x), BOUTIQUES[boutique].hotes) ? x : null;
  }
  function sansParametres(u) {
    try { const x = new URL(u); x.search = ""; x.hash = ""; return x.href; } catch (e) { return u; }
  }

  // ------------------------------------------------------------------ JSON embarqué
  /** Objet ou tableau équilibré à partir de texte[i] ('{' ou '['), en tenant compte des chaînes. */
  function blocEquilibre(t, i) {
    const ouvre = t[i], ferme = ouvre === "{" ? "}" : "]";
    let prof = 0, chaine = null;
    for (let j = i; j < t.length && j - i < 8e6; j++) {
      const c = t[j];
      if (chaine) {
        if (c === "\\") j++;
        else if (c === chaine) chaine = null;
        continue;
      }
      if (c === '"' || c === "'") chaine = c;
      else if (c === ouvre || (c === "{" || c === "[")) prof++;
      else if (c === ferme || c === "}" || c === "]") { prof--; if (prof === 0) return t.slice(i, j + 1); }
    }
    return null;
  }
  /** JSON.parse, ou à défaut le premier objet JSON valide imbriqué au début (ex. `{ data: {...} }`). */
  function jsonTolerant(bloc) {
    try { return JSON.parse(bloc); } catch (e) { /* suite */ }
    for (let i = 1; i < Math.min(bloc.length, 400); i++) {
      if (bloc[i] !== "{" && bloc[i] !== "[") continue;
      const b = blocEquilibre(bloc, i);
      if (!b) continue;
      try { return JSON.parse(b); } catch (e) { /* suivant */ }
    }
    return null;
  }
  const NOMS_JSON = /(?:window\.)?(?:rawData|_dida_config_\._init_data_|__page__data_sse10|__page__data__|__INITIAL_STATE__|__INIT_DATA__|gbRawData|gbProductListSsrData|productIntroData|__APP_DATA__|runParams|_init_data_)\s*=\s*/g;

  /** Tous les blocs JSON des <script> : type json/ld+json, et affectations `window.X = {...}` connues. */
  function jsonsEmbarques(html) {
    const sortie = [];
    const re = /<script\b([^>]*)>([\s\S]*?)<\/script>/gi;
    let m;
    while ((m = re.exec(html)) && sortie.length < 60) {
      const attrs = m[1], corps = m[2];
      if (!corps || corps.length < 20) continue;
      if (/type\s*=\s*["']?application\/(ld\+)?json/i.test(attrs)) {
        const o = jsonTolerant(corps.trim());
        if (o) sortie.push({ ldjson: /ld\+json/i.test(attrs), donnees: o });
        continue;
      }
      NOMS_JSON.lastIndex = 0;
      let a;
      while ((a = NOMS_JSON.exec(corps))) {
        const i = a.index + a[0].length;
        if (corps[i] !== "{" && corps[i] !== "[") continue;
        const b = blocEquilibre(corps, i);
        const o = b && jsonTolerant(b);
        if (o) sortie.push({ ldjson: false, donnees: o });
      }
    }
    return sortie;
  }

  /** Parcours en profondeur (borné) ; renvoie les objets qui satisfont `test`, sans descendre dedans. */
  function trouver(racineObj, test, max = 600) {
    const res = [];
    let noeuds = 0;
    const pile = [[racineObj, 0]];
    while (pile.length && res.length < max && noeuds < 300000) {
      const [o, prof] = pile.pop();
      noeuds++;
      if (!o || typeof o !== "object" || prof > 40) continue;
      if (!Array.isArray(o) && test(o)) { res.push(o); continue; }
      const vals = Array.isArray(o) ? o : Object.values(o);
      for (let i = vals.length - 1; i >= 0; i--) if (vals[i] && typeof vals[i] === "object") pile.push([vals[i], prof + 1]);
    }
    return res;
  }
  function premier(o, ...chemins) {
    for (const c of chemins) {
      let v = o;
      for (const k of c.split(".")) { v = v == null ? undefined : v[k]; }
      if (v !== undefined && v !== null && v !== "" && !(Array.isArray(v) && !v.length)) return v;
    }
    return null;
  }

  // ------------------------------------------------------------------ produit normalisé
  function produit(boutique, champs) {
    const p = {
      id: champs.id != null ? String(champs.id).slice(0, 100) : null,
      titre: texte(champs.titre, 300),
      prix: typeof champs.prix === "number" ? champs.prix : nombre(champs.prix),
      devise: champs.devise || BOUTIQUES[boutique].devise,
      prix_barre: champs.prix_barre == null ? null : (typeof champs.prix_barre === "number" ? champs.prix_barre : nombre(champs.prix_barre)),
      note: note5(champs.note),
      nb_avis: champs.nb_avis == null ? null : entier(champs.nb_avis),
      nb_ventes: champs.nb_ventes == null ? null : entier(champs.nb_ventes),
      vendeur: texte(champs.vendeur, 120),
      image: champs.image || null,
      url: champs.url || null,
      quantite_min: champs.quantite_min ? Math.max(1, entier(champs.quantite_min) || 1) : 1,
      sponsorise: !!champs.sponsorise,
    };
    if (!p.id || !p.titre || !p.url || !p.prix || p.prix <= 0) return null;
    if (p.prix_barre != null && !(p.prix_barre > p.prix)) p.prix_barre = null;
    p.prix = Math.round(p.prix * 100) / 100;
    return p;
  }
  function fusionner(listes) {
    const par = new Map();
    for (const l of listes) for (const p of l) {
      if (!p) continue;
      const a = par.get(p.id);
      if (!a) { par.set(p.id, p); continue; }
      for (const k of Object.keys(p)) if (a[k] == null && p[k] != null) a[k] = p[k];
    }
    return [...par.values()].slice(0, MAX_PRODUITS);
  }

  // ------------------------------------------------------------------ JSON-LD / OpenGraph (fiches)
  function depuisJsonLd(boutique, jsons, url, base) {
    const out = [];
    for (const j of jsons) {
      if (!j.ldjson) continue;
      for (const o of trouver(j.donnees, (x) => /Product/.test([].concat(x["@type"] || []).join(" ")))) {
        const offre = [].concat(o.offers || [])[0] || {};
        const agr = o.aggregateRating || {};
        out.push(produit(boutique, {
          id: o.sku || o.productID || o.mpn || idDepuisUrl(boutique, url),
          titre: o.name,
          prix: premier(offre, "price", "lowPrice", "priceSpecification.price"),
          devise: offre.priceCurrency,
          note: agr.ratingValue, nb_avis: agr.reviewCount || agr.ratingCount,
          vendeur: premier(o, "brand.name", "brand") || premier(offre, "seller.name"),
          image: imageSure(boutique, [].concat(o.image || [])[0]?.url || [].concat(o.image || [])[0], base),
          url: lienSur(boutique, o.url, base) && typePage(boutique, o.url) === "produit" ? sansParametres(o.url) : sansParametres(url),
        }));
      }
    }
    return out;
  }
  function meta(html, prop) {
    const re = new RegExp(`<meta\\b[^>]*(?:property|name)=["']${prop.replace(/[:.]/g, "\\$&")}["'][^>]*>`, "i");
    const m = html.match(re);
    if (!m) return null;
    const c = m[0].match(/content=["']([^"']*)["']/i);
    return c ? decoder(c[1]) : null;
  }
  function depuisOpenGraph(boutique, html, url, base) {
    const prix = meta(html, "product:price:amount") || meta(html, "og:price:amount");
    if (!prix) return [];
    return [produit(boutique, {
      id: idDepuisUrl(boutique, url), titre: meta(html, "og:title"), prix: nombre(prix),
      devise: meta(html, "product:price:currency") || meta(html, "og:price:currency") || undefined,
      image: imageSure(boutique, meta(html, "og:image"), base), url: sansParametres(url),
    })];
  }
  function idDepuisUrl(boutique, url) {
    const res = {
      amazon: /\/(?:dp|gp\/product)\/([A-Z0-9]{10})/, shein: /-p-(\d+)/, alibaba: /_(\d{6,})\.html/,
      aliexpress: /\/item\/(\d+)\.html/, temu: /-g-(\d+)\.html/,
    }[boutique];
    const m = res && String(url).match(res);
    return m ? m[1] : null;
  }

  // ------------------------------------------------------------------ Amazon (HTML affiché)
  function attr(tag, nom) {
    const m = tag.match(new RegExp(`\\s${nom}\\s*=\\s*"([^"]*)"`, "i")) || tag.match(new RegExp(`\\s${nom}\\s*=\\s*'([^']*)'`, "i"));
    return m ? decoder(m[1]) : null;
  }
  function decouper(html, reOuverture) {
    const morceaux = [];
    const idx = [];
    let m;
    reOuverture.lastIndex = 0;
    while ((m = reOuverture.exec(html)) && idx.length < 400) idx.push([m.index, m[0]]);
    for (let i = 0; i < idx.length; i++) {
      const fin = i + 1 < idx.length ? idx[i + 1][0] : Math.min(html.length, idx[i][0] + 60000);
      morceaux.push({ tag: idx[i][1], corps: html.slice(idx[i][0], Math.min(fin, idx[i][0] + 60000)) });
    }
    return morceaux;
  }
  function amazonPrix(corps) {
    const m = corps.match(/<span class="a-price"[^>]*>\s*<span class="a-offscreen">([^<]+)<\/span>/);
    const b = corps.match(/<span class="a-price a-text-price"[^>]*>\s*<span class="a-offscreen">([^<]+)<\/span>/);
    return { prix: m ? decoder(m[1]) : null, barre: b ? decoder(b[1]) : null };
  }
  function amazonNote(corps) {
    const m = corps.match(/(\d[.,]\d|\d) sur 5(?:\s|&nbsp;)étoiles/) || corps.match(/(\d[.,]\d|\d) out of 5 stars/);
    return m ? m[1] : null;
  }
  function amazonRecherche(html, base) {
    const out = [];
    for (const { tag, corps } of decouper(html, /<div\b[^>]*data-component-type="s-search-result"[^>]*>/g)) {
      const asin = attr(tag, "data-asin");
      if (!asin || !/^[A-Z0-9]{10}$/.test(asin)) continue;
      const h2 = corps.match(/<h2\b([^>]*)>([\s\S]*?)<\/h2>/);
      let titre = h2 ? texte(h2[2]) : null;
      if (!titre && h2) titre = texte(attr(h2[0], "aria-label"));
      const img = corps.match(/<img\b[^>]*class="s-image"[^>]*>/);
      const { prix, barre } = amazonPrix(corps);
      const avis = corps.match(/aria-label="([\d\s.,\u202f\u00a0]+)\s*(?:évaluations?|notes?|avis|ratings?)/i)
        || corps.match(/s-underline-text">\s*\(?([\d\s.,\u202f\u00a0]+[kK]?)\)?\s*</);
      const ventes = corps.match(/([\d\s.,\u00a0\u202f]+\s*(?:k|K)?\+?)\s*(?:achetés|achats|bought)/);
      out.push(produit("amazon", {
        id: asin, titre, prix: nombre(prix), devise: devise(prix, "EUR"), prix_barre: nombre(barre),
        note: amazonNote(corps), nb_avis: avis ? avis[1] : null, nb_ventes: ventes ? ventes[1] : null,
        image: img ? imageSure("amazon", attr(img[0], "src"), base) : null,
        url: `https://www.amazon.fr/dp/${asin}`,
        sponsorise: /AdHolder/.test(tag) || /s-sponsored-label|puis-sponsored-label|>Sponsorisé</.test(corps),
      }));
    }
    return out;
  }
  function amazonFiche(html, url, base) {
    const asin = idDepuisUrl("amazon", url) || (html.match(/<input[^>]*id="ASIN"[^>]*value="([A-Z0-9]{10})"/) || [])[1];
    if (!asin) return [];
    const t = html.match(/<span\b[^>]*id="productTitle"[^>]*>([\s\S]*?)<\/span>/);
    const imgTag = html.match(/<img\b[^>]*id="landingImage"[^>]*>/);
    let image = null;
    if (imgTag) image = imageSure("amazon", attr(imgTag[0], "data-old-hires") || attr(imgTag[0], "src"), base);
    const i = html.search(/id="(corePrice_feature_div|corePriceDisplay_desktop_feature_div|apex_desktop)"/);
    const zone = i >= 0 ? html.slice(i, i + 20000) : html;
    const { prix, barre } = amazonPrix(zone);
    const prixMain = prix || (zone.match(/<span class="a-offscreen">([^<]+)<\/span>/) || [])[1];
    const zn = html.slice(Math.max(0, html.indexOf('id="acrPopover"')), Math.max(0, html.indexOf('id="acrPopover"')) + 3000);
    const avis = html.match(/id="acrCustomerReviewText"[^>]*>([^<]+)</);
    const marque = html.match(/id="bylineInfo"[^>]*>([^<]+)</);
    return [produit("amazon", {
      id: asin, titre: t ? t[1] : null, prix: nombre(prixMain), devise: devise(prixMain, "EUR"), prix_barre: nombre(barre),
      note: html.indexOf('id="acrPopover"') >= 0 ? amazonNote(zn) : null, nb_avis: avis ? avis[1] : null,
      vendeur: marque ? decoder(marque[1]).replace(/^(Visiter la boutique|Marque\s*:|Visit the)\s*/i, "").replace(/\s*Store$/i, "") : null,
      image, url: `https://www.amazon.fr/dp/${asin}`,
    })];
  }

  // ------------------------------------------------------------------ SHEIN
  function sheinPrix(v) {
    if (v && typeof v === "object") return { n: nombre(premier(v, "amount", "usdAmount")), s: premier(v, "amountWithSymbol") };
    return { n: nombre(v), s: typeof v === "string" ? v : null };
  }
  function sheinDepuisJson(jsons, base) {
    const out = [];
    for (const j of jsons) {
      if (j.ldjson) continue;
      for (const o of trouver(j.donnees, (x) => x.goods_id != null && (x.goods_name || x.goodsName) && (x.salePrice || x.retailPrice))) {
        const vente = sheinPrix(o.salePrice), barre = sheinPrix(o.retailPrice);
        const nomUrl = String(o.goods_url_name || o.goods_name || "produit").trim().replace(/[\s/]+/g, "-");
        const mall = o.mall_name || premier(o, "store_info.title", "storeInfo.title");
        out.push(produit("shein", {
          id: o.goods_id, titre: o.goods_name || o.goodsName, prix: vente.n, devise: devise(vente.s, "EUR"),
          prix_barre: barre.n, note: premier(o, "comment_rank_average", "commentRankAverage", "comment_info.comment_rank_average"),
          nb_avis: premier(o, "comment_num", "commentNum", "comment_info.comment_num"),
          nb_ventes: premier(o, "sold_num", "soldNum", "salesLabel"),
          vendeur: mall || "SHEIN",
          image: imageSure("shein", premier(o, "goods_img", "goodsImg", "original_img"), base),
          url: `https://fr.shein.com/${encodeURIComponent(nomUrl).replace(/%2D/g, "-")}-p-${o.goods_id}.html`,
        }));
      }
    }
    return out;
  }
  function sheinDom(html, base) {
    const out = [];
    for (const { tag, corps } of decouper(html, /<section\b[^>]*class="[^"]*product-card[^"]*"[^>]*>/g)) {
      const lien = corps.match(/href="([^"]*-p-(\d+)(?:-cat-\d+)?\.html[^"]*)"/);
      if (!lien) continue;
      const titre = attr(tag, "aria-label") || attr(tag, "data-title")
        || (corps.match(/<a\b[^>]*-p-\d+[^>]*\s(?:aria-label|title)="([^"]+)"/) || [])[1];
      const prixAttr = (corps.match(/data-price="([\d.,]+)"/) || [])[1];
      const prixTxt = (texte(corps, 5000) || "").match(/(\d[\d\s.]*,\d{2})\s*€|€\s*(\d[\d\s.]*,\d{2})/);
      const img = (corps.match(/(?:data-src|src)="((?:https:)?\/\/img\.ltwebstatic\.com\/[^"]+)"/) || [])[1];
      out.push(produit("shein", {
        id: lien[2], titre, prix: nombre(prixTxt ? prixTxt[1] || prixTxt[2] : prixAttr),
        image: imageSure("shein", img, base), vendeur: "SHEIN",
        url: sansParametres(urlAbsolue(lien[1], base)),
      }));
    }
    return out;
  }

  // ------------------------------------------------------------------ AliExpress
  function aliexpressDepuisJson(jsons, base) {
    const out = [];
    for (const j of jsons) {
      if (j.ldjson) continue;
      for (const o of trouver(j.donnees, (x) => x.productId != null && x.title != null && (x.prices || x.price))) {
        const vente = premier(o, "prices.salePrice", "price.salePrice", "prices.pcPrice") || {};
        const orig = premier(o, "prices.originalPrice", "price.originalPrice") || {};
        const pv = typeof vente === "object" ? (vente.minPrice ?? nombre(vente.formattedPrice)) : nombre(vente);
        const titre = typeof o.title === "object" ? premier(o.title, "displayTitle", "seoTitle") : o.title;
        out.push(produit("aliexpress", {
          id: o.productId, titre, prix: pv, devise: (vente.currencyCode && String(vente.currencyCode).length === 3) ? vente.currencyCode : devise(vente.formattedPrice, "EUR"),
          prix_barre: typeof orig === "object" ? (orig.minPrice ?? nombre(orig.formattedPrice)) : nombre(orig),
          note: premier(o, "evaluation.starRating", "starRating"),
          nb_ventes: premier(o, "trade.tradeDesc", "trade.realTradeCount", "tradeDesc"),
          vendeur: premier(o, "store.storeName", "storeName"),
          image: imageSure("aliexpress", premier(o, "image.imgUrl", "imgUrl", "image"), base),
          url: `https://fr.aliexpress.com/item/${o.productId}.html`,
          sponsorise: !!premier(o, "trace.p4pExposure", "isAd"),
        }));
      }
    }
    return out;
  }
  function aliexpressDom(html, base) {
    const out = [];
    for (const { tag, corps } of decouper(html, /<a\b[^>]*href="[^"]*\/item\/\d+\.html[^"]*"[^>]*>/g)) {
      const id = (tag.match(/\/item\/(\d+)\.html/) || [])[1];
      const h3 = corps.match(/<h3\b[^>]*>([\s\S]*?)<\/h3>/);
      const titre = h3 ? h3[1] : attr(tag, "title");
      const t = texte(corps, 3000) || "";
      const prix = t.match(/(\d[\d\s.]*,\d{1,2})\s*€|€\s*(\d[\d\s.]*,\d{1,2})/);
      const img = (corps.match(/<img\b[^>]*src="([^"]+)"/) || [])[1];
      const ventes = t.match(/([\d\s.,+]+k?\+?)\s*vendu/i);
      const note = t.match(/(\d[.,]\d)\s*(?:\(|★|$)/);
      out.push(produit("aliexpress", {
        id, titre, prix: prix ? nombre(prix[1] || prix[2]) : null, devise: "EUR",
        nb_ventes: ventes ? ventes[1] : null, note: note ? note[1] : null,
        image: imageSure("aliexpress", img, base), url: `https://fr.aliexpress.com/item/${id}.html`,
      }));
    }
    return out;
  }

  // ------------------------------------------------------------------ Alibaba
  function alibabaDepuisJson(jsons, base) {
    const out = [];
    for (const j of jsons) {
      if (j.ldjson) continue;
      const test = (x) => (x.productUrl || x.detailUrl || x.productDetailUrl) && x.title != null && (x.price != null || x.priceV2 || x.promotionPrice)
        && (x.id != null || x.productId != null || x.offerId != null);
      for (const o of trouver(j.donnees, test)) {
        const prixBrut = premier(o, "price", "priceV2.formatPrice", "promotionPrice", "localOriginalPriceRangeStr");
        const lien = lienSur("alibaba", premier(o, "productUrl", "detailUrl", "productDetailUrl"), base);
        if (!lien) continue;
        out.push(produit("alibaba", {
          id: premier(o, "id", "productId", "offerId"), titre: o.title,
          prix: nombre(prixBrut), devise: devise(prixBrut, "USD"),
          quantite_min: premier(o, "moqV2", "moq", "minOrderQuantity"),
          note: premier(o, "reviewScore", "productScore", "supplierScore"),
          nb_avis: premier(o, "reviewCount", "productReviewCount"),
          vendeur: premier(o, "companyName", "supplierName", "supplier.name"),
          image: imageSure("alibaba", premier(o, "mainImage", "imageUrl", "image", "productImage"), base),
          url: sansParametres(lien),
          sponsorise: !!(o.isP4p || o.p4p || o.adInfo),
        }));
      }
    }
    return out;
  }

  // ------------------------------------------------------------------ Temu
  function temuDepuisJson(jsons, base) {
    const out = [];
    for (const j of jsons) {
      if (j.ldjson) continue;
      for (const o of trouver(j.donnees, (x) => x.goodsId != null && x.title && (x.priceInfo || x.price != null || x.priceStr))) {
        const pi = o.priceInfo || {};
        const s = premier(pi, "priceStr", "priceText") || o.priceStr;
        let prix = nombre(s);
        if (prix == null && pi.price != null) prix = nombre(pi.price) / 100;    // centimes
        let barre = nombre(premier(pi, "marketPriceStr") || o.marketPriceStr);
        if (barre == null && pi.marketPrice != null) barre = nombre(pi.marketPrice) / 100;
        const lien = lienSur("temu", o.linkUrl || o.seoLinkUrl, "https://www.temu.com");
        out.push(produit("temu", {
          id: o.goodsId, titre: o.title, prix, devise: devise(s, (pi.currency && String(pi.currency).length === 3) ? pi.currency : "EUR"),
          prix_barre: barre,
          note: premier(o, "comment.goodsScore", "goodsScore"),
          nb_avis: premier(o, "comment.commentNum", "comment.commentNumTips"),
          nb_ventes: premier(o, "salesTipText", "salesTip", "salesNum", "salesTipTextList.0"),
          vendeur: premier(o, "mallName", "mall.name"),
          image: imageSure("temu", premier(o, "thumbUrl", "image.url", "hdThumbUrl"), base),
          url: lien && typePage("temu", lien) === "produit" ? sansParametres(lien) : `https://www.temu.com/fr/goods.html?goods_id=${o.goodsId}`,
          sponsorise: !!o.adInfo,
        }));
      }
    }
    return out;
  }

  // ------------------------------------------------------------------ vérification anti-robot
  /** La boutique affiche-t-elle une page de vérification (captcha) au lieu des produits ? */
  function estVerification(html, url, nbProduits) {
    if (/captcha|punish|\/risk\/|\/challenge|_verification|\/verify\b/i.test(String(url).replace(/[?#].*/, ""))) return true;
    if (nbProduits > 0) return false;
    return /validateCaptcha|x5secdata|_____tmd_____|baxia-punish|geetest|captcha-container|Saisissez les caractères|Enter the characters you see/i.test(html || "");
  }

  // ------------------------------------------------------------------ point d'entrée
  /**
   * analyser(html, url, {referrer}) -> {boutique, page, requete, produits, verification}
   * `page` null (et aucun produit) pour toute page qui n'est ni une recherche ni une fiche produit.
   */
  function analyser(html, url, options = {}) {
    const boutique = boutiqueDepuisUrl(url);
    const vide = { boutique, page: null, requete: null, produits: [], verification: false };
    if (!boutique) return vide;
    const page = typePage(boutique, url);
    if (!page) return { ...vide, verification: estVerification(html, url, 0) };
    let base;
    try { base = new URL(url).origin; } catch (e) { return vide; }
    let requete = requeteDepuisUrl(url);
    if (!requete && page === "produit" && options.referrer && boutiqueDepuisUrl(options.referrer) === boutique) {
      requete = requeteDepuisUrl(options.referrer);
    }
    const jsons = jsonsEmbarques(html || "");
    let listes = [];
    if (boutique === "amazon") listes = [page === "recherche" ? amazonRecherche(html, base) : amazonFiche(html, url, base)];
    else if (boutique === "shein") listes = [sheinDepuisJson(jsons, base), page === "recherche" ? sheinDom(html, base) : []];
    else if (boutique === "aliexpress") listes = [aliexpressDepuisJson(jsons, base), page === "recherche" ? aliexpressDom(html, base) : []];
    else if (boutique === "alibaba") listes = [alibabaDepuisJson(jsons, base)];
    else if (boutique === "temu") listes = [temuDepuisJson(jsons, base)];
    if (page === "produit") listes.push(depuisJsonLd(boutique, jsons, url, base), depuisOpenGraph(boutique, html, url, base));
    let produits = fusionner(listes);
    if (page === "produit") {          // une fiche : seulement le produit de la page
      const id = idDepuisUrl(boutique, url);
      const lui = produits.filter((p) => id && p.id === id);
      produits = lui.length ? lui : produits.slice(0, 1);
    }
    if (options.exclureSponsorises) produits = produits.filter((p) => !p.sponsorise);
    return { boutique, page, requete, produits, verification: estVerification(html, url, produits.length) };
  }

  const API = {
    BOUTIQUES, boutiqueDepuisUrl, typePage, requeteDepuisUrl, urlRecherche, nombre, entier, devise, texte,
    decoder, jsonsEmbarques, blocEquilibre, imageSure, estVerification, analyser, MAX_PRODUITS,
  };
  if (typeof module !== "undefined" && module.exports) module.exports = API;
  else racine.ComparateurParseurs = API;
})(typeof globalThis !== "undefined" ? globalThis : this);
