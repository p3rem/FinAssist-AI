
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Dict, Optional, Any
from datetime import datetime
import uuid
import re
import sqlite3
import json
import requests
import os
from dotenv import load_dotenv
load_dotenv()
from backend.gemini_vision import extract_data_with_gemini

app = FastAPI()

# 1. CORS Setup
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 2. Database Setup
# 2. Database Setup
# We store it in the user's home dir to avoid triggering "Live Server" reloads when the file changes.
DB_FILE = os.path.expanduser("~/.finassist.db")

def init_db():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    # Sessions table: stores state and temporary data
    c.execute('''CREATE TABLE IF NOT EXISTS sessions
                 (session_id TEXT PRIMARY KEY, state TEXT, data TEXT, updated_at TIMESTAMP)''')
    # Applications table: stores final application data
    c.execute('''CREATE TABLE IF NOT EXISTS applications
                 (app_id TEXT PRIMARY KEY, created_at TIMESTAMP, json_content TEXT)''')
    # Users table: stores admin credentials
    c.execute('''CREATE TABLE IF NOT EXISTS users
                 (username TEXT PRIMARY KEY, password_hash TEXT, token TEXT)''')
    # Chat Messages table: stores real-time conversation history
    c.execute('''CREATE TABLE IF NOT EXISTS chat_messages
                 (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, sender TEXT, message TEXT, timestamp TIMESTAMP)''')
    
    # Default Admin (admin/admin123) - SHA256 hash
    # echo -n "admin123" | shasum -a 256 -> 240be518fabd2724ddb6f04eeb1da5967448d7e831c08c8fa822809f74c720a9
    c.execute("SELECT * FROM users WHERE username='admin'")
    if not c.fetchone():
        c.execute("INSERT INTO users (username, password_hash) VALUES (?, ?)", 
                  ('admin', '240be518fabd2724ddb6f04eeb1da5967448d7e831c08c8fa822809f74c720a9'))
        
    c.execute('''CREATE TABLE IF NOT EXISTS settings
                 (key TEXT PRIMARY KEY, value TEXT)''')
    # Default Settings
    c.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('interest_rate', '10.5')")
    c.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('max_loan_cap', '5000000')")
    c.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('auto_approval_score', '750')")
        
    conn.commit()
    conn.close()

# Initialize DB on import (or startup)
init_db()

def get_db_connection():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn

# 3. Models
class ChatRequest(BaseModel):
    sessionId: str
    userMessage: str

class ChatResponse(BaseModel):
    replyText: str
    state: str
    application: Optional[Dict[str, Any]] = None

# 4. LLM Service
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini").lower()

class LLMService:
    @staticmethod
    def get_reply(user_msg: str, state: str, data: Dict[str, Any]) -> tuple[str, Dict[str, Any]]:
        # Context building
        context_str = f"Current State: {state}. Data Collected So Far: {json.dumps(data)}."
        
        system_prompt = f"""
        You are FinAssist, a specialized AI Financial Advisor.
        
        {context_str}
        
        Current Loan Application Status:
        - collect_name: Needs Name.
        - collect_basic: Needs Amount & Income.
        - kyc: Needs PAN & DOB.
        
        Instructions:
        1. **Strict Financial Domain**: You MUST only answer questions related to Finance, Banking, Loans, Taxes, and Investments.
        2. **Refuse Off-Topic**: If asked about general knowledge (e.g. "Capital of Pakistan", "Who is PM", "Weather"), politely refuse: "I can only assist with financial matters."
        3. **Loan Intent**: If the user wants a loan, guide them (Name -> Amount -> KYC).
        4. **Data Extraction**: Extract Name, Income, or PAN if provided.
        5. **Persona**: Professional, concise, and helpful.
        
        Output strictly valid JSON:
        {{
            "extracted_data": {{ "key": "value" }}, // Only new fields
            "reply": "Your response string"
        }}
        """

        # 1. Groq (Primary - Fast & Free/Cheap)
        if GROQ_API_KEY:
            try:
                url = "https://api.groq.com/openai/v1/chat/completions"
                payload = {
                    "model": "llama-3.1-8b-instant", 
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_msg}
                    ],
                    "temperature": 0.1
                }
                headers = {
                    "Authorization": f"Bearer {GROQ_API_KEY}",
                    "Content-Type": "application/json"
                }
                response = requests.post(url, json=payload, headers=headers, timeout=10)
                if response.status_code == 200:
                    content = response.json()['choices'][0]['message']['content']
                    try:
                        # Robust JSON Extraction using Regex
                        # Finds the first '{' and the last '}'
                        match = re.search(r'(\{.*\})', content, re.DOTALL)
                        if match:
                            json_str = match.group(1)
                            res_json = json.loads(json_str)
                            return res_json.get('reply', ''), res_json.get('extracted_data', {})
                        else:
                            # If no JSON found, assume it's just a text reply (fallback)
                            return content, {}
                    except:
                        print(f"Groq returned invalid JSON: {content}")
                        return content, {} # Return raw text as reply if JSON fails
                print(f"Groq Chat Error: {response.text}") # Fallback to Gemini if Groq fails
            except Exception as e:
                print(f"Groq Chat Exception: {e}")

        # 2. Gemini (Fallback)
        if GEMINI_API_KEY:
             # ... (Keep existing Gemini logic but adapted for text-only fallback or update similarly)
             # For now, let's just return simple text if Groq fails to preserve complexity
             return "I'm having trouble connecting. Please try again.", {}

        return "I need a valid API Key (Groq preferred) to answer.", {}

