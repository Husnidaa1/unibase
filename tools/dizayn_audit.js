// Barcha sahifalar: toshish, JS xato, qorong'i rejimda yorug' fonli elementlar
const { chromium } = require('playwright');
const [TID] = [process.env.TALABA_ID || '1'];
const PAGES = ['/', '/talabalar/', `/talabalar/${TID}/`, `/talabalar/${TID}/?tab=baholar`, '/talabalar/yangi/', '/fakultetlar/', '/kafedralar/', '/yonalishlar/',
  '/guruhlar/', '/kontingent/', '/kontingent/harakatlar/', '/kontingent/buyruq/', '/ai/', '/smart-data/', '/smart-data/?ai=1', '/smart-data/tarix/',
  '/malumotlar-bazasi/?tab=er', '/malumotlar-bazasi/?tab=jadvallar', '/malumotlar-bazasi/?tab=sql', '/malumotlar-bazasi/?tab=statistika',
  '/smart-reports/', '/smart-reports/?tab=saqlangan', '/smart-reports/?tab=avto', '/smart-reports/?tab=shablon', '/hisobotlar/',
  '/hisobotlar/barchasi/', '/import/', '/xavfsizlik/', '/ozgarishlar/', '/boshqaruv/', '/qidiruv/?q=Karimov'];
(async () => {
  const mode = process.argv[2] || 'all';
  const b = await chromium.launch();
  for (const [w, h, nom] of [[1672, 941, 'desktop'], [1024, 768, 'tablet'], [390, 844, 'mobil']]) {
    if (mode !== 'all' && mode !== nom) continue;
    for (const theme of (process.argv[3] ? [process.argv[3]] : ['light', 'dark'])) {
      const ctx = await b.newContext({ viewport: { width: w, height: h } });
      const p = await ctx.newPage(); const errs = [];
      p.on('pageerror', e => errs.push(e.message));
      await p.goto('http://127.0.0.1:8000/kirish/'); await p.fill('#id_username', 'admin'); await p.fill('#id_password', 'admin123');
      await Promise.all([p.waitForNavigation(), p.click('button')]);
      await p.evaluate(t => localStorage.setItem('ub-theme', t), theme);
      for (const u of PAGES) {
        errs.length = 0;
        await p.goto('http://127.0.0.1:8000' + u); await p.waitForTimeout(250);
        const r = await p.evaluate((theme) => {
          const sw = document.documentElement.scrollWidth, vw = window.innerWidth, out = [];
          if (sw > vw + 1) {
            document.querySelectorAll('.content *').forEach(e => { const r = e.getBoundingClientRect(); if (r.right > vw + 1 && r.width > 0 && !e.closest('.table-wrap,.er-wrap,.road')) out.push((e.className && e.className.baseVal === undefined ? e.className : e.tagName).toString().slice(0, 40)); });
          }
          // Karta ichidan chiqib ketgan elementlar (kesilgan matn)
          const kes = [];
          document.querySelectorAll('.content .card, .content .stat, .content .tile, .content .kpi, .content .scard').forEach(c => {
            if (c.closest('.table-wrap') || c.classList.contains('dbv-canvas-card')) return;
            const cr = c.getBoundingClientRect();
            c.querySelectorAll('*').forEach(e => {
              if (e.closest('.table-wrap,.er-wrap,.menu,.dropdown .menu,canvas,svg,.road,.chart-box,.modal-bg,.s-art,.sec-uni')) return;
              const r = e.getBoundingClientRect();
              if (r.width > 0 && r.height > 0 && (r.right > cr.right + 2 || r.left < cr.left - 2)) kes.push((typeof e.className === 'string' && e.className ? e.className.split(' ')[0] : e.tagName) + '@' + (typeof c.className === 'string' ? c.className.split(' ').slice(0,2).join('.') : ''));
            });
          });
          out.push(...kes.map(k => 'KES:' + k));
          const light = [];
          if (theme === 'dark') {
            document.querySelectorAll('.content *').forEach(e => {
              if (e.closest('.dbv-canvas-card,.dbv-side,.pf2-qr,.ai2-logo,svg,canvas')) return;
              const bg = getComputedStyle(e).backgroundColor; const m = bg.match(/\d+/g);
              if (m && m.length >= 3 && (m[3] === undefined || +m[3] > 0.5) && +m[0] > 215 && +m[1] > 215 && +m[2] > 215) {
                const r = e.getBoundingClientRect(); if (r.width > 30 && r.height > 14) light.push(e.tagName + '.' + (e.className.baseVal === undefined ? e.className : '').toString().split(' ').slice(0, 2).join('.'));
              }
            });
          }
          return { sw, vw, over: [...new Set(out)].slice(0, 8), light: [...new Set(light)].slice(0, 8) };
        }, theme);
        const kesil = r.over.filter(x => x.startsWith('KES:')); const bad = r.sw > r.vw + 1 || r.light.length || errs.length || kesil.length;
        if (bad) console.log(`[${nom}/${theme}] ${u}` + (r.sw > r.vw + 1 ? ` TOSHISH ${r.sw}>${r.vw}` : '') + (kesil.length ? ' ' + kesil.join(',') : '') + (r.light.length ? ` OQ: ${r.light.join(',')}` : '') + (errs.length ? ` JS: ${errs[0]}` : ''));
      }
      await ctx.close();
    }
  }
  console.log('tayyor'); await b.close();
})();
