// Analyse automatique des etapes de l'assistant de decodage CAN.
//
// Chaque etape terminee porte un resume envoye par le boitier, un tableau par
// identifiant CAN :
//   [id, trames, dlc, [min x8], [max x8], [moyenne x8], [moy. 16 bits BE x7], [moy. 16 bits LE x7]]
// et la valeur lue au compteur pendant l'etape (ref_value, de type ref_kind).
//
// Pour chaque signal (regime, vitesse...), on essaie chaque champ possible
// (octet seul, paire d'octets gros- ou petit-boutiste) de chaque identifiant et
// on cherche une relation  valeur = brut x echelle + decalage  qui colle a toutes
// les etapes. Les meilleurs candidats sont proposes ; un clic les envoie au boitier.
(function (root) {
  'use strict';

  // Etapes guidees, dans l'ordre. ref : signal relu au compteur pendant l'etape.
  // zero : signaux qui valent forcement 0 pendant l'etape (moteur coupe).
  const STEPS = [
    { key: 'base', label: 'Contact mis, moteur coupé', ref: null, zero: ['rpm', 'speed_kmh'], secs: 30,
      help: 'Réveille le jet-ski (bouton Start ou clé) SANS démarrer le moteur. Attends 30 s puis Terminer.' },
    { key: 'idle', label: 'Moteur au ralenti', ref: 'rpm', placeholder: 'ex. 1700', secs: 30,
      help: 'Démarre le moteur et laisse-le au ralenti. Note le régime affiché au compteur. Uniquement sur l’eau ou avec le refroidissement branché.' },
    { key: 'rpm3000', label: 'Régime stable vers 3000 tr/min', ref: 'rpm', placeholder: 'ex. 3000', secs: 20,
      help: 'Maintiens la gâchette pour rester stable autour de 3000 tr/min et note le régime exact affiché.' },
    { key: 'rpm4500', label: 'Régime stable vers 4500 tr/min', ref: 'rpm', placeholder: 'ex. 4500', secs: 20,
      help: 'Sur l’eau, zone dégagée. Reste stable autour de 4500 tr/min et note le régime affiché.' },
    { key: 'v15', label: 'Vitesse stable vers 15 km/h', ref: 'speed_kmh', placeholder: 'ex. 15', secs: 20,
      help: 'Navigue en ligne droite à vitesse constante. Note la vitesse affichée au compteur (ou sur le GPS d’un téléphone).' },
    { key: 'v35', label: 'Vitesse stable vers 35 km/h', ref: 'speed_kmh', placeholder: 'ex. 35', secs: 20,
      help: 'Même chose vers 35 km/h, en ligne droite, zone dégagée.' },
    { key: 'v55', label: 'Vitesse stable vers 55 km/h', ref: 'speed_kmh', placeholder: 'ex. 55', secs: 20,
      help: 'Même chose vers 55 km/h, seulement si les conditions le permettent.' },
    { key: 'fuel', label: 'Niveau de carburant', ref: 'fuel_pct', placeholder: 'ex. 75', secs: 20,
      help: 'Moteur coupé ou au ralenti. Note le niveau de carburant affiché, en %. (Faire une 2e fois après un plein améliore le résultat.)' },
    { key: 'hours', label: 'Heures moteur', ref: 'engine_hours', placeholder: 'ex. 42.3', secs: 20,
      help: 'Note les heures moteur affichées au compteur.' },
  ];

  const SIGNALS = {
    rpm: { label: 'Régime', unit: 'tr/min', minRange: 300 },
    speed_kmh: { label: 'Vitesse', unit: 'km/h', minRange: 5 },
    fuel_pct: { label: 'Carburant', unit: '%', minRange: 5 },
    engine_hours: { label: 'Heures moteur', unit: 'h', minRange: 1 },
  };

  // Echelles « rondes » courantes dans les calculateurs.
  const NICE = [1, 2, 4, 0.5, 0.25, 0.125, 0.1, 0.2, 0.05, 0.01, 0.4, 100 / 255, 1 / 60, 0.001];

  function snap(k) {
    for (const n of NICE) if (Math.abs(k - n) / n < 0.03) return n;
    return k;
  }

  // Tous les champs lisibles dans un resume : [{key, id, s, l, be, get(entry)}]
  function fieldsOf(entry) {
    const [id, , dlc] = entry;
    const out = [];
    for (let b = 0; b < dlc; b++) out.push({ key: `${id}:${b}:1`, id, s: b, l: 1, be: true, x: (e) => e[5][b], rng: (e) => e[4][b] - e[3][b] });
    for (let b = 0; b + 1 < dlc; b++) {
      out.push({ key: `${id}:${b}:2:be`, id, s: b, l: 2, be: true, x: (e) => e[6][b], rng: (e) => Math.max(e[4][b] - e[3][b], 0) * 256 });
      out.push({ key: `${id}:${b}:2:le`, id, s: b, l: 2, be: false, x: (e) => e[7][b], rng: (e) => Math.max(e[4][b + 1] - e[3][b + 1], 0) * 256 });
    }
    return out;
  }

  // Points de reference pour un signal : etapes qui le donnent, + etapes ou il vaut 0.
  function pointsFor(steps, kind) {
    const pts = [];
    for (const st of steps) {
      if (st.state !== 'done' || !st.summary || !Array.isArray(st.summary.ids)) continue;
      const tpl = STEPS.find((t) => t.key === st.step_key);
      let y = null;
      if (st.ref_kind === kind && st.ref_value != null && st.ref_value !== '') y = Number(st.ref_value);
      else if (tpl && tpl.zero && tpl.zero.includes(kind)) y = 0;
      if (y === null || !Number.isFinite(y)) continue;
      const byId = new Map(st.summary.ids.map((e) => [e[0], e]));
      pts.push({ y, byId, label: st.label });
    }
    return pts;
  }

  function fit(xs, ys) {
    const n = xs.length;
    const mx = xs.reduce((a, b) => a + b, 0) / n, my = ys.reduce((a, b) => a + b, 0) / n;
    let sxx = 0, sxy = 0, syy = 0;
    for (let i = 0; i < n; i++) { sxx += (xs[i] - mx) ** 2; sxy += (xs[i] - mx) * (ys[i] - my); syy += (ys[i] - my) ** 2; }
    if (sxx === 0 || syy === 0) return null;
    const k = sxy / sxx;
    return { k, o: my - k * mx, r2: (sxy * sxy) / (sxx * syy) };
  }

  // Candidats pour un signal, du meilleur au moins bon (max `limit`).
  function analyze(steps, kind, limit = 5) {
    const pts = pointsFor(steps, kind);
    const distinct = new Set(pts.map((p) => p.y)).size;
    if (!pts.length) return { kind, points: 0, candidates: [], need: 'Fais au moins une étape qui donne cette valeur.' };
    // Identifiants presents dans toutes les etapes utiles.
    let ids = [...pts[0].byId.keys()].filter((id) => pts.every((p) => p.byId.has(id)));
    const cands = [];
    for (const id of ids) {
      for (const f of fieldsOf(pts[0].byId.get(id))) {
        if (pts.some((p) => f.s + f.l > p.byId.get(id)[2])) continue;
        const xs = pts.map((p) => f.x(p.byId.get(id)));
        if (distinct >= 2) {
          const r = fit(xs, pts.map((p) => p.y));
          if (!r || r.k <= 0) continue;                         // ces signaux croissent avec la valeur brute
          let k = snap(r.k);
          let o = pts.reduce((a, p, i) => a + (p.y - k * xs[i]), 0) / pts.length;
          const maxY = Math.max(...pts.map((p) => Math.abs(p.y)), 1);
          if (Math.abs(o) < maxY * 0.01) o = 0;              // decalage negligeable : bruit de mesure
          const err = Math.max(...pts.map((p, i) => Math.abs(k * xs[i] + o - p.y))) / maxY;
          if (err > 0.15) continue;
          // Score : ajustement, petite erreur, decalage proche de 0, 16 bits pour les grandes valeurs.
          let score = r.r2 - err - Math.min(Math.abs(o) / maxY, 0.5) * 0.3;
          if (kind === 'rpm' && f.l === 2) score += 0.05;
          if (!NICE.includes(k)) score -= 0.05;                 // echelle non « ronde » : moins probable
          if (distinct === 2) score -= 0.1;                     // 2 points : n'importe quel champ s'aligne
          cands.push({ ...pick(f), k, o: round(o), score, err, r2: r.r2, xs, ys: pts.map((p) => p.y), labels: pts.map((p) => p.label) });
        } else {
          // Une seule valeur connue : on cherche brut x echelle ronde ≈ valeur.
          const y = pts[0].y, x = xs[0];
          if (!(x > 0)) continue;
          for (const k of NICE) {
            const v = x * k;
            const err = Math.abs(v - y) / Math.max(Math.abs(y), 1);
            if (err > 0.02) continue;
            // Stabilite : la valeur ne doit pas bouger pendant l'etape (carburant, heures).
            const e = pts[0].byId.get(id);
            const unstable = f.rng(e) * k > Math.max(Math.abs(y) * 0.05, 1);
            cands.push({ ...pick(f), k, o: 0, score: 1 - err - (unstable ? 0.5 : 0) - (k === 1 ? 0 : 0.01), err, r2: null, xs, ys: [y], labels: [pts[0].label] });
          }
        }
      }
    }
    cands.sort((a, b) => b.score - a.score);
    const seen = new Set(), best = [];
    for (const c of cands) {
      const k = `${c.id}:${c.s}:${c.l}:${c.be}`;
      if (seen.has(k)) continue;
      seen.add(k);
      best.push(c);
      if (best.length >= limit) break;
    }
    return {
      kind, points: pts.length, distinct, candidates: best,
      need: (kind === 'rpm' || kind === 'speed_kmh') && distinct < 3
        ? `Résultat peu fiable : seulement ${distinct} valeur${distinct > 1 ? 's' : ''} connue${distinct > 1 ? 's' : ''} (moteur coupé compris). Termine au moins ${3 - distinct} étape${3 - distinct > 1 ? 's' : ''} de plus avec une autre valeur.`
        : kind === 'fuel_pct' && distinct < 2 ? 'Une seule valeur : plusieurs champs peuvent correspondre. Refaire l’étape après un plein rend le résultat sûr.' : '',
    };
  }

  function pick(f) { return { id: f.id, s: f.s, l: f.l, be: f.be }; }
  function round(v) { return Math.round(v * 1000) / 1000; }

  // Entree au format attendu par le firmware (applySignalsJson).
  function toSignal(kind, c) {
    return { n: kind, id: c.id, s: c.s, l: c.l, be: c.be, k: c.k, o: c.o };
  }

  function describe(c) {
    const field = c.l === 1 ? `octet ${c.s}` : `octets ${c.s}-${c.s + 1} (${c.be ? 'gros-boutiste' : 'petit-boutiste'})`;
    const scale = c.k === 1 ? '' : ` × ${Number(c.k.toPrecision(4))}`;
    const off = c.o ? ` ${c.o > 0 ? '+' : '−'} ${Math.abs(c.o)}` : '';
    return `ID 0x${c.id.toString(16).toUpperCase()} · ${field} · valeur = brut${scale}${off}`;
  }

  // Ligne a coller dans firmware/include/profiles/<modele>.h (pour garder le resultat dans le code).
  function profileLine(kind, c) {
    return `{"${kind}", 0x${c.id.toString(16).toUpperCase()}, ${c.s}, ${c.l}, ${c.be}, ${Number(c.k.toPrecision(6))}f, ${c.o}f},`;
  }

  const api = { STEPS, SIGNALS, analyze, toSignal, describe, profileLine };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.SeadooDecode = api;
})(typeof window !== 'undefined' ? window : globalThis);