# 5. Helper Logic (Parsing & Underwriting)
# ... (Keep specific parsers if needed, but LLM is better now)

def parse_amount(text: str) -> Optional[int]:
    # Normalize text
    clean = text.lower().replace(',', '')
    
    # Check for 'lakh', 'lac', 'lacs'
    if 'lakh' in clean or 'lac' in clean:
        match = re.search(r'(\d+\.?\d*)\s*(?:lakh|lac)', clean)
        if match:
            return int(float(match.group(1)) * 100000)
            
    # Check for 'k' (thousands) - ensure it's not part of a word like 'bank' if possible, 
    # but for now '50k' is common. We look for digits followed immediately by k
    match_k = re.search(r'(\d+\.?\d*)k', clean)
    if match_k:
        return int(float(match_k.group(1)) * 1000)

    # Check for 'cr' or 'crore'
    if 'cr' in clean or 'crore' in clean:
        match = re.search(r'(\d+\.?\d*)\s*(?:cr|crore)', clean)
        if match:
            return int(float(match.group(1)) * 10000000)
        
    # Fallback: Find the largest number in the string
    # We look for numbers that are likely amounts (e.g. > 1000)
    matches = re.findall(r'(\d+)', clean)
    if matches:
        # Filter for reasonable amounts (e.g. > 1000) or just take the longest/largest
        # "Personal loan 50000" -> ['50000']
        # "I need 5 lakhs" -> ['5'] (handled above)
        # "Loan 20000 for 2 years" -> ['20000', '2']
        
        # Get all integers
        ints = [int(m) for m in matches]
        # Return the largest one, assuming it's the amount
        return max(ints)
        
    return None

def parse_income(text: str) -> Optional[int]:
    return parse_amount(text) # Re-use smart parsing

def parse_score(text: str) -> Optional[int]:
    match = re.search(r'(\d{3})', text)
    return int(match.group(1)) if match else None

def parse_pan(text: str) -> Optional[str]:
    # Voice input normalization
    clean = text.lower()
    clean = clean.replace('capital', '') # Remove "capital" spoken instruction
    clean = clean.replace(' ', '')       # Remove spaces (e.g. "A B C D")
    clean = clean.replace('-', '')       # Remove dashes
    
    match = re.search(r'[a-z]{5}[0-9]{4}[a-z]', clean)
    return match.group(0).upper() if match else None

