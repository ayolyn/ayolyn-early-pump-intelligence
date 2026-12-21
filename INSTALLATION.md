# INSTALLATION GUIDE

## Prerequisites

- **Python 3.11+** (tested on Python 3.12)
- **Node.js 20+** and **npm** (for the React + TypeScript dashboard)
- **Git**

## 1. Backend Setup (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` with your free Helius API key and (optionally) Telegram Bot Token and Chat ID. See [API_CONFIGURATION.md](./API_CONFIGURATION.md).

## 2. Frontend Setup

```powershell
cd frontend
npm install
cd ..
```

## 3. Verify Installation

Run the automated backend test suite:

```powershell
.\.venv\Scripts\pytest.exe -v
```

Build the frontend to verify TypeScript and Vite bundling:

```powershell
cd frontend
npm run build
```

## 4. Running Locally

In Terminal 1 (Backend API + Live Scanner):
```powershell
.\.venv\Scripts\python.exe -m backend.main
```

In Terminal 2 (React Dashboard):
```powershell
cd frontend
npm run dev
```

Access the dashboard at `http://localhost:5173` and the FastAPI docs at `http://127.0.0.1:8000/docs`.
