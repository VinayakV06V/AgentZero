// Who is using the page, and where their history lives.
// Guests: this browser only. Members: Firebase, loaded only when config.js has a project.
import { emulators, firebase, practice } from './config.js';

const HISTORY = 'az-history', SETTINGS = 'az-settings', MEMBER = 'az-member', KEEP = 50, MAX_ENTRY = 30000;
const memory = {};   // used when the browser does not let us save (a private window, or storage is full)
const read = (key, other) => { if (key in memory) return memory[key]; try { return JSON.parse(localStorage.getItem(key)) ?? other; } catch { return other; } };
const write = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); delete memory[key]; } catch { memory[key] = value; } };

export const settings = { sql: false, calm: false, ...read(SETTINGS, {}) };
export const saveSetting = (key, value) => { settings[key] = value; write(SETTINGS, settings); };

// A very wide answer is cut, so that it fits in one saved entry.
const fit = (entry) => { const e = { ...entry, rows: [...entry.rows] }; while (e.rows.length > 1 && JSON.stringify(e).length > MAX_ENTRY) { e.rows.length = Math.ceil(e.rows.length / 2); e.more = true; } return e; };

// The same question about the same files replaces the older answer.
export const sameAs = (a) => (b) => a.q === b.q && (a.from || '') === (b.from || '');

const guest = {
  async list() { return read(HISTORY, []); },
  async add(entry) { write(HISTORY, [entry, ...read(HISTORY, []).filter((e) => !sameAs(entry)(e))].slice(0, KEEP)); },
  async drop(id) { write(HISTORY, read(HISTORY, []).filter((e) => e.id !== id)); },
  async clear() { write(HISTORY, []); },
};

let backend = null, user = null, settled = !firebase && !practice, wake;
const listeners = new Set();
export const ready = new Promise((ok) => { wake = ok; if (settled) ok(); });   // resolves when we know if someone is logged in
export const accountsOn = !settled;
export const wasMember = accountsOn && read(MEMBER, false);   // so that the page does not flash "Log in" at a member
export const currentUser = () => user;
export const onUser = (f) => { listeners.add(f); if (settled) f(user); };
export const history = {
  list: async () => { await ready; return (user ? backend.history : guest).list(); },
  add: async (entry) => { await ready; return (user ? backend.history : guest).add(fit(entry)); },
  drop: async (id) => { await ready; return (user ? backend.history : guest).drop(id); },
  clear: async () => { await ready; return (user ? backend.history : guest).clear(); },
};

let loading = null;
export function connect() {      // safe to call many times
  if (!accountsOn) return Promise.reject(new Error('off'));
  loading ??= (async () => {
    backend = firebase ? (await import('./firebase-backend.js')).createBackend(firebase, { emulators }) : (await import('./practice-backend.js')).createBackend();
    let turn = 0;
    backend.onUser(async (u) => {
      const mine = ++turn;
      if (u) try { u.profile = await backend.profile.get(); } catch { u.unread = true; }   // unread: we could not look, so do not ask everything again
      if (mine !== turn) return;
      if (u?.profile?.name) u.name = u.profile.name;
      user = u; settled = true; write(MEMBER, !!u); wake(); listeners.forEach((f) => f(u));
    });
    return backend;
  })().catch((e) => { loading = null; settled = true; wake(); listeners.forEach((f) => f(null)); throw e; });
  return loading;
}

export async function saveProfile(profile) {
  await (await connect()).profile.save(profile);
  user = { ...user, name: profile.name, profile, unread: false }; listeners.forEach((f) => f(user));
}

const WORDS = {
  'auth/invalid-credential': 'The email or password is not right.',
  'auth/wrong-password': 'The email or password is not right.',
  'auth/user-not-found': 'The email or password is not right.',
  'auth/invalid-email': 'That does not look like an email address.',
  'auth/email-already-in-use': 'That email already has an account. Log in instead.',
  'auth/weak-password': 'Please choose a longer password.',
  'auth/password-does-not-meet-requirements': 'Please choose a longer password.',
  'auth/too-many-requests': 'Too many tries. Please wait a few minutes.',
  'auth/network-request-failed': 'There is no connection. Check your internet and try again.',
  'auth/unauthorized-domain': 'Google login is not switched on for this address. On your own computer, open the site with localhost, not 127.0.0.1.',
  'auth/popup-blocked': 'Your browser blocked the Google window. Allow pop-ups and try again.',
  'auth/account-exists-with-different-credential': 'That email already uses another way to log in.',
  'auth/requires-recent-login': 'To be safe, log out, log in again, and then delete your account.',
};
export const explain = (e) => (['auth/popup-closed-by-user', 'auth/cancelled-popup-request'].includes(e?.code) ? '' : WORDS[e?.code] || 'That did not work. Please try again.');