def parse_dob(text: str) -> Optional[str]:
    # Voice input normalization
    clean = text.lower()
    clean = clean.replace('dash', '-').replace('slash', '-').replace('hyphen', '-')
    clean = clean.replace(' ', '-') # Replace spaces with dashes (e.g. "30 03 2004" -> "30-03-2004")
    
    # 1. Standard DD-MM-YYYY or DD/MM/YYYY
    match = re.search(r'(\d{2})[-/](\d{2})[-/](\d{4})', clean)
    if match:
        return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"
        
    # 2. Concatenated DDMMYYYY (e.g. "30032004")
    match_concat = re.search(r'(\d{2})(\d{2})(\d{4})', clean.replace('-', ''))
    if match_concat:
        return f"{match_concat.group(1)}-{match_concat.group(2)}-{match_concat.group(3)}"

    return None

def get_city(text: str) -> Optional[str]:
    cities = ['mumbai', 'delhi', 'bangalore', 'chennai', 'kolkata', 'pune', 'hyderabad', 'noida', 'gurgaon']
    for c in cities:
        if c in text.lower():
            return c.capitalize()
    return None

def get_conversational_reply(msg: str, state: str) -> Optional[str]:
    msg = msg.lower()
    greetings = ['hi', 'hello', 'hey', 'start', 'restart']
    if any(x in msg for x in greetings):
        if state == "collect_basic":
            return "Hello! 👋 I'm FinAssist. I can help you get a loan instantly. To start, how much money do you need?"
        else:
            return "Hello again! We are in the middle of your application. Please provide the requested detail so I can help you."
            
    if 'help' in msg or 'support' in msg:
        return "I am an automated assistant. \n1. Enter Loan Amount\n2. Enter Income\n3. Enter Credit Score\n4. KYC Details\nIf you are stuck, you can type 'restart' to begin again."
        
    if 'thank' in msg:
        return "You're welcome! Let me know if you need anything else."
        
    if 'bye' in msg:
        return "Goodbye! Have a great day."
        
    return None

def run_underwriting(data: Dict[str, Any]) -> Dict[str, Any]:
    income = data.get('income', 0)
    amount = data.get('amount', 0)
    score = data.get('score', 700)
    
    max_eligible = income * 20
    
    decision = "pending"
    reason = "Application under review by loan officer."
    
    advisory_plan = ""
    
    if score < 650:
        decision = "rejected"
        reason = f"Credit score {score} is below 650."
        advisory_plan = (
            "📉 **Path to Approval (6-Month Plan):**\n"
            "1. **Pay Credit Card Bills:** Reduce your credit utilization to below 30%.\n"
            "2. **No New Loans:** Do not apply for any new loans for 3 months.\n"
            "3. **Check Report:** Download your credit report and dispute any errors.\n"
            "👉 *Projected Score in 6 months: 720+*"
        )
    elif amount > 2 * max_eligible:
        decision = "rejected"
        reason = f"Loan amount ₹{amount} exceeds 2x eligibility (Max: ₹{max_eligible})."
        advisory_plan = (
            "📉 **Path to Approval:**\n"
            "1. **Reduce Amount:** Try applying for a lower amount (e.g., ₹{max_eligible}).\n"
            "2. **Add Co-Applicant:** Adding a family member with income can boost eligibility.\n"
            "3. **Longer Tenure:** Opt for a longer tenure to reduce EMI burden."
        )
    elif amount > max_eligible:
        decision = "conditional"
        reason = f"Loan amount ₹{amount} is high relative to income. Additional docs required."
    
    return {
        "decision": decision,
        "reason": reason,
        "advisory_plan": advisory_plan,
        "maxEligible": max_eligible,
        "sanctionedAmount": amount if decision != "rejected" else 0,
        "roi": 10.99,
        "tenure": 36,
        "limit": max_eligible
    }

