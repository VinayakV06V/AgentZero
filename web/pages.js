// History, profile, log in and create account.
import { accountsOn, connect, currentUser, explain, history, onUser, saveProfile, saveSetting, settings, wasMember } from './accounts.js';
import { AVATARS, draw, paint, shrink } from './avatars.js';
import { headline } from './ask.js';
import { practice } from './config.js';

const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const view = (name) => $(`[data-view=${name}]`);
const go = (path) => { location.hash = path; };

export function createPages({ onCalm, onSwitch }) {
  /* who is here */
  let last;
  if (wasMember) {   // show a member their own buttons at once; the picture and the profile wait for Firebase
    $$('[data-guest]').forEach((e) => { e.hidden = true; }); $$('[data-view=home] [data-member], [data-view=about] [data-member], [data-view=ask] [data-member]').forEach((e) => { e.hidden = false; });
  }
  onUser((u) => {
    $$('[data-guest]').forEach((e) => { e.hidden = !!u; }); $$('[data-member]').forEach((e) => { e.hidden = !u; });
    if (u) {
      $$('.face').forEach((e) => paint(e, u.name || u.email, u.profile?.picture));
      $('.who-name').textContent = u.name; $('[data-email]').textContent = u.email;
      $$('.faces button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.face === (u.profile?.picture || '')));
      $('.unverified').hidden = u.confirmed || !u.password; $('[data-newpass]').hidden = !u.password;
    }
    if (last !== undefined && last !== (u?.id ?? null)) { onSwitch(last === null); if (!view('history').hidden) openHistory(); }
    if (last !== (u?.id ?? null) && !view('profile').hidden) openProfile();
    last = u?.id ?? null;
    if (u && !u.profile && !u.unread) go('/welcome');
    else if (u && ['login', 'signup', 'welcome'].some((n) => !view(n).hidden)) go('/ask');
    else if (!u && !view('welcome').hidden) go('/signup');
  });

  /* history */
  const past = $('.past'), hist = view('history'), clear = $('[data-clear]', hist), hnote = $('.note', hist);
  let sure = false, look = 0;
  const day = (t) => new Date(t).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
  async function openHistory() {
    const mine = ++look; sure = false; clear.textContent = 'Clear all'; hnote.textContent = '';
    let all;
    try { all = await history.list(); } catch { if (mine === look) hnote.textContent = 'Your history could not be opened. Check your internet and try again.'; return; }
    if (mine !== look) return;
    $('.where', hist).textContent = currentUser() ? 'Answers you saved, kept in your account. The newest 50 stay.' : 'Answers you saved, kept only in this browser. The newest 50 stay.';
    clear.hidden = !all.length;
    past.replaceChildren(...all.map((x, i) => {
      const li = document.createElement('li'), a = document.createElement('a'), b = document.createElement('b'), s = document.createElement('span'), t = document.createElement('time'), d = document.createElement('button');
      li.style.setProperty('--i', Math.min(i, 10)); a.href = `#/ask/saved/${x.id}`; b.textContent = x.q; s.textContent = headline(x) + (x.from ? `, from ${x.from}` : ''); t.textContent = day(x.at); t.dateTime = new Date(x.at).toISOString();
      d.type = 'button'; d.className = 'quiet'; d.textContent = 'Delete'; d.setAttribute('aria-label', `Delete: ${x.q}`);
      d.onclick = async () => { d.disabled = true; try { await history.drop(x.id); } catch { hnote.textContent = 'That did not work. Please try again.'; d.disabled = false; return; } const next = li.nextElementSibling || li.previousElementSibling; li.remove(); if (next) $('a', next).focus(); else openHistory(); };
      a.append(b, s, t); li.append(a, d); return li;
    }));
    if (!all.length) { const li = document.createElement('li'), a = document.createElement('a'); li.className = 'none'; a.href = '#/ask'; a.className = 'cta'; a.textContent = 'Ask a question and save the answer'; li.append(a); past.append(li); }
  }
  clear.onclick = async () => {
    if (!sure) { sure = true; clear.textContent = 'Really delete all?'; return; }
    try { await history.clear(); openHistory(); } catch { hnote.textContent = 'That did not work. Please try again.'; }
  };

  /* settings */
  const tick = () => $$('[data-setting]').forEach((box) => { box.checked = settings[box.dataset.setting]; }); tick();
  $$('[data-setting]').forEach((box) => { box.onchange = () => { saveSetting(box.dataset.setting, box.checked); if (box.dataset.setting === 'calm') onCalm(box.checked); }; });

  /* accounts */
  const act = async (where, job, done = '') => {      // runs one account action and says how it went
    const note = $('.note', where), buttons = $$('button', where); note.textContent = ''; buttons.forEach((b) => { b.disabled = true; }); where.setAttribute('aria-busy', true);
    try { await job(await connect()); note.textContent = done; return true; } catch (e) { note.textContent = explain(e); return false; } finally { buttons.forEach((b) => { b.disabled = false; }); where.removeAttribute('aria-busy'); }
  };
  const values = (form) => Object.fromEntries([...new FormData(form)].map(([k, v]) => [k, k === 'password' ? v : v.trim()]));
  const empty = (form) => { $$('[type=password]', form).forEach((i) => { i.value = ''; }); };
  const jobs = { login: (b, v) => b.logIn(v), signup: (b, v) => b.signUp(v) };
  for (const name of ['login', 'signup']) {
    const page = view(name), form = $('form', page);
    form.onsubmit = async (e) => { e.preventDefault(); if (await act(form, (b) => jobs[name](b, values(form)))) empty(form); };
    $('[data-google]', page).onclick = () => act(form, (b) => b.google());
    if (!accountsOn) { $('.off', page).hidden = false; form.hidden = true; }   // never collect a password that goes nowhere
  }
  $('[data-forgot]').onclick = () => {
    const form = $('form', view('login')), email = form.email;
    if (!email.value || !email.checkValidity()) { $('.note', form).textContent = 'Type your email above first.'; email.focus(); return; }
    act(form, (b) => b.reset(email.value.trim()).catch((e) => { if (e.code !== 'auth/user-not-found') throw e; }), 'If that email has an account, a link to set a new password is on its way.');
  };
  if (practice) for (const name of ['login', 'signup']) {
    const form = $('form', view(name)); form.password.closest('label').remove(); form.email.value = 'practice@example.com'; $('[data-forgot]', form)?.remove(); $('[data-google]', form).textContent = 'Use the practice account';
    $('.or', form).textContent = 'Practice mode: there is no password, and everything stays in this browser.';
  }

  /* the second step of a new account */
  const welcome = $('form', view('welcome')), today = new Date();
  const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const adult = iso(new Date(today.getFullYear() - 18, today.getMonth(), today.getDate())); welcome.date.max = iso(today);
  const details = (form) => { const v = values(form); return Object.fromEntries(['name', 'phone', 'work', 'level', 'about'].filter((k) => v[k]).map((k) => [k, v[k]])); };
  const showSql = (level) => { saveSetting('sql', level === 'good'); tick(); };   // people who read SQL see it straight away
  welcome.onsubmit = (e) => {
    e.preventDefault(); const date = welcome.date.value;
    if (date > adult) { $('.note', welcome).textContent = 'AgentZero accounts are for people aged 18 and over. Check the date, or delete this account and look around as a guest.'; welcome.date.focus(); return; }
    act(welcome, async () => { const p = { ...details(welcome), born: +date.slice(0, 4) }; await saveProfile(p); showSql(p.level); welcome.reset(); go('/ask'); });
  };
  $('[data-leave]').onclick = async () => { if (await act(welcome, (b) => b.remove())) { welcome.reset(); go('/'); } };

  /* profile */
  const profile = view('profile'), ask = $('.sure', profile), form = $('[data-form=details]'), photo = $('[data-photo]');
  const change = (what, done) => act(profile, () => { const p = { ...currentUser().profile, ...what }; for (const k in p) if (p[k] === '') delete p[k]; return saveProfile(p); }, done);
  const fill = (f, p) => { for (const k of ['name', 'phone', 'work', 'about']) if (f[k]) f[k].value = p[k] || ''; for (const r of f.level) r.checked = r.value === p.level; };
  form.onsubmit = async (e) => { e.preventDefault(); const before = currentUser().profile?.level, v = { phone: '', work: '', about: '', ...details(form) }; if (await change(v, 'Details saved.') && v.level !== before) showSql(v.level); };
  $('.faces').append(...['', ...Object.keys(AVATARS)].map((name) => {
    const b = document.createElement('button'); b.type = 'button'; b.dataset.face = name; b.setAttribute('aria-label', name || 'First letter'); b.setAttribute('aria-pressed', 'false');
    if (name) b.append(draw(name)); else b.textContent = 'Aa';
    b.onclick = () => change({ picture: name }, 'Picture saved.'); return b;
  }));
  $('[data-upload]').onclick = () => photo.click();
  photo.onchange = async () => {
    const file = photo.files[0]; photo.value = ''; if (!file) return;
    let picture; try { picture = await shrink(file); } catch { $('.note', profile).textContent = 'That file could not be read as a picture. Try a JPG or PNG.'; return; }
    change({ picture }, 'Photo saved.');
  };
  async function openProfile() {
    ask.hidden = true; $('.note', profile).textContent = ''; const u = currentUser(); if (!u) return;
    fill(form, u.profile || { name: u.name });
    openStats();
  }
  async function openStats() {
    const u = currentUser();
    $('[data-stat=since]').textContent = new Date(u.since).toLocaleDateString('en-GB', { month: 'short', year: 'numeric' });
    const all = await history.list().catch(() => []); $('[data-stat=saved]').textContent = all.length; $('[data-stat=days]').textContent = new Set(all.map((x) => new Date(x.at).toDateString())).size;
  }
  $('[data-export]').onclick = () => act(profile, async () => {
    const u = currentUser(), a = document.createElement('a'), all = { email: u.email, memberSince: new Date(u.since).toISOString(), profile: u.profile, history: await history.list() };
    a.href = URL.createObjectURL(new Blob([JSON.stringify(all, null, 2)], { type: 'application/json' })); a.download = 'agentzero-my-data.json'; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  }, 'Your data is in your downloads.');
  $('[data-verify]').onclick = () => act(profile, (b) => b.verify(), 'The link is on its way.');
  $('[data-newpass]').onclick = () => act(profile, (b) => b.reset(currentUser().email), 'A link to set a new password is on its way.');
  $('[data-remove]').onclick = () => { ask.hidden = false; $('[data-keep]').focus(); };
  $('[data-keep]').onclick = () => { ask.hidden = true; $('[data-remove]').focus(); };
  $('[data-remove-now]').onclick = async () => { if (await act(profile, (b) => b.remove(), 'Your account is deleted.')) ask.hidden = true; };
  $$('[data-logout]').forEach((b) => { b.onclick = async () => { if (await act(profile, (x) => x.logOut())) go('/'); }; });

  return { open(name) { if (name === 'history') openHistory(); if (name === 'profile') openProfile();
    const u = currentUser(), fresh = u && !u.profile && !u.unread;
    if (name === 'welcome') { if (!u) go('/signup'); else if (!fresh) go('/profile'); else if (!welcome.name.value) welcome.elements.name.value = u.name; }
    else if (fresh && ['login', 'signup', 'profile', 'history'].includes(name)) go('/welcome'); else if (u && (name === 'login' || name === 'signup')) go('/profile');
  } };
}
