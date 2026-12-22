// Records a ~58 s walkthrough of the live site: title card, real clicks with a
// cursor and ripple, zooms, numbered captions, closing card. Video only; add
// music with beat.py and ffmpeg (see demo/README.md).
//
//   npm i playwright && npx playwright install chromium
//   node demo/record.js            -> demo/out/<id>.webm
const { chromium } = require('playwright');
const path = require('path');
const BASE = 'https://kungfoomanchu.github.io/tavily-hackathon-starter/';
const OUT = path.join(__dirname, 'out');
const W = 1920, H = 1080;

// Overlays: cursor, click ripple, step caption, toast, and a zoomable stage wrapping the page.
const INIT = `
(() => {
  const ACC = '#E07A3F';
  function setup() {
    if (document.getElementById('__cursor') || !document.body) return;
    const stage = document.createElement('div');
    stage.id = '__stage';
    while (document.body.firstChild) stage.appendChild(document.body.firstChild);
    document.body.appendChild(stage);
    stage.style.transition = 'transform 900ms cubic-bezier(.65,0,.35,1)';
    stage.style.willChange = 'transform';

    const css = document.createElement('style');
    css.textContent = \`
      #__cursor{position:fixed;left:-60px;top:-60px;width:26px;height:26px;border-radius:50%;
        background:\${ACC};border:3px solid #fff;box-shadow:0 3px 12px rgba(0,0,0,.35);
        z-index:2147483647;pointer-events:none;transform:translate(-50%,-50%);transition:transform .12s}
      .__ripple{position:fixed;width:20px;height:20px;border-radius:50%;border:4px solid \${ACC};
        z-index:2147483646;pointer-events:none;transform:translate(-50%,-50%) scale(1);
        animation:__rip .6s ease-out forwards}
      @keyframes __rip{to{transform:translate(-50%,-50%) scale(5);opacity:0}}
      #__cap{position:fixed;left:48px;bottom:48px;z-index:2147483645;pointer-events:none;
        display:flex;align-items:center;gap:18px;padding:18px 30px 18px 18px;border-radius:999px;
        background:rgba(20,22,30,.88);color:#fff;font:600 30px/1.2 Inter,Helvetica,Arial,sans-serif;
        box-shadow:0 10px 40px rgba(0,0,0,.35);opacity:0;transform:translateY(30px);
        transition:opacity .45s, transform .45s cubic-bezier(.2,.8,.2,1)}
      #__cap.on{opacity:1;transform:none}
      #__cap b{display:inline-flex;align-items:center;justify-content:center;width:48px;height:48px;
        border-radius:50%;background:\${ACC};color:#14161E;font-weight:800}
      #__toast{position:fixed;right:48px;top:110px;z-index:2147483645;pointer-events:none;
        padding:22px 30px;border-radius:18px;background:#fff;color:#14161E;
        font:600 26px/1.3 Inter,Helvetica,Arial,sans-serif;border-left:10px solid \${ACC};
        box-shadow:0 16px 50px rgba(0,0,0,.25);opacity:0;transform:translateX(40px);
        transition:opacity .4s, transform .4s cubic-bezier(.2,.8,.2,1)}
      #__toast.on{opacity:1;transform:none}
      #__toast small{display:block;font-weight:400;font-size:22px;color:#555}\`;
    document.head ? document.head.appendChild(css) : document.body.appendChild(css);

    const cur = document.createElement('div'); cur.id = '__cursor'; document.body.appendChild(cur);
    const cap = document.createElement('div'); cap.id = '__cap'; document.body.appendChild(cap);
    const toast = document.createElement('div'); toast.id = '__toast'; document.body.appendChild(toast);
    const pos = JSON.parse(sessionStorage.getItem('__cur') || 'null');
    if (pos) { cur.style.left = pos[0] + 'px'; cur.style.top = pos[1] + 'px'; }
    document.addEventListener('mousemove', e => { cur.style.left = e.clientX + 'px'; cur.style.top = e.clientY + 'px';
      sessionStorage.setItem('__cur', JSON.stringify([e.clientX, e.clientY])); }, true);
    document.addEventListener('mousedown', e => {
      cur.style.transform = 'translate(-50%,-50%) scale(.7)';
      const r = document.createElement('div'); r.className = '__ripple';
      r.style.left = e.clientX + 'px'; r.style.top = e.clientY + 'px';
      document.body.appendChild(r); setTimeout(() => r.remove(), 700);
    }, true);
    document.addEventListener('mouseup', () => cur.style.transform = 'translate(-50%,-50%)', true);
  }
  function el(q) {
    if (q.startsWith('h2:') || q.startsWith('h2next:')) {
      const [k, t] = [q.split(':')[0], q.slice(q.indexOf(':') + 1)];
      const h = [...document.querySelectorAll('h2')].find(x => x.textContent.trim().startsWith(t));
      return k === 'h2' ? h : h && h.nextElementSibling;
    }
    return document.querySelector(q);
  }
  window.__caption = (n, text) => { const c = document.getElementById('__cap');
    c.classList.remove('on'); setTimeout(() => { c.innerHTML = '<b>' + n + '</b>' + text; c.classList.add('on'); }, 150); };
  window.__toast = (t, s) => { const x = document.getElementById('__toast');
    x.innerHTML = t + (s ? '<small>' + s + '</small>' : ''); x.classList.add('on');
    setTimeout(() => x.classList.remove('on'), 2600); };
  window.__center = (q, ms) => new Promise(res => { const e = el(q); if (!e) return res();
    const r = e.getBoundingClientRect(); const dy = r.top + r.height / 2 - innerHeight / 2;
    const s0 = scrollY, t0 = performance.now();
    const ease = t => t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
    (function step(now) { const t = Math.min(1, (now - t0) / ms); scrollTo(0, s0 + dy * ease(t));
      t < 1 ? requestAnimationFrame(step) : res(); })(performance.now()); });
  window.__zoom = (q, s) => { const e = el(q), st = document.getElementById('__stage'); if (!e) return;
    const r = e.getBoundingClientRect(), sr = st.getBoundingClientRect();
    st.style.transformOrigin = (r.left + r.width / 2 - sr.left) + 'px ' + (r.top + r.height / 2 - sr.top) + 'px';
    st.style.transform = 'scale(' + s + ')'; };
  window.__unzoom = () => { const st = document.getElementById('__stage'); if (st) st.style.transform = 'none'; };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', setup); else setup();
})();`;