# 6. Endpoints
@app.post("/api/chat", response_model=ChatResponse)
def chat_endpoint(req: ChatRequest):
    sid = req.sessionId.strip()
    msg = req.userMessage.strip()
    
    conn = get_db_connection()
    c = conn.cursor()
    
    # Save User Message
    c.execute("INSERT INTO chat_messages (session_id, sender, message, timestamp) VALUES (?, ?, ?, ?)",
              (sid, "user", msg, datetime.now()))
    conn.commit()
    
    # DEBUG LOGS
    print(f"DEBUG: Chat Request - SID: {sid}, Msg: {msg}")
    
    # 5.1 Load Session
    c.execute("SELECT * FROM sessions WHERE session_id = ?", (sid,))
    row = c.fetchone()
    
    if row:
        print(f"DEBUG: Found Session. State: {row['state']}, Data: {row['data']}")
        session = { "state": row['state'], "data": json.loads(row['data']) }
    else:
        print("DEBUG: New Session Created")
        # Start with collecting name
        session = { "state": "collect_name", "data": {} }
    
    # Handle Global Commands
    reset_keywords = ['restart', 'new app', 'start over', 'personal loan', 'home loan', 'business loan', 'check eligibility', 'hi', 'hello', 'hey']
    if any(k in msg.lower() for k in reset_keywords):
        print("DEBUG: Global Reset Triggered")
        session = { "state": "collect_name", "data": {} }
        
    state = session["state"]
    data = session["data"]

    # Global Guard: Force Name Collection if missing (unless already collecting it)
    if 'name' not in data and state != "collect_name":
        print("DEBUG: Global Guard Triggered! Resetting to collect_name because 'name' missing.")
        session['state'] = "collect_name"
        state = "collect_name"
    
    reply = ""
    app_obj = None
    
    # 5.2 State Machine
    # 5.2 State Machine (Agentic)
    # Refactored to let LLM handle dialogue and extraction
    
    # 5.2 State Machine
    
    # 1. Global Conversational Handlers (Hi, Help, Thanks)
    conv_reply = get_conversational_reply(msg, state)
    if conv_reply:
         reply = conv_reply
    else: 
        # 2. Sequential Logic
        if state == "collect_name":
            # Assume any non-command input is the name
            # Simple validation: Name should be at least 3 chars
            if len(msg) < 3:
                reply = "Please enter your full name (minimum 3 characters)."
            else:
                session['data']['name'] = msg
                session['state'] = "collect_basic"
                reply = f"Nice to meet you, {msg}! To check your loan eligibility, I need a few details.\n\nFirst, how much **Loan Amount** are you looking for?"

        elif state == "collect_basic":
            # Check what we are missing
            if 'amount' not in data:
                amt = parse_amount(msg)
                if amt:
                    session['data']['amount'] = amt
                    reply = "Got it. And what is your monthly **Income**?"
                else:
                    reply = "I didn't catch the amount. Please enter a valid number (e.g., 5 Lakhs, 50000)."
            
            elif 'income' not in data:
                inc = parse_income(msg)
                if inc:
                    session['data']['income'] = inc
                    reply = "Thanks. Lastly, what is your current **Credit Score**? (approx is fine)"
                else:
                    reply = "Please enter your monthly income in digits (e.g., 50000)."
            
            elif 'score' not in data:
                scr = parse_score(msg)
                if scr:
                    session['data']['score'] = scr
                    session['state'] = "kyc"
                    reply = "Great! We have your basic details.\n\nNow, please **Upload your PAN Card** (or type your PAN number) to proceed with KYC."
                else:
                     reply = "Please enter a valid 3-digit credit score (e.g., 750)."
        
        elif state == "kyc":
             # Try to parse PAN/DOB if the user typed them instead of uploading
             extracted_pan = parse_pan(msg)
             if extracted_pan:
                 session['data']['pan'] = extracted_pan
                 reply = f"Thank you. I've noted your PAN: {extracted_pan}.\n\nPlease **Upload your PAN Card** image for verification or enter your Date of Birth (DD-MM-YYYY)."
             
             extracted_dob = parse_dob(msg)
             if extracted_dob:
                 session['data']['dob'] = extracted_dob
                 
             if 'pan' in session['data'] and 'dob' in session['data']:
                 # Check/Ask for City
                 if 'city' not in session['data']:
                     city = get_city(msg)
                     if city:
                         session['data']['city'] = city
                         session['state'] = "underwriting"
                         reply = "Thanks! Details verified. analyzing your eligibility now..."
                         # Trigger Underwriting immediately or let next loop handle it
                     else:
                          reply = "One last thing: Which **City** do you live in?"
                 else:
                     session['state'] = "underwriting"

        elif state == "underwriting":
            # Underwriting Logic
            result = run_underwriting(data)
            
            # Create Application Record
            app_id = str(uuid.uuid4())[:8]
            final_app = {
                "app_id": app_id, 
                "customer": data, 
                "decision": result['decision'],
                "details": result,
                "status": "submitted",
                "created_at": datetime.now().isoformat()
            }
            
            c.execute("INSERT INTO applications (app_id, created_at, json_content) VALUES (?, ?, ?)",
                      (app_id, datetime.now(), json.dumps(final_app)))
            
            # Clear Session
            session['state'] = "collect_name" 
            session['data'] = {}
            
            if result['decision'] == 'rejected':
                 reply = f"❌ **Application Status: Not Approved**\n\nReason: {result['reason']}\n\n{result.get('advisory_plan','')}"
            else:
                 reply = f"🎉 **Congratulations! You are Eligible.**\n\n**Approved Amount:** ₹{result['sanctionedAmount']}\n**ROI:** {result['roi']}%\n\nYour application (ID: {app_id}) has been submitted to our officers for final sanction."

        else:
            reply = "I'm not sure how to help with that. Type 'restart' to begin a new application."

    # Save Session State
    c.execute("INSERT OR REPLACE INTO sessions (session_id, state, data, updated_at) VALUES (?, ?, ?, ?)",
              (sid, session['state'], json.dumps(session['data']), datetime.now()))
    conn.commit()

    # Save Assistant Reply
    c.execute("INSERT INTO chat_messages (session_id, sender, message, timestamp) VALUES (?, ?, ?, ?)",
                (sid, "assistant", reply, datetime.now()))
    conn.commit()
    conn.close()
    
    return ChatResponse(replyText=reply, state=session['state'], application=None)


