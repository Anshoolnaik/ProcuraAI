# ProcuraAI

Multi-tenant, AI-powered procurement and supplier management platform.

> Work in progress: being built in phases. Setup instructions, test logins, architecture and the Decisions section will be completed in the final phase.

## Stack

- **Backend:** Python 3.12, FastAPI, SQLAlchemy, LangGraph
- **Frontend:** Next.js 16, TypeScript, Tailwind CSS
- **Database:** PostgreSQL 16 + pgvector
- **AI:** Google Gemini (free tier), with a deterministic mock provider for tests and keyless demos

## Quick start (dev)

```bash
cp .env.example .env
docker compose up --build
# API: http://localhost:8000/docs   Web: http://localhost:3000
```
