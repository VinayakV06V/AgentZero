// Accounts are off until this holds your Firebase project's web config (docs/WEBSITE.md).
// These values are public by design: firestore.rules decide who can read what. Never put a Gemini key here.
export const firebase = null;
export const emulators = null;   // for tests: { auth: 'http://127.0.0.1:9099', firestore: 8080 }
// On your own computer, without Firebase, you get a practice account that asks for no password.
export const practice = !firebase && ['localhost', '127.0.0.1'].includes(location.hostname);