import hashlib

class LoginRequest(BaseModel):
    username: str
    password: str

@app.post("/api/login")
def login(req: LoginRequest):
    # Hash password
    hashed = hashlib.sha256(req.password.encode()).hexdigest()
    
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE username=? AND password_hash=?", (req.username, hashed))
    user = c.fetchone()
    
    if not user:
        conn.close()
        raise HTTPException(status_code=401, detail="Invalid credentials")
    
    # Generate Token
    token = str(uuid.uuid4())
    c.execute("UPDATE users SET token=? WHERE username=?", (token, req.username))
    conn.commit()
    conn.close()
    
    return {"token": token, "username": req.username}

from fastapi import UploadFile, File, Form

@app.post("/api/upload")
async def upload_document(
    file: UploadFile = File(...),
    sessionId: str = Form(...)
):
    try:
        print(f"DEBUG: Receiving upload. Filename: {file.filename}, Content-Type: {file.content_type}")
    
        # Simulate OCR Delay
        extracted_pan = None
        extracted_name = "Valued Customer"
        extracted_dob = None
        extracted_data = None
        last_error = "Unknown Error"
        
        # Check file type
        content_type = file.content_type
        filename = file.filename.lower()
        file_bytes = await file.read()
        
        # 2. Call Gemini Vision
        print(f"DEBUG: Sending {filename} to Gemini Vision...")
        try:
            # import asyncio
            # extracted_data = await asyncio.to_thread(extract_data_with_gemini, file_bytes, content_type)
            extracted_data = extract_data_with_gemini(file_bytes, content_type)
            extracted_pan = extracted_data.get("pan")
            extracted_dob = extracted_data.get("dob")
            extracted_name = extracted_data.get("name")
            
            if not extracted_name:
                extracted_name = "Valued Customer"
                
            last_error = f"Extraction successful. Res: {extracted_data}"
                
        except Exception as e:
            print(f"Gemini Extraction Error: {e}")
            last_error = str(e) 
            # ...



        # 3. Validation - If no PAN found, return error
        # 3. Validation - If no PAN found, return error
        if not extracted_pan:
            return {
                "message": "Extraction failed",
                "reply": f"❌ **Extraction Failed**\n\nError: {last_error}\n\nI could not find a valid PAN number.\nRaw: {extracted_data if 'extracted_data' in locals() else 'None'}"
            }
        
        reply_suffix = ""
        
        conn = get_db_connection()
        c = conn.cursor()
        
        # Update Session
        c.execute("SELECT * FROM sessions WHERE session_id = ?", (sessionId,))
        row = c.fetchone()
        
        session = {'data': {}, 'state': 'unknown'}
        
        if row:
            session = { "state": row['state'], "data": json.loads(row['data']) }
            
            # Auto-fill data from "OCR"
            session['data']['pan'] = extracted_pan
            session['data']['dob'] = extracted_dob
            # If we are in KYC state, move forward
            if session['state'] == 'kyc':
                 if 'city' not in session['data']:
                     pass 
                 else:
                     session['state'] = 'underwriting'
                     
            # Save back
            c.execute("UPDATE sessions SET data = ?, updated_at = ? WHERE session_id = ?", 
                      (json.dumps(session['data']), datetime.now(), sessionId))
        else:
            # New Session: Create it
            session = { "state": "collect_basic", "data": { 
                "pan": extracted_pan,
                "dob": extracted_dob 
            }}
            c.execute("INSERT INTO sessions (session_id, state, data, updated_at) VALUES (?, ?, ?, ?)",
                      (sessionId, session['state'], json.dumps(session['data']), datetime.now()))
            
        conn.commit()
        
        conn.commit()
        conn.close()

        # Determine next step prompt
        next_step_prompt = "Is this correct?"
        
        if extracted_pan and extracted_dob:
            # Check what's missing based on state
            if session['state'] == 'collect_basic':
                 if 'amount' not in session['data']:
                     next_step_prompt = "Details verified. ✅\n\n**Next Step:** Please enter the Loan Amount you need."
                 elif 'income' not in session['data']:
                     next_step_prompt = "Details verified. ✅\n\n**Next Step:** What is your monthly income?"
                 elif 'score' not in session['data']:
                     next_step_prompt = "Details verified. ✅\n\n**Next Step:** What is your Credit Score?"
                 else:
                     next_step_prompt = "Details verified. ✅\n\n**Next Step:** Which city do you currently live in?"
            
            elif session['state'] == 'kyc':
                if 'city' not in session['data']:
                    next_step_prompt = "Details verified. ✅\n\n**Next Step:** Which city do you currently live in?"
                else:
                    next_step_prompt = "Details verified. Checking eligibility..."
                    
            elif session['state'] == 'underwriting':
                next_step_prompt = "Details verified. Analyzing your eligibility now..."

        return {
            "message": "Document processed successfully",
            "extracted": {
                "pan": extracted_pan,
                "name": extracted_name,
                "dob": extracted_dob
            },
            "reply": f"✅ **Document Uploaded!**\n\nI've extracted the following details from your {file.filename}:\n- **PAN:** {extracted_pan}\n- **Name:** {extracted_name}\n- **DOB:** {extracted_dob}\n\n{next_step_prompt}"
        }

    except Exception as server_err:
        print(f"CRITICAL ERROR: {server_err}")
        with open("backend/server_error.log", "w") as f:
            f.write(f"Error: {server_err}\n")
            traceback.print_exc(file=f)
        traceback.print_exc()
        return {
            "message": "Server Error",
            "reply": f"❌ **Internal Server Error**\n\nAn error occurred while processing: {str(server_err)}"
        }

