# FinAssist AI - Loan Application System

A collaborative modern HTML/Python project utilizing Tailwind CSS and FastAPI for an AI-powered loan application system.

## 🚀 Features

- **FinAssist AI** - Intelligent chatbot for loan eligibility and application.
- **Admin Dashboard** - Real-time analytics, notifications, and application management.
- **Sanction Letter** - Dynamic PDF generation with real-time interest rates.
- **Backend API** - FastAPI server with SQLite database and Gemini/Groq LLM integration.

## 📋 Prerequisites

- **Node.js** (v12.x or higher)
- **Python** (3.8 or higher)
- **Git**

## 🛠️ Installation & Setup

### 1. Clone the Repository
```bash
git clone https://github.com/Jit017/eytech.git
cd eytech
git checkout prem
```

### 2. Backend Setup (Python)
Open a terminal in the project root:
```bash
# Create virtual environment (optional but recommended)
python -m venv venv
# Windows
.\venv\Scripts\activate
# Mac/Linux
source venv/bin/activate

# Install dependencies
pip install fastapi uvicorn requests python-multipart python-dotenv pydantic

# Run the Backend Server
python -m uvicorn backend.main:app --reload
```
*Port: `http://localhost:8000`*

### 3. Frontend Setup (HTML/JS)
Open a **new** terminal in the project root:
```bash
# Install dependencies
npm install

# Start the Development Server
npm run dev
```
*Port: `http://localhost:3000`*

## 📁 Project Structure

```
eytech/
├── backend/           # Python FastAPI Server
│   ├── main.py        # API Routes & Database Logic
│   └── gemini_vision.py # OCR Logic
├── pages/             # Frontend HTML Pages
│   ├── admin_dashboard.html
│   ├── sanction_letter_loan_status_page.html
│   └── ...
├── js/                # Client-side Logic
├── css/               # Styles (Tailwind)
├── .env               # API Keys (Included for team access)
└── README.md          # This file
```

## 🔑 Configuration
1.  Create a file named `.env` in the root directory.
2.  Add your API keys (Get them from Google AI Studio / Groq Console):
    ```env
    GEMINI_API_KEY=your_api_key_here
    # Optional
    GROQ_API_KEY=your_groq_key_here
    LLM_PROVIDER=gemini
    ```
**Note:** The `.env` file is git-ignored for security. Do not share your keys publically.

## 🎨 Styling
This project uses **Tailwind CSS**. 

## 📱 Features to Test
1.  **Chatbot**: Try applying for a loan via the chat interface.
2.  **Admin Dashboard**: Log in (admin/admin123) and view analytics/applications.
3.  **Real-Time Settings**: Go to Admin Settings, change the Interest Rate, and see it reflect on the Sanction Letter.

## 👥 Contributors

This project is a collaborative effort built for **EY Techathon 3.0**.

Built for EY Techathon 3.0 🚀
