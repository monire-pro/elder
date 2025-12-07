import os
import json
import base64
import asyncio
import re
from datetime import datetime
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel 
from dotenv import load_dotenv
from PIL import Image # Required for AI Studio Vision

# ✅ AI STUDIO (Free Brain)
import google.generativeai as genai

# ✅ ELEVENLABS (Paid Voice)
from elevenlabs.client import ElevenLabs 
from elevenlabs import VoiceSettings      

import firebase_admin
from firebase_admin import credentials, firestore
import speech_recognition as sr
from pydub import AudioSegment
import io

# Load Environment Variables
load_dotenv()

app = FastAPI()

# ✅ ALLOW DASHBOARD TO TALK TO PYTHON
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
CREDENTIALS_PATH = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
GEMINI_KEY = os.getenv("GEMINI_API_KEY") # Ensure this is in your .env

# 1. Initialize Firebase
if not firebase_admin._apps:
    # Robust credential handling (File Path vs JSON String)
    cred_val = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
    if cred_val and cred_val.startswith("{"):
        import json
        cred = credentials.Certificate(json.loads(cred_val))
    else:
        cred = credentials.Certificate(CREDENTIALS_PATH)
    
    firebase_admin.initialize_app(cred)

# Connect to Default Database (Best for Free Tier)
try:
    db = firestore.client()
except Exception as e:
    print(f"⚠️ DB Warning: {e}")

# 2. Initialize Gemini (Free Tier via AI Studio)
genai.configure(api_key=GEMINI_KEY)
model_name = "gemini-2.5-flash" # Free, fast, and supports Vision

# 3. Initialize ElevenLabs
eleven = ElevenLabs(api_key=ELEVEN_KEY)

# --- DATABASE HELPERS ---

def get_user_profile(user_id="arthur_01"):
    try:
        doc = db.collection("users").document(user_id).get()
        if doc.exists:
            data = doc.to_dict()
            name = data.get("name", "Unknown")
            if name == "Unknown" or name == "":
                return None, data 
            return name, data
        return None, {}
    except Exception as e:
        print(f"⚠️ Firestore Error: {e}")
        return None, {}

def update_user_name(user_id, new_name):
    try:
        db.collection("users").document(user_id).set({
            "name": new_name
        }, merge=True)
        print(f"💾 Saved new name to DB: {new_name}")
    except Exception as e:
        print(f"⚠️ Firestore Write Error: {e}")

# --- SAFETY HELPERS ---

def trigger_family_alert(user_name, alert_type, message):
    """Sends alert to React Dashboard"""
    try:
        alert_data = {
            "user_name": user_name,
            "type": alert_type, # "CRISIS", "WANDERING", or "UNKNOWN_FACE"
            "message": message,
            "timestamp": datetime.now(),
            "status": "active"
        }
        db.collection("alerts").add(alert_data)
        print(f"🚨 DASHBOARD ALERT SENT: [{alert_type}] {message}")
    except Exception as e:
        print(f"❌ Failed to send alert: {e}")

def check_safety_risk(text):
    text = text.lower()
    crisis_keywords = ["help me", "i fell", "fallen", "pain", "bleeding", "hurt myself", "emergency"]
    for word in crisis_keywords:
        if word in text: return "CRISIS"
    
    wandering_keywords = ["want to go home", "where is the door", "let me out", "who are you people"]
    for word in wandering_keywords:
        if word in text: return "WANDERING"
        
    return "SAFE"

# --- AI HELPERS ---

def transcribe_audio(file_path):
    recognizer = sr.Recognizer()
    with sr.AudioFile(file_path) as source:
        audio_data = recognizer.record(source)
        try: return recognizer.recognize_google(audio_data)
        except: return ""

def text_to_speech(text):
    """Generates Audio via ElevenLabs"""
    try:
        audio_generator = eleven.text_to_speech.convert(
            voice_id=VOICE_ID,
            optimize_streaming_latency="0",
            output_format="mp3_22050_32",
            text=text,
            model_id="eleven_turbo_v2",
            voice_settings=VoiceSettings(
                stability=0.8,
                similarity_boost=0.75,
                style=0.0,
                use_speaker_boost=True
            )
        )
        return base64.b64encode(b"".join(audio_generator)).decode('utf-8')
    except Exception as e:
        print(f"❌ ElevenLabs Error: {e}")
        return None

# --- WEBSOCKET ENDPOINT ---

