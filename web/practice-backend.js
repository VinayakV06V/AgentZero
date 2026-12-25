// A pretend account for trying the website on your own computer without Firebase. It has the same
// functions as firebase-backend.js, asks for no password, and keeps everything in this browser.
const KEY = 'az-practice';

export function createBackend() {
  let all = { user: null, profile: null, history: [] };
  try { all = JSON.parse(localStorage.getItem(KEY)) || all; } catch { /* storage is off: it lasts until you close the page */ }
  const told = new Set(), keep = () => { try { localStorage.setItem(KEY, JSON.stringify(all)); } catch { /* as above */ } };
  const set = async (email) => { all.user = email && { id: 'practice', name: '', email, confirmed: true, password: false, since: all.user?.since || Date.now() }; keep(); told.forEach((f) => f(all.user && { ...all.user })); };
  const enter = ({ email }) => set(email);
  return {
    onUser(f) { told.add(f); f(all.user && { ...all.user }); },
    signUp: enter, logIn: enter, google: () => set('practice@example.com'),
    reset: async () => {}, verify: async () => {}, logOut: () => set(null),
    async remove() { all = { user: null, profile: null, history: [] }; await set(null); },
    profile: { get: async () => all.profile, async save(p) { all.profile = p; keep(); } },
    history: {
      list: async () => all.history,
      async add(e) { all.history = [e, ...all.history.filter((x) => x.q !== e.q || (x.from || '') !== (e.from || ''))].slice(0, 50); keep(); },
      async drop(id) { all.history = all.history.filter((x) => x.id !== id); keep(); },
      async clear() { all.history = []; keep(); },
    },
  };
}