from fastapi import Header

@app.get("/api/applications")
def get_all_applications(authorization: Optional[str] = Header(None)):
    # Verify Token
    if not authorization or not authorization.startswith("Bearer "):
         raise HTTPException(status_code=401, detail="Missing or invalid token")
    
    token = authorization.split(" ")[1]
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE token=?", (token,))
    if not c.fetchone():
        conn.close()
        raise HTTPException(status_code=401, detail="Unauthorized")

    c.execute("SELECT json_content FROM applications ORDER BY created_at DESC")
    rows = c.fetchall()
    conn.close()
    
    return [json.loads(r['json_content']) for r in rows]

@app.post("/api/applications/{app_id}/approve")
def approve_application(app_id: str, authorization: Optional[str] = Header(None)):
    # Verify Token
    if not authorization or not authorization.startswith("Bearer "):
         raise HTTPException(status_code=401, detail="Missing or invalid token")
    
    token = authorization.split(" ")[1]
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE token=?", (token,))
    if not c.fetchone():
        conn.close()
        raise HTTPException(status_code=401, detail="Unauthorized")

    # Update Logic
    c.execute("SELECT json_content FROM applications WHERE app_id=?", (app_id,))
    row = c.fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Application not found")
        
    app_data = json.loads(row['json_content'])
    app_data['decision'] = 'approved'
    app_data['status'] = 'approved'
    app_data['sanctionedAmount'] = app_data.get('amount') # Ensure sanctioned amount is set
    
    c.execute("UPDATE applications SET json_content = ? WHERE app_id = ?", (json.dumps(app_data), app_id))
    conn.commit()
    conn.close()
    
    return {"message": "Approved", "application": app_data}

