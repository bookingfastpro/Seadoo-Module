// Genere les icones NautiX (PWA, iPhone, favicon) a partir du logo du tableau de bord :
// « N » encre marine + « X » jaune bouee fonce, police Big Shoulders Display 800, fond clair.
// Usage : node make-icons.js <police.ttf> <dossier_node_modules> <dossier_sortie>
// Prerequis : npm i opentype.js sharp, et la police Big Shoulders Display 800 en .ttf
// (Google Fonts). Les icones sont deja dans dashboard/icons : a relancer seulement pour les changer.
const path = require('path');
const fs = require('fs');
const [fontPath, modules, outDir] = process.argv.slice(2);
const opentype = require(path.join(modules, 'opentype.js'));
const sharp = require(path.join(modules, 'sharp'));

const INK = '#0E2A3B', XCOL = '#B87F00', BG = '#F9FBFA', FOAM = '#E9F0EE';
const font = opentype.loadSync(fontPath);

// Chemin SVG du texte, centre dans un carre de `size`, hauteur des capitales = `capRatio` x size.
function textPaths(size, capRatio, xOffset = 0) {
  const unitsCap = font.tables.os2.sCapHeight || 700;
  const fontSize = (size * capRatio) / (unitsCap / font.unitsPerEm);
  const gap = fontSize * 0.04;
  const n = font.getPath('N', 0, 0, fontSize), x = font.getPath('X', 0, 0, fontSize);
  const bn = n.getBoundingBox(), bx = x.getBoundingBox();
  const total = (bn.x2 - bn.x1) + gap + (bx.x2 - bx.x1);
  const left = (size - total) / 2 + xOffset;
  const baseline = size / 2 + (size * capRatio) / 2;
  const pn = font.getPath('N', left - bn.x1, baseline, fontSize);
  const px = font.getPath('X', left + (bn.x2 - bn.x1) + gap - bx.x1, baseline, fontSize);
  return `<path d="${pn.toPathData(2)}" fill="${INK}"/><path d="${px.toPathData(2)}" fill="${XCOL}"/>`;
}

// Petite houle sous les lettres, rappel du fond de carte marine de l'ecran de connexion.
function swell(size, y, w) {
  const x0 = (size - w) / 2, h = size * 0.018, seg = w / 4;
  let d = `M${x0} ${y}`;
  for (let i = 0; i < 4; i++) d += ` q${seg / 2} ${i % 2 ? h : -h} ${seg} 0`;
  return `<path d="${d}" fill="none" stroke="#0B7A8C" stroke-width="${size * 0.022}" stroke-linecap="round" opacity=".85"/>`;
}

function svgIcon(size, { radius = 0.22, cap = 0.46, maskable = false } = {}) {
  const r = maskable ? 0 : size * radius;
  const c = maskable ? cap * 0.78 : cap;          // zone sure des icones adaptatives : ~80 % au centre
  const capH = size * c;
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}">
  <rect width="${size}" height="${size}" rx="${r}" fill="${BG}"/>
  <rect x="${size * 0.04}" y="${size * 0.04}" width="${size * 0.92}" height="${size * 0.92}" rx="${Math.max(0, r - size * 0.04)}" fill="none" stroke="${FOAM}" stroke-width="${size * 0.012}" opacity="${maskable ? 0 : 1}"/>
  <g transform="translate(0 ${-size * 0.035})">${textPaths(size, c)}</g>
  ${swell(size, size / 2 + capH / 2 + size * 0.045, size * (maskable ? 0.34 : 0.44))}
</svg>`;
}

(async () => {
  fs.mkdirSync(outDir, { recursive: true });
  const jobs = [
    ['icon-192.png', 192, {}],
    ['icon-512.png', 512, {}],
    ['icon-maskable-512.png', 512, { maskable: true }],
    ['apple-touch-icon.png', 180, { maskable: true }],   // iOS arrondit lui-meme les coins
    ['favicon-32.png', 32, { radius: 0.18, cap: 0.56 }],
  ];
  for (const [name, size, opt] of jobs) {
    await sharp(Buffer.from(svgIcon(size, opt))).png().toFile(path.join(outDir, name));
    console.log('ecrit', name);
  }
  fs.writeFileSync(path.join(outDir, 'favicon.svg'), svgIcon(64, { radius: 0.2, cap: 0.52 }));
  console.log('ecrit favicon.svg');
})();
