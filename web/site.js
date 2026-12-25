// Starts the page: the opening, moving between pages, and what the 3D shape does on each.
import { accountsOn, connect, settings } from './accounts.js';
import { createAsk } from './ask.js';
import { createPages } from './pages.js';
import { createStage } from './scene.js';

const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const root = document.documentElement, body = document.body;
const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
const calm = () => still || settings.calm;
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), mix = (a, b, t) => a + (b - a) * t;
const blend = (a, b, t) => ({ x: mix(a.x, b.x, t), y: mix(a.y, b.y, t), size: mix(a.size, b.size, t) });

let stage = null, open = false, view = null;
root.classList.toggle('calm', calm());
try { stage = createStage($('#stage'), { still: calm() }); } catch (e) { root.classList.add('no3d'); console.warn('3D is not available here', e); }

const views = Object.fromEntries($$('.view').map((v) => [v.dataset.view, v]));
const ask = createAsk(views.ask, stage);
const pages = createPages({ onCalm() { root.classList.toggle('calm', calm()); stage?.still(calm()); }, onSwitch: ask.clear });

$$('.sixty').forEach((b) => { b.innerHTML = Array.from({ length: 60 }, (_, i) => `<i class="${i < 47 ? 'y' : ''}" style="transition-delay:${i * 14}ms"></i>`).join(''); });

/* cards lean towards the pointer */
$$('.deck li').forEach((c) => {
  c.addEventListener('pointermove', (e) => { if (calm()) return; const r = c.getBoundingClientRect(); c.style.setProperty('--ry', ((e.clientX - r.left) / r.width - .5) * 16 + 'deg'); c.style.setProperty('--rx', (.5 - (e.clientY - r.top) / r.height) * 14 + 'deg'); });
  c.addEventListener('pointerleave', () => { c.style.removeProperty('--rx'); c.style.removeProperty('--ry'); });
});

/* things that arrive as you scroll */
const seen = new IntersectionObserver((list) => list.forEach((e) => { if (e.isIntersecting) { e.target.classList.add('in'); seen.unobserve(e.target); } }), { threshold: .12 });
$$('.herofoot,.how h2,.score>div,.start h2,.start li,.about section>div').forEach((e) => { e.classList.add('rise'); seen.observe(e); });

/* scrolling decides what the 3D shape is and where it sits, on the two long pages */
const HOME = ['sphere', 'ask', 'data', 'bars', 'zero'];
const sections = $$('[data-shape]', views.about), ABOUT = sections.map((s) => s.dataset.shape);
const cards = $$('.deck li'), deck = $('.deck'), how = $('.how'), score = $('.score');
const here = (el, vh) => clamp((vh * .75 - el.getBoundingClientRect().top) / (vh * .6));   // 0 before it arrives, 1 once it is here
let active = -1;

function follow() {
  const vh = innerHeight, phone = innerWidth <= 820, wide = Math.min(1, innerWidth / vh / 1.6);
  const left = phone ? { x: 0, y: 1.25, size: .56 } : { x: -2.35 * wide, y: 0, size: .92 }, right = phone ? left : { x: 2.3 * wide, y: 0, size: .95 };
  if (view === 'home') {
    const pin = clamp(-how.getBoundingClientRect().top / (how.offsetHeight - vh)), a = here(how, vh), s = here(score, vh);
    const step = Math.min(2, pin * 3 - .0001), at = Math.max(0, Math.floor(step)), part = clamp((step - at - .55) / .45), n = Math.min(2, Math.round(at + part));
    const shape = s > 0 ? 3 + s : a < 1 ? a : at >= 2 ? 3 : 1 + at + part;
    if (n !== active) {
      active = n;
      cards.forEach((li, i) => { li.classList.toggle('on', i === n); li.classList.toggle('past', i < n); li.classList.toggle('gone', i < n - (phone ? 0 : 1)); });
      deck.style.setProperty('--p', phone ? n : Math.max(0, n - 1));
    }
    stage?.scroll(HOME, shape, blend(blend(phone ? { x: 0, y: .06, size: .5 } : { x: 0, y: .22, size: 1.02 }, left, a), right, s));
  } else if (view === 'about') {
    const parts = sections.map((s) => here(s, vh)), shape = clamp(parts.reduce((a, b) => a + b) - 1, 0, ABOUT.length - 1), i = Math.min(Math.floor(shape), ABOUT.length - 2);
    const side = (k) => (sections[k].dataset.side === 'right' ? left : right);   // the shape sits opposite the words
    stage?.scroll(ABOUT, shape, blend(side(i), side(i + 1), shape - i));
  } else stage?.place(phone ? { x: 0, y: 1.72, size: .34 } : { x: -2.35 * wide, y: 0, size: .92 });
}
let due = false;
const soon = () => { if (!due) { due = true; requestAnimationFrame(() => { due = false; follow(); }); } };   // at most once per frame
addEventListener('scroll', soon, { passive: true }); addEventListener('resize', () => { active = -1; soon(); });

