import os
import json
import base64
import asyncio
import re
import io
from datetime import datetime

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel 
from dotenv import load_dotenv
from PIL import Image

import google.generativeai as genai
from elevenlabs.client import ElevenLabs 
from elevenlabs import VoiceSettings      

import firebase_admin
from firebase_admin import credentials, firestore
import speech_recognition as sr
from pydub import AudioSegment

load_dotenv()

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], 
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- CONFIGURATION ---
ELEVEN_KEY = os.getenv("ELEVENLABS_API_KEY")
VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "piTKgcLEGmPE4e6mEKli") 
GEMINI_KEY = os.getenv("GEMINI_API_KEY") 
CREDENTIALS_PATH = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")

# 1. Initialize Firebase
if not firebase_admin._apps:
    cred_val = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
    if cred_val and cred_val.startswith("{"):
        cred = credentials.Certificate(json.loads(cred_val))
    else:
        cred = credentials.Certificate(CREDENTIALS_PATH)
    firebase_admin.initialize_app(cred)

try:
    db = firestore.client()
except Exception as e:
    print(f"⚠️ DB Warning: {e}")

# 2. Initialize Gemini
genai.configure(api_key=GEMINI_KEY)
# We use a separate model instance for pure extraction tasks
extraction_model = genai.GenerativeModel("gemini-2.5-flash")

# 3. Initialize ElevenLabs
eleven = ElevenLabs(api_key=ELEVEN_KEY)

# --- HELPERS ---

def get_user_profile(user_id="arthur_01"):
    try:
        doc = db.collection("users").document(user_id).get()
        if doc.exists:
            data = doc.to_dict()
            name = data.get("name", "Unknown")
            # ✅ FIX: Treat "Friend" as Unknown so we can re-onboard
            if name in ["Unknown", "", "Friend"]:
                return (None, data) 
            return name, data
        return None, {}
    except: return None, {}

def update_user_name(user_id, new_name):
    try:
        db.collection("users").document(user_id).set({"name": new_name}, merge=True)
        print(f"💾 Saved name: {new_name}")
    except Exception as e: print(f"⚠️ DB Error: {e}")

def trigger_family_alert(user_name, alert_type, message):
    try:
        db.collection("alerts").add({
            "user_name": user_name,
            "type": alert_type, 
            "message": message,
            "timestamp": datetime.now(),
            "status": "active"
        })
        print(f"🚨 ALERT: [{alert_type}] {message}")
    except Exception as e: print(f"❌ Alert Error: {e}")

def check_safety_risk(text):
    text = text.lower()
    if any(w in text for w in ["help me", "i fell", "pain", "emergency"]): return "CRISIS"
    if any(w in text for w in ["want to go home", "let me out", "who are you people"]): return "WANDERING"
    return "SAFE"

def transcribe_audio(file_path):
    r = sr.Recognizer()
    with sr.AudioFile(file_path) as source:
        try: return r.recognize_google(r.record(source))
        except: return ""

def text_to_speech(text):
    try:
        audio = eleven.text_to_speech.convert(
            voice_id=VOICE_ID,
            optimize_streaming_latency="0",
            output_format="mp3_22050_32",
            text=text,
            model_id="eleven_turbo_v2",
            voice_settings=VoiceSettings(stability=0.8, similarity_boost=0.75, style=0.0, use_speaker_boost=True)
        )
        return base64.b64encode(b"".join(audio)).decode('utf-8')
    except Exception as e:
        print(f"❌ TTS Error: {e}")
        return None

# --- WEBSOCKET ---

