# Legal Aid AI

Legal Aid AI is an accessible platform that makes the Indian legal system easier to understand. It combines Retrieval-Augmented Generation (RAG) with a large language model to answer legal questions, explain IPC sections in plain language, and host a community Q&A.

> Legal Aid AI gives general legal information, not legal advice. For your own case, consult a lawyer or call the free NALSA legal aid helpline **15100**.

---

## Live Demo

- **Frontend (Vercel):** https://legal-aicom.vercel.app/
- **Backend API (Render):** https://legal-ai-1-q12d.onrender.com
- **Admin panel:** https://legal-ai-1-q12d.onrender.com/admin/

The backend runs on Render's free plan, which sleeps when idle. The first request after a quiet period can take about a minute while it wakes up.

---

## Features

### AI Legal Chatbot
- Multi-turn conversation about Indian law, with memory of the last 10 messages
- Ask about any IPC section ("What does IPC 420 say?") and get a structured, plain-English explanation
- Answers are formatted (lists, bold, tables), with copy, retry and new-chat controls

### Smart Search
- Searches IPC sections, community questions and community answers at once
- Shows a best keyword match plus an AI-written answer grounded in the matching IPC sections

### Learn
- Browse all IPC sections with their offence and punishment

### Community
- Register and log in, ask questions, answer others, like or dislike posts
- Manage (and delete) your own questions and answers

---

## How the AI finds the right law

For every question the backend picks context in this order:

1. **Exact section numbers** in the question ("IPC 460", "section 376A") are looked up directly in `ipc_sections.csv`. This is instant and needs no ML model.
2. **Semantic search** over a FAISS index built with the `all-MiniLM-L6-v2` embedding model.
3. **Keyword search** over the CSV, if the embedding model can't be loaded (for example on a server with little memory).

The selected IPC text is passed to the LLM (Groq, `openai/gpt-oss-120b`), which is instructed to answer only from that context and never invent sections.

---

## Tech Stack

- **Frontend:** React, TypeScript, Vite, Tailwind CSS, react-markdown
- **Backend:** Python 3.10+, Django 5, Django REST Framework, token authentication
- **AI:** LangChain, Groq API, FAISS, sentence-transformers (`all-MiniLM-L6-v2`)
- **Database:** SQLite by default; any database through `DATABASE_URL` (e.g. Postgres)
- **Deployment:** Vercel (frontend), Render (backend)

---

## Project Structure

```text
Legal-Aid-AI/
├── backend/
│   ├── backend/               # Django project: settings.py, urls.py, wsgi.py
│   ├── ipc/                   # Main app: models, views (API), serializers, tests, migrations
│   ├── faiss_ipc_index/       # Pre-built FAISS vector index
│   ├── ipc_sections.csv       # IPC sections dataset
│   ├── rag_service.py         # Retrieval (exact / semantic / keyword) + LLM answers
│   ├── llm_model.py           # Groq LLM configuration
│   ├── db.sqlite3             # SQLite database (IPC sections pre-loaded)
│   ├── requirements.txt       # Backend dependencies
│   ├── .env.example           # Environment variables template
│   └── Dockerfile
├── frontend/
│   ├── src/pages/             # AI Chat, Search, Learn, Community, Login, Register...
│   ├── src/components/        # UI components
│   ├── src/NetworkService.ts  # API client
│   └── package.json
├── docker-compose.yaml
└── requirements.txt           # Points to backend/requirements.txt
```

---

## Running Locally

### Prerequisites
- Python 3.10 or newer
- Node.js 18 or newer
- A free Groq API key from https://console.groq.com (only needed for the AI features)

### 1. Clone
```bash
git clone https://github.com/Happy0936/Legal-Aid-AI.git
cd Legal-Aid-AI
```

### 2. Backend
```bash
cd backend
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env              # then edit .env and add your keys
python manage.py migrate          # also loads the IPC sections into a new database
python manage.py runserver
```
The API runs at http://127.0.0.1:8000. Open http://127.0.0.1:8000/diagnostics/ to check it.

### 3. Frontend
```bash
cd frontend
npm install
echo "VITE_API_BASE_URL=http://127.0.0.1:8000" > .env.local
npm run dev
```
Open http://localhost:5173.

### Or with Docker
```bash
cp backend/.env.example backend/.env   # add your keys
docker compose up --build
```
Frontend: http://localhost:3000 · Backend: http://localhost:8000

### Tests
```bash
cd backend
python manage.py test ipc
```

---

## Environment Variables (backend)

| Variable | Required | Description |
|---|---|---|
| `SECRET_KEY` | Yes in production | Long random string used by Django for signing |
| `GROQ_API_KEY` | For AI features | Groq API key |
| `DEBUG` | No | `True` for local development, `False` (default) in production |
| `ALLOWED_HOSTS` | No | Comma-separated hostnames; Render's own hostname is added automatically |
| `CORS_ALLOWED_ORIGINS` | No | Comma-separated frontend URLs allowed to call the API |
| `DATABASE_URL` | Recommended in production | e.g. a free Postgres database; otherwise SQLite is used |

Frontend: `VITE_API_BASE_URL` is the backend URL.

---

## Deploying

**Backend on Render**
- Root directory: `backend`
- Build command: `pip install -r requirements.txt && python manage.py collectstatic --noinput`
- Start command: `python manage.py migrate --noinput && gunicorn backend.wsgi:application --bind 0.0.0.0:$PORT --timeout 120`
- Environment: `SECRET_KEY`, `GROQ_API_KEY`, and preferably `DATABASE_URL`

Render's free disk is reset on every deploy and restart, so accounts and community posts stored in SQLite are lost. Use a free Postgres database (Render or Neon) through `DATABASE_URL` to keep them.

**Frontend on Vercel**
- Root directory: `frontend`
- Environment: `VITE_API_BASE_URL=https://<your-backend>.onrender.com`

---

## API Overview

| Endpoint | Method | Auth | Purpose |
|---|---|---|---|
| `/ai-chat/` | POST | – | Chat; body `{ "chat_history": [{ "role", "content" }] }` |
| `/diagnostics/` | GET | – | Health check |
| `/ipc/getall` | GET | – | All IPC sections |
| `/ipc/search` | POST | – | Keyword search; body `{ "search": "..." }` |
| `/ipc/semantic-search/` | POST | – | AI search answer; body `{ "query": "..." }` |
| `/ipc/register`, `/ipc/login` | POST | – | Accounts; return a token |
| `/ipc/getQuestions` | POST | – | Paginated community questions |
| `/ipc/question/<id>/` | POST | – | A question with its answers |
| `/ipc/addQuestion`, `/ipc/addAnswer` | POST | Token | Post a question or answer |
| `/ipc/vote/` | POST | Token | Like (1) or dislike (0); voting the same way twice removes the vote |
| `/ipc/getUserQuestions`, `/ipc/getUserAnswers` | POST | Token | Your own posts |
| `/ipc/deleteQuestion`, `/ipc/deleteAnswer` | POST | Token | Delete your own posts |

Send the token as the header `Authorization: Token <token>`.

---

## Contributors

- Happy Kumari ([Happy0936](https://github.com/Happy0936))

**Empowering justice, one query at a time.**
