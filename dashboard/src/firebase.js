// Import the functions you need from the SDKs you need
import { initializeApp } from "firebase/app";
import { getFirestore } from "firebase/firestore";
// TODO: Add SDKs for Firebase products that you want to use
// https://firebase.google.com/docs/web/setup#available-libraries

// Your web app's Firebase configuration
// For Firebase JS SDK v7.20.0 and later, measurementId is optional
const firebaseConfig = {
  apiKey: "AIzaSyBvsB6JWYFhLLo5M2Jx8TDxVIL2hBK0ndQ",
  authDomain: "elderkeep-free.firebaseapp.com",
  projectId: "elderkeep-free",
  storageBucket: "elderkeep-free.firebasestorage.app",
  messagingSenderId: "822788184164",
  appId: "1:822788184164:web:61f125710d5a1383aae771"
};

// Initialize Firebase
const app = initializeApp(firebaseConfig);
export const db = getFirestore(app);