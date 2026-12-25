// Accounts and saved history with Firebase. A member's profile is users/<their id>, their questions are in its history.
import * as F from './vendor/firebase.min.js';

const KEEP = 50;

export function createBackend(config, { emulators } = {}) {
  const app = F.initializeApp(config), auth = F.getAuth(app), db = F.getFirestore(app);
  if (emulators) { F.connectAuthEmulator(auth, emulators.auth, { disableWarnings: true }); F.connectFirestoreEmulator(db, 'localhost', emulators.firestore); }
  const plain = (u) => u && { id: u.uid, name: u.displayName || '', since: Date.parse(u.metadata.creationTime), email: u.email || '', confirmed: u.emailVerified, password: u.providerData.some((p) => p.providerId === 'password') };
  const me = () => F.doc(db, 'users', auth.currentUser.uid);
  const mine = () => F.collection(db, 'users', auth.currentUser.uid, 'history');
  const newest = () => F.getDocs(F.query(mine(), F.orderBy('at', 'desc')));

  return {
    onUser(f) { F.onAuthStateChanged(auth, () => f(plain(auth.currentUser))); },
    async signUp({ email, password }) {
      const { user } = await F.createUserWithEmailAndPassword(auth, email, password);
      F.sendEmailVerification(user).catch(() => {});   // the profile page offers to send it again
    },
    logIn: ({ email, password }) => F.signInWithEmailAndPassword(auth, email, password),
    google: () => F.signInWithPopup(auth, new F.GoogleAuthProvider()),
    reset: (email) => F.sendPasswordResetEmail(auth, email),
    verify: () => F.sendEmailVerification(auth.currentUser),
    logOut: () => F.signOut(auth),
    async remove() {
      // Firebase refuses to delete an account after an old login, so check that before deleting the history.
      const age = Date.now() - new Date(auth.currentUser.metadata.lastSignInTime).getTime();
      if (age > 4 * 60e3) throw Object.assign(new Error('old login'), { code: 'auth/requires-recent-login' });
      await this.history.clear(); await F.deleteDoc(me()); await F.deleteUser(auth.currentUser);
    },
    profile: {
      async get() { const d = await F.getDoc(me()); return d.exists() ? d.data() : null; },
      save: (p) => F.setDoc(me(), p),
    },
    history: {
      async list() { return (await newest()).docs.slice(0, KEEP).map((d) => ({ ...JSON.parse(d.data().data), id: d.id, at: d.data().at })); },
      async add(entry) {
        const { id, at, ...rest } = entry, old = (await newest()).docs, batch = F.writeBatch(db);
        old.filter((d, i) => i >= KEEP - 1 || (d.data().q === entry.q && (JSON.parse(d.data().data).from || '') === (entry.from || ''))).forEach((d) => batch.delete(d.ref));
        batch.set(F.doc(mine(), id), { at, q: entry.q, data: JSON.stringify(rest) });
        await batch.commit();
      },
      drop: (id) => F.deleteDoc(F.doc(mine(), id)),
      async clear() { const batch = F.writeBatch(db); (await newest()).docs.forEach((d) => batch.delete(d.ref)); await batch.commit(); },
    },
  };
}
