// Firebase web config is public by design (it identifies the project; it is not a secret).
import { initializeApp } from 'firebase/app'
import { GoogleAuthProvider, getAuth, signInWithPopup, signOut } from 'firebase/auth'

const app = initializeApp({
  apiKey: 'AIzaSyCgqWI_tcomLfCGb15BaE9J5kiaDQMV0LE',
  authDomain: 'whatsapp-d8c76.firebaseapp.com',
  projectId: 'whatsapp-d8c76',
  appId: '1:59449664889:web:25cc4b8c49b6c9daac7ba8',
})

// Opens the Google account chooser and returns a Firebase ID token for the backend to verify.
export async function googleIdToken() {
  const auth = getAuth(app)
  const result = await signInWithPopup(auth, new GoogleAuthProvider())
  const token = await result.user.getIdToken()
  await signOut(auth).catch(() => {})   // the backend issues its own session; nothing else to keep in the browser
  return token
}