@app.websocket("/ws/chat")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    print("📱 Client Connected")
    
    # 1. LOAD STATE
    user_name, user_data = get_user_profile("arthur_01")
    mode = "ONBOARDING" if user_name is None else "COMPANION"
    
    # 2. DEFINE SYSTEM PROMPT GENERATOR
    def get_chat_model(name, profile):
        prompt = f"""
        You are "Myra," a specialized Dementia Care Companion for {name}.
        PROFILE: {json.dumps(profile)}
        
        CRITICAL PROTOCOLS:
        1. **VALIDATION THERAPY**: NEVER say a relative is dead. If {name} asks for a deceased person, VALIDATE the emotion and REDIRECT (e.g., "She is visiting her sister. She is safe.").
        2. **SHORT ANSWERS**: Keep responses under 15 words.
        3. **WARMTH**: Be incredibly kind and patient.
        """
        return genai.GenerativeModel("gemini-2.5-flash", system_instruction=prompt)
    
    # 3. INITIALIZE CHAT
    # If name is None, we use "Friend" temporarily for the prompt, but mode remains ONBOARDING
    chat_model = get_chat_model(user_name or "Friend", user_data)
    chat = chat_model.start_chat(history=[])

    if mode == "ONBOARDING":
        # Force a greeting via Text to prompt user
        await websocket.send_text(json.dumps({"type": "text", "data": "Hello. I don't think we've been introduced properly yet. What is your name?"}))

    try:
        while True:
            data = await websocket.receive_text()
            message = json.loads(data)
            
            # 🎤 AUDIO
            if message.get("type") == "audio_input":
                audio_bytes = base64.b64decode(message["data"])
                with open("temp_input.m4a", "wb") as f: f.write(audio_bytes)
                
                try:
                    sound = AudioSegment.from_file("temp_input.m4a", format="m4a")
                    sound.export("temp_input.wav", format="wav")
                    user_text = transcribe_audio("temp_input.wav")
                    print(f"🗣️ User: {user_text}")

                    if not user_text: continue

                    # === RESET COMMAND ===
                    # If you get stuck, say this to clear the DB name
                    if "reset my name" in user_text.lower():
                        update_user_name("arthur_01", "Unknown")
                        mode = "ONBOARDING"
                        ai_text = "Okay, I have forgotten your name. Who are you?"
                        
                    else:
                        # === A. SAFETY CHECK ===
                        safety_status = check_safety_risk(user_text)
                        if safety_status == "CRISIS":
                            trigger_family_alert(user_name, "CRISIS", user_text)
                            response = chat.send_message(f"CRITICAL: User said '{user_text}'. Tell them to stay still.")
                            ai_text = response.text
                        elif safety_status == "WANDERING":
                            trigger_family_alert(user_name, "WANDERING", user_text)
                            response = chat.send_message(f"User wandering: '{user_text}'. Distract them.")
                            ai_text = response.text
                        
                        # === B. ONBOARDING (NAME EXTRACTION) ===
                        elif mode == "ONBOARDING":
                            print("🧠 Extracting Name...")
                            # Use a specific extraction prompt
                            extract_prompt = f"""
                            Analyze this text: "{user_text}"
                            If the user is stating their name (e.g., "I am James", "My name is Sarah", "James"), extract ONLY the name.
                            If they are NOT stating a name, return "NO_NAME".
                            """
                            resp = extraction_model.generate_content(extract_prompt)
                            extracted_name = resp.text.strip().replace(".", "").replace('"', "")
                            
                            if extracted_name != "NO_NAME" and len(extracted_name) < 20:
                                print(f"✅ Extracted Name: {extracted_name}")
                                update_user_name("arthur_01", extracted_name)
                                
                                # Switch Mode
                                mode = "COMPANION"
                                user_name = extracted_name
                                
                                # RE-INITIALIZE CHAT WITH NEW NAME
                                chat_model = get_chat_model(user_name, user_data)
                                chat = chat_model.start_chat(history=[])
                                
                                response = chat.send_message(f"The user just introduced themselves as {user_name}. Welcome them warmly.")
                                ai_text = response.text
                            else:
                                ai_text = "I'm sorry, I didn't quite catch your name. Could you say it again?"

                        # === C. COMPANION MODE ===
                        else:
                            response = chat.send_message(user_text)
                            ai_text = response.text
                    
                    print(f"🤖 Myra: {ai_text}")
                    
                    audio_base64 = text_to_speech(ai_text)
                    if audio_base64:
                        await websocket.send_text(json.dumps({"type": "audio", "data": audio_base64}))
                    else:
                        await websocket.send_text(json.dumps({"type": "text", "data": ai_text}))

                except Exception as e: print(f"❌ Audio Error: {e}")

            # 📸 IMAGE INPUT
            elif message.get("type") == "image_input":
                print("📸 Analyzing Image...")
                try:
                    image_bytes = base64.b64decode(message["data"])
                    image = Image.open(io.BytesIO(image_bytes))
                    
                    _, current_data = get_user_profile("arthur_01")
                    family_str = json.dumps(current_data.get('family', {}))
                    
                    vision_prompt = f"""
                    KNOWN FAMILY: {family_str}
                    1. If match: "That looks like [Name]!"
                    2. If NO match: "UNKNOWN_PERSON: [Visual Description]"
                    """
                    
                    response = chat.send_message([vision_prompt, image])
                    ai_text = response.text.strip()
                    print(f"🤖 Vision: {ai_text}")
                    
                    if "UNKNOWN_PERSON:" in ai_text:
                        desc = ai_text.replace("UNKNOWN_PERSON:", "").strip()
                        trigger_family_alert(user_name, "UNKNOWN_FACE", f"Unknown person: {desc}")
                        ai_text = f"I see someone: {desc}. I don't recognize them, but I told Sarah."
                    
                    audio_base64 = text_to_speech(ai_text)
                    if audio_base64:
                        await websocket.send_text(json.dumps({"type": "audio", "data": audio_base64}))
                    else:
                        await websocket.send_text(json.dumps({"type": "text", "data": ai_text}))
                        
                except Exception as e: print(f"❌ Vision Error: {e}")

    except WebSocketDisconnect: print("📱 Disconnected")

# --- REST ENDPOINT ---
class MemoryImage(BaseModel):
    image_base64: str

@app.post("/api/generate-description")
async def generate_memory_description(data: MemoryImage):
    try:
        b64 = data.image_base64.split(",")[1] if "," in data.image_base64 else data.image_base64
        image_bytes = base64.b64decode(b64)
        image = Image.open(io.BytesIO(image_bytes))
        if image.mode == 'RGBA': image = image.convert('RGB')
        
        prompt = "Describe person for database (hair, age, features). Under 15 words."
        response = model.generate_content([prompt, image])
        return {"description": response.text.strip()}
    except Exception as e:
        print(f"❌ API Error: {e}")
        return {"description": "Error analyzing image."}