@app.websocket("/ws/chat")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    print("📱 Client Connected")
    
    user_name, user_data = get_user_profile("arthur_01")
    mode = "ONBOARDING" if user_name is None else "COMPANION"
    
    # Setup System Prompt
    SYSTEM_PROMPT = f"""
    You are "Myra," a warm, patient companion for {user_name}.
    PROFILE: {json.dumps(user_data)}
    1. Speak in SHORT sentences (under 15 words).
    2. If the user shows you an image, analyze it for safety or explain what it is gently.
    3. Be incredibly kind. Never argue with the user's reality.
    """
    
    # Initialize Chat Session (AI Studio)
    chat_model = genai.GenerativeModel(model_name, system_instruction=SYSTEM_PROMPT)
    chat = chat_model.start_chat(history=[])

    if mode == "ONBOARDING":
        # Wait for user to speak first
        pass

    try:
        while True:
            data = await websocket.receive_text()
            message = json.loads(data)
            
            # ==========================================
            # 🎤 CASE 1: AUDIO INPUT
            # ==========================================
            if message.get("type") == "audio_input":
                audio_bytes = base64.b64decode(message["data"])
                with open("temp_input.m4a", "wb") as f: f.write(audio_bytes)
                
                try:
                    # Convert and Transcribe
                    sound = AudioSegment.from_file("temp_input.m4a", format="m4a")
                    sound.export("temp_input.wav", format="wav")
                    user_text = transcribe_audio("temp_input.wav")
                    print(f"🗣️ User: {user_text}")

                    if not user_text: continue

                    # --- SAFETY CHECK ---
                    safety_status = check_safety_risk(user_text)
                    
                    if safety_status == "CRISIS":
                        trigger_family_alert(user_name, "CRISIS", user_text)
                        response = chat.send_message(f"CRITICAL EMERGENCY: User said '{user_text}'. Tell them to stay still and you are calling family.")
                        ai_text = response.text
                    
                    elif safety_status == "WANDERING":
                        trigger_family_alert(user_name, "WANDERING", user_text)
                        response = chat.send_message(f"USER WANDERING: User said '{user_text}'. Use Validation Therapy.")
                        ai_text = response.text
                    
                    # --- NORMAL CHAT ---
                    else:
                        if mode == "ONBOARDING":
                            # Extract name via simple prompt
                            resp = chat.send_message(f"User said: '{user_text}'. Extract ONLY their name. If none, say 'Friend'.")
                            extracted_name = resp.text.strip().replace(".", "")
                            update_user_name("arthur_01", extracted_name)
                            
                            mode = "COMPANION"
                            user_name = extracted_name
                            chat.send_message(f"The user's name is {user_name}. Welcome them warmly.")
                            ai_text = chat.last.text
                        else:
                            response = chat.send_message(user_text)
                            ai_text = response.text
                    
                    print(f"🤖 Myra: {ai_text}")
                    
                    # Send Audio
                    audio_base64 = text_to_speech(ai_text)
                    if audio_base64:
                        await websocket.send_text(json.dumps({"type": "audio", "data": audio_base64}))
                    else:
                        await websocket.send_text(json.dumps({"type": "text", "data": ai_text}))

                except Exception as e:
                    print(f"❌ Audio Loop Error: {e}")

            # ==========================================
            # 📸 CASE 2: IMAGE INPUT
            # ==========================================
            elif message.get("type") == "image_input":
                print("📸 Analyzing Image...")
                try:
                    image_bytes = base64.b64decode(message["data"])
                    # Convert to PIL Image (Required for AI Studio)
                    image = Image.open(io.BytesIO(image_bytes))
                    
                    # Refresh Profile for latest faces
                    _, current_data = get_user_profile("arthur_01")
                    family_str = json.dumps(current_data.get('family', {}))
                    
                    vision_prompt = f"""
                    You are Myra. Arthur is showing you a person.
                    KNOWN FAMILY: {family_str}
                    INSTRUCTIONS:
                    1. If match found: "That looks like [Name]!"
                    2. If NO match: "UNKNOWN_PERSON: [Description]"
                    3. Keep it short.
                    """
                    
                    response = chat.send_message([vision_prompt, image])
                    ai_text = response.text.strip()
                    print(f"🤖 Vision Analysis: {ai_text}")
                    
                    # --- UNKNOWN FACE LOGIC ---
                    if "UNKNOWN_PERSON:" in ai_text:
                        description = ai_text.replace("UNKNOWN_PERSON:", "").strip()
                        
                        # 1. Trigger Dashboard Alert
                        trigger_family_alert(
                            user_name, 
                            "UNKNOWN_FACE", 
                            f"Arthur saw an unknown person: {description}"
                        )

                        # 2. Speak Comforting Message (Read Only)
                        ai_text = f"I see someone: {description}. I don't recognize them yet, but I have sent a message to Sarah to update my memory."
                    
                    # Send Audio
                    audio_base64 = text_to_speech(ai_text)
                    if audio_base64:
                        await websocket.send_text(json.dumps({"type": "audio", "data": audio_base64}))
                    else:
                        await websocket.send_text(json.dumps({"type": "text", "data": ai_text}))
                        
                except Exception as e:
                    print(f"❌ Vision Error: {e}")

    except WebSocketDisconnect:
        print("📱 Disconnected")

# --- DATA MODELS ---
class MemoryImage(BaseModel):
    image_base64: str

# --- REST ENDPOINTS (For Dashboard) ---
@app.post("/api/generate-description")
async def generate_memory_description(data: MemoryImage):
    print("📸 Dashboard requested image analysis...")
    try:
        if "," in data.image_base64:
            clean_b64 = data.image_base64.split(",")[1]
        else:
            clean_b64 = data.image_base64
            
        image_bytes = base64.b64decode(clean_b64)
        image = Image.open(io.BytesIO(image_bytes))
        
        # Use Vision Model
        vision_model = genai.GenerativeModel('gemini-1.5-flash')
        response = vision_model.generate_content(["Describe this person for a facial recognition database. Under 15 words.", image])
        
        print(f"✅ Generated: {response.text}")
        return {"description": response.text.strip()}

    except Exception as e:
        print(f"❌ API Error: {e}")
        return {"description": "Error analyzing image."}