const CARD = (title, sub, url) => `<!doctype html><html><head>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;800&display=swap">
<style>
html,body{margin:0;height:100%;background:radial-gradient(circle at 30% 20%,#3B2A6B 0,#14161E 60%);overflow:hidden}
.w{height:100%;display:flex;flex-direction:column;justify-content:center;padding:0 160px;font-family:Inter,Helvetica,Arial,sans-serif;color:#fff}
.e{font-size:30px;font-weight:600;letter-spacing:6px;text-transform:uppercase;color:#F08A55;animation:in .7s .1s both}
h1{font-size:150px;font-weight:800;margin:18px 0 10px;letter-spacing:-4px;animation:in .8s .35s both}
p{font-size:44px;color:#C9CED8;margin:0;animation:in .8s .7s both}
.u{margin-top:48px;display:inline-block;font-size:34px;font-weight:600;color:#14161E;background:#E07A3F;padding:18px 34px;border-radius:999px;animation:in .8s 1s both;align-self:flex-start}
.bar{position:absolute;left:0;bottom:0;height:10px;background:linear-gradient(90deg,#6C5CE7,#E84393,#E07A3F);animation:grow 2.6s .2s ease-out both}
@keyframes in{from{opacity:0;transform:translateY(40px)}to{opacity:1;transform:none}}
@keyframes grow{from{width:0}to{width:100%}}
</style></head><body><div class="w"><div class="e">${sub[0]}</div><h1>${title}</h1><p>${sub[1]}</p>${url ? `<div class="u">${url}</div>` : ''}</div><div class="bar"></div></body></html>`;

const sleep = ms => new Promise(r => setTimeout(r, ms));
async function glide(page, x, y, steps = 28) { await page.mouse.move(x, y, { steps }); }
async function hoverEl(page, loc, steps = 28) {
  const b = await loc.boundingBox(); await glide(page, b.x + b.width / 2, b.y + b.height / 2, steps); return b; }
async function clickEl(page, loc, pause = 350) {
  await hoverEl(page, loc); await sleep(pause);
  await page.mouse.down(); await sleep(110); await page.mouse.up(); }
// Click a link and wait until the new page (with its overlays) is ready.
async function clickNav(page, loc) {
  const nav = page.waitForEvent('framenavigated', { timeout: 15000 });
  await clickEl(page, loc); await nav;
  await page.waitForLoadState('networkidle');
  await page.waitForFunction(() => !!window.__caption && document.getElementById('__cap'));
  await sleep(150); }
