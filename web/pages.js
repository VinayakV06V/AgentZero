// History, profile, log in and create account.
import { accountsOn, connect, currentUser, explain, history, onUser, saveSetting, settings, wasMember } from './accounts.js';
import { headline } from './ask.js';

const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const view = (name) => $(`[data-view=${name}]`);
const go = (path) => { location.hash = path; };

export function createPages({ onCalm, onSwitch }) {
  /* who is here */
  let last;
  if (wasMember) $$('.top [data-guest]').forEach((e) => { e.hidden = true; });
  onUser((u) => {
    $$('[data-guest]').forEach((e) => { e.hidden = !!u; }); $$('[data-member]').forEach((e) => { e.hidden = !u; });
    if (u) {
      $$('.face').forEach((e) => { e.textContent = u.name.trim().charAt(0).toUpperCase(); });
      $('[data-email]').textContent = u.email; $('[data-form=rename] input').value = u.name;
      $('.unverified').hidden = u.confirmed || !u.password; $('[data-newpass]').hidden = !u.password;
    }
    if (last !== undefined && last !== (u?.id ?? null)) { onSwitch(); if (!view('history').hidden) openHistory(); }
    last = u?.id ?? null;
    if (u && (!view('login').hidden || !view('signup').hidden)) go('/ask');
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
    $('.where', hist).textContent = currentUser() ? 'Saved in your account.' : 'Saved only in this browser.';
    clear.hidden = !all.length;
    past.replaceChildren(...all.map((x, i) => {
      const li = document.createElement('li'), a = document.createElement('a'), b = document.createElement('b'), s = document.createElement('span'), t = document.createElement('time'), d = document.createElement('button');
      li.style.setProperty('--i', Math.min(i, 10)); a.href = `#/ask/saved/${x.id}`; b.textContent = x.q; s.textContent = headline(x); t.textContent = day(x.at); t.dateTime = new Date(x.at).toISOString();
      d.type = 'button'; d.className = 'quiet'; d.textContent = 'Delete'; d.setAttribute('aria-label', `Delete: ${x.q}`);
      d.onclick = async () => { d.disabled = true; try { await history.drop(x.id); } catch { hnote.textContent = 'That did not work. Please try again.'; d.disabled = false; return; } const next = li.nextElementSibling || li.previousElementSibling; li.remove(); if (next) $('a', next).focus(); else openHistory(); };
      a.append(b, s, t); li.append(a, d); return li;
    }));
    if (!all.length) { const li = document.createElement('li'), a = document.createElement('a'); li.className = 'none'; a.href = '#/ask'; a.className = 'cta'; a.textContent = 'Ask your first question'; li.append(a); past.append(li); }
  }
  clear.onclick = async () => {
    if (!sure) { sure = true; clear.textContent = 'Really delete all?'; return; }
    try { await history.clear(); openHistory(); } catch { hnote.textContent = 'That did not work. Please try again.'; }
  };

  /* settings */
  $$('[data-setting]').forEach((box) => { box.checked = settings[box.dataset.setting]; box.onchange = () => { saveSetting(box.dataset.setting, box.checked); if (box.dataset.setting === 'calm') onCalm(box.checked); }; });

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
  const profile = view('profile'), ask = $('.sure', profile);
  $('[data-form=rename]').onsubmit = (e) => { e.preventDefault(); act(profile, (b) => b.rename(values(e.target).name), 'Name saved.'); };
  $('[data-verify]').onclick = () => act(profile, (b) => b.verify(), 'The link is on its way.');
  $('[data-newpass]').onclick = () => act(profile, (b) => b.reset(currentUser().email), 'A link to set a new password is on its way.');
  $('[data-remove]').onclick = () => { ask.hidden = false; $('[data-keep]').focus(); };
  $('[data-keep]').onclick = () => { ask.hidden = true; $('[data-remove]').focus(); };
  $('[data-remove-now]').onclick = async () => { if (await act(profile, (b) => b.remove(), 'Your account is deleted.')) ask.hidden = true; };
  $$('[data-logout]').forEach((b) => { b.onclick = async () => { if (await act(profile, (x) => x.logOut())) go('/'); }; });

  return { open(name) { if (name === 'history') openHistory(); if (name === 'profile') { ask.hidden = true; $('.note', profile).textContent = ''; } if ((name === 'login' || name === 'signup') && currentUser()) go('/profile'); } };
}