/* moving between pages */
const spots = new Map();   // where you were on each page, for the back button
let first = true, leaving = 0;
function route() {
  if (location.hash && !location.hash.startsWith('#/')) return;
  const [name, ...rest] = location.hash.slice(2).split('/'), next = views[name || 'home'] ? name || 'home' : 'home';
  const back = window.history.state?.seen; window.history.replaceState({ seen: true }, '');   // a page we have been on: the back or forward button
  const swap = () => {
    for (const name in views) views[name].hidden = name !== next;
    const changed = view !== next;
    view = next; const v = views[view]; v.classList.remove('out');
    document.title = v.dataset.title;
    $$('.top nav a').forEach((a) => { if (a.hash === `#/${view}`) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current'); });
    if (changed || rest.length) scrollTo({ top: back ? spots.get(next) || 0 : 0, behavior: 'instant' });
    if (changed && !calm()) { v.classList.remove('arrive'); void v.offsetWidth; v.classList.add('arrive'); }
    if (v.dataset.shape && view !== 'ask') stage?.show(v.dataset.shape);
    active = -1; follow();
    if (view === 'ask') ask.open(rest); else pages.open(view);
    if (!first) $('h1', v).focus({ preventScroll: true });
    first = false;
  };
  if (open) enter(true);
  clearTimeout(leaving);
  if (!view || view === next || calm()) return swap();
  views[view].classList.add('out'); stage?.rush(); leaving = setTimeout(swap, 180);
}
document.addEventListener('click', (e) => { const a = e.target.closest('a[href^="#/"]'); if (!a) return; spots.set(view, scrollY); if (a.hash === (location.hash || '#/')) { e.preventDefault(); scrollTo({ top: 0, behavior: calm() ? 'instant' : 'smooth' }); } });
addEventListener('hashchange', route);

/* the opening page */
function enter(fast) {
  if (!open) return; open = false; body.classList.add('leaving'); follow();
  const done = () => { body.classList.remove('opening', 'leaving', 'formed'); follow(); };
  if (stage) stage.enter(done, fast || calm()); else done();
}
function start() {
  open = true; scrollTo({ top: 0, behavior: 'instant' }); body.classList.add('opening'); body.classList.remove('leaving', 'formed');
  const ready = () => open && body.classList.add('formed'); if (stage) stage.play(ready); else ready();
}
$('#enter').onclick = () => enter();
$('#replay').onclick = () => { if (view !== 'home') { location.hash = '/'; setTimeout(start, 250); } else start(); };
addEventListener('wheel', (e) => { if (open && e.deltaY > 4) enter(); }, { passive: true });
let y0 = 0; addEventListener('touchstart', (e) => { y0 = e.touches[0].clientY; }, { passive: true }); addEventListener('touchmove', (e) => { if (open && y0 - e.touches[0].clientY > 40) enter(); }, { passive: true });

route();
if (view === 'home') start(); else { open = true; enter(true); }   // a link to one page opens that page
if (accountsOn) connect().catch(() => {});
window.preview = { stage, enter };