const cap = (page, n, t) => page.evaluate(([n, t]) => window.__caption(n, t), [n, t]);
const center = (page, q, ms = 900) => page.evaluate(([q, ms]) => window.__center(q, ms), [q, ms]);
const zoom = (page, q, s) => page.evaluate(([q, s]) => window.__zoom(q, s), [q, s]);
const unzoom = page => page.evaluate(() => window.__unzoom());
async function smooth(page, dy, ms) {
  await page.evaluate(([dy, ms]) => new Promise(res => { const s0 = scrollY, t0 = performance.now();
    const ease = t => t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
    (function step(now) { const t = Math.min(1, (now - t0) / ms); scrollTo(0, s0 + dy * ease(t));
      t < 1 ? requestAnimationFrame(step) : res(); })(performance.now()); }), [dy, ms]); }

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: W, height: H }, acceptDownloads: true,
    recordVideo: { dir: OUT, size: { width: W, height: H } } });
  await ctx.grantPermissions(['clipboard-read', 'clipboard-write'], { origin: 'https://kungfoomanchu.github.io' });
  await ctx.addInitScript(INIT);
  const page = await ctx.newPage();
  const t0 = Date.now(); const mark = l => console.log(((Date.now() - t0) / 1000).toFixed(1) + 's ' + l);

  // Title card
  await page.setContent(CARD('Durham Weekend', ['Live demo', 'What’s worth it this weekend in Durham, NC'], ''), { waitUntil: 'networkidle' });
  mark('title'); await sleep(3200);

  // 1. Home
  await page.goto(BASE, { waitUntil: 'networkidle' }); mark('home');
  await glide(page, 1500, 300, 1);
  await cap(page, 1, 'This weekend’s picks, ranked by evidence');
  await sleep(900);
  await zoom(page, '.card', 1.18); await sleep(1100);
  await hoverEl(page, page.locator('.card .reason').first(), 35); await sleep(1300);
  await unzoom(page); await sleep(900);

  // 2. Copy for agent
  await cap(page, 2, 'One click copies a pick for your AI assistant');
  await clickEl(page, page.locator('[data-copy]').first()); await sleep(1600);

  // 3. Scroll the cards
  await cap(page, 3, 'Every card: date, reason, tickets, calendar');
  await glide(page, 960, 600, 20);
  await smooth(page, 1100, 1800); await sleep(500);
  await smooth(page, 900, 1500); await sleep(600);
  await smooth(page, -2000, 1400); await sleep(400);

  // 4. Open the #1 pick
  await clickNav(page, page.locator('h2 a').first()); mark('event');
  await cap(page, 4, 'Why it ranks: six signals, scored by Claude');
  await sleep(500);
  await center(page, 'h2next:Why it ranks', 1200); await sleep(200);
  await zoom(page, 'h2next:Why it ranks', 1.3); await sleep(1300);
  const bars = page.locator('.score').first();
  if (await bars.count()) { await hoverEl(page, bars, 30); }
  await sleep(1200); await unzoom(page); await sleep(800);

  // 5. Evidence
  await cap(page, 5, 'Every point is backed by a source');
  await center(page, 'h2next:Evidence', 1300); await sleep(300);
  await zoom(page, 'h2next:Evidence', 1.2); await sleep(900);
  const links = page.locator('ul.links li');
  for (let i = 0; i < 3 && i < await links.count(); i++) { await hoverEl(page, links.nth(i), 18); await sleep(450); }
  await unzoom(page); await sleep(700);

  // 6. Add to calendar
  await smooth(page, -99999, 1200); await sleep(300);
  await cap(page, 6, 'Add to your calendar in one click');
  const dl = page.waitForEvent('download', { timeout: 5000 }).catch(() => null);
  await clickEl(page, page.locator('a.btn', { hasText: 'Add to calendar' }).first());
  const d = await dl;
  await page.evaluate(n => window.__toast('Calendar event downloaded', n + ' · opens in Apple, Google or Outlook'),
    d ? d.suggestedFilename() : 'event.ics');
  await sleep(2400);

  // 7. Plan ahead
  await clickNav(page, page.locator('nav a', { hasText: 'Plan ahead' }).first()); mark('plan');
  await cap(page, 7, 'Plan ahead: shows that may sell out');
  await sleep(700);
  await zoom(page, '.badge.ticket-limited', 1.6); await sleep(1300);
  const limited = page.locator('.badge.ticket-limited').first();
  if (await limited.count()) { await hoverEl(page, limited, 30); }
  await sleep(1300);
  await unzoom(page); await sleep(700);
  await smooth(page, 1300, 1800); await sleep(400);

  // 8. For agents
  await smooth(page, 99999, 1000); await sleep(300);
  await clickNav(page, page.locator('footer a', { hasText: 'llms.txt' }).first()); mark('llms');
  await cap(page, 8, 'Built for AI agents too: llms.txt and weekend.json');
  await sleep(600);
  await zoom(page, 'pre', 1.25); await sleep(1500);
  await smooth(page, 420, 1600); await sleep(1600);
  await unzoom(page); await sleep(500);

  // Closing card
  await page.setContent(CARD('Durham Weekend', ['Try it', 'Tavily finds it. Claude ranks it. You go.'], 'kungfoomanchu.github.io/tavily-hackathon-starter'), { waitUntil: 'networkidle' });
  mark('outro'); await sleep(4200);

  const video = page.video();
  await ctx.close(); await browser.close();
  console.log('video', await video.path(), ((Date.now() - t0) / 1000).toFixed(1) + 's');
})();