@app.get("/api/sessions")
def get_all_sessions(authorization: Optional[str] = Header(None)):
    # Verify Token
    if not authorization or not authorization.startswith("Bearer "):
         raise HTTPException(status_code=401, detail="Missing or invalid token")
    
    token = authorization.split(" ")[1]
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE token=?", (token,))
    if not c.fetchone():
        conn.close()
        raise HTTPException(status_code=401, detail="Unauthorized")

    c.execute("SELECT * FROM sessions ORDER BY updated_at DESC")
    rows = c.fetchall()
    conn.close()
    
    sessions = []
    for r in rows:
        data = json.loads(r['data'])
        sessions.append({
            "session_id": r['session_id'],
            "state": r['state'],
            "updated_at": r['updated_at'],
            "customer_name": data.get('name', 'Unknown User'),
            "amount": data.get('amount')
        })
    return sessions

class SettingsUpdate(BaseModel):
    interest_rate: str
    max_loan_cap: str
    auto_approval_score: str
    notifications_email: bool
    notifications_sms: bool

@app.get("/api/settings")
def get_settings():
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT key, value FROM settings")
    rows = c.fetchall()
    conn.close()
    
    settings = {
        "interest_rate": "10.5",
        "max_loan_cap": "5000000",
        "auto_approval_score": "750",
        "notifications_email": "true",
        "notifications_sms": "false"
    }
    
    for r in rows:
        settings[r['key']] = r['value']
        
    return settings

@app.post("/api/settings")
def update_settings(settings: SettingsUpdate):
    conn = get_db_connection()
    c = conn.cursor()
    
    updates = [
        ('interest_rate', settings.interest_rate),
        ('max_loan_cap', settings.max_loan_cap),
        ('auto_approval_score', settings.auto_approval_score),
        ('notifications_email', str(settings.notifications_email).lower()),
        ('notifications_sms', str(settings.notifications_sms).lower())
    ]
    
    c.executemany("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", updates)
    conn.commit()
    conn.close()
    
    return {"message": "Settings updated successfully"}

@app.get("/api/sessions/{session_id}/messages")
def get_session_messages(session_id: str, authorization: Optional[str] = Header(None)):
    # Verify Token
    if not authorization or not authorization.startswith("Bearer "):
         raise HTTPException(status_code=401, detail="Missing or invalid token")
    
    token = authorization.split(" ")[1]
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE token=?", (token,))
    if not c.fetchone():
        conn.close()
        raise HTTPException(status_code=401, detail="Unauthorized")

    c.execute("SELECT * FROM chat_messages WHERE session_id=? ORDER BY id ASC", (session_id,))
    rows = c.fetchall()
    conn.close()
    
    return [{"sender": r['sender'], "message": r['message'], "timestamp": r['timestamp']} for r in rows]

@app.get("/api/applications/latest")
# Public endpoint for the user to see THEIR OWN status (in a real app, this would use session_id, but for prototype we leave it public or secure logic would require session lookup)
# Keeping public for Sanction Page to work without login (User side)
def get_latest_application():
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT json_content FROM applications ORDER BY created_at DESC LIMIT 1")
    row = c.fetchone()
    conn.close()
    
    if not row:
        raise HTTPException(status_code=404, detail="No applications found")
    
    return json.loads(row['json_content'])
