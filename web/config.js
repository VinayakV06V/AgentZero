// The website's Firebase project (docs/WEBSITE.md). With null here, accounts are off.
// These values are public by design: firestore.rules decide who can read what. Never put a Gemini key here.
export const firebase = {
  apiKey: 'AIzaSyD1Y6MDVPX7DF9YSQLt4dT4bb4uYuTN8eQ',
  authDomain: 'agentzero-site.firebaseapp.com',
  projectId: 'agentzero-site',
  appId: '1:923166999525:web:292c15d3d4d87b9a15a50c',
};
export const emulators = null;   // for tests: { auth: 'http://127.0.0.1:9099', firestore: 8080 }
// On your own computer, without Firebase, you get a practice account that asks for no password.
export const practice = !firebase && ['localhost', '127.0.0.1'].includes(location.hostname);
