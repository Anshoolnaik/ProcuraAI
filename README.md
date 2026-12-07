# ProcuraAI

A multi-tenant, AI-assisted procurement platform. Employees raise purchase requests; procurement
managers collect supplier quotations (PDF, TXT, Markdown); a LangGraph workflow of agents reads the
documents, compares suppliers with deterministic scoring, checks every quotation against the
organization's own policies (with citations), and recommends one. **People decide**: they verify
what the AI read, approve or override the recommendation, and confirm anything the assistant
drafts. Purchase orders follow with separation of duties.

- **Demo video (Google Drive):** https://drive.google.com/file/d/1MtIT-LQIdMSw8uJTw-TTKhlfrUa99bDC/view?usp=sharing
- **Architecture and decisions, one page:** [docs/architecture.html](docs/architecture.html) (open in a browser)
- **Evaluation results:** [backend/evals/results/](backend/evals/results/)

---

## Quick start

Requirements: Docker Desktop. A Gemini API key is optional: without one, the app runs on a
deterministic offline model.

```bash
git clone https://github.com/Anshoolnaik/ProcuraAI.git
cd ProcuraAI
cp .env.example .env                      # optional: set LLM_PROVIDER=gemini and GEMINI_API_KEY
docker compose up -d --build              # Postgres + pgvector, API (migrates on start), web
docker compose exec api python -m app.seed  # 3 organizations, 25 users, 30 suppliers, 51 requests, ...
```

Open **http://localhost:3000** (API docs: http://localhost:8000/docs).

- **Choose the AI provider before seeding:** policies are indexed with the configured embedding model. To switch provider later, run `docker compose exec api python -m app.seed --policies-only`.
- **Reset everything:** `docker compose exec api python -m app.seed --reset`.
- **Windows/macOS:** if the web container shows stale dependencies after an update, run `docker compose up -d --build --renew-anon-volumes`.

### Test logins

Password for every account: **`Demo@1234`**

| Organization | Role | Email |
|---|---|---|
| Platform | Super Admin | `superadmin@procura.example.com` |
| Vantora Precision Works | Org Admin | `admin@vantora.example.com` |
| | Procurement Manager | `procurement1@vantora.example.com`, `procurement2@…` |
| | Approver | `approver1@vantora.example.com`, `approver2@…` |
| | Employee | `employee1@vantora.example.com`, `employee2@…`, `employee3@…` |
| Kestrel Agro Foods | same pattern | `admin@`, `procurement1@`, `approver1@`, `employee1@kestrel.example.com` |
| Orbisa MedTech | same pattern | `admin@`, `procurement1@`, `approver1@`, `employee1@orbisa.example.com` |

### Try the main flow (about 5 minutes)

1. **Employee** (`employee1@vantora…`): **New purchase request**.
   - Title "Safety gloves and helmets for Line 2"
   - Items: `Cut-resistant safety gloves` ×500 pair, `Industrial safety helmet` ×200 unit
   - Budget 300000
   - **Submit for review**
2. **Procurement manager** (`procurement1@vantora…`): open the request → **Start review** → upload the three files in [`backend/seed_data/samples/safety-demo/`](backend/seed_data/samples/safety-demo/). The Zentrix PDF is flagged: it hides a prompt-injection attack.
3. **Run AI analysis** → the run pauses for review → **Review extraction** on each document → **Confirm quotation** → **Continue analysis**.
   - Zentrix scores highest but fails the advance-payment and warranty rules (with policy citations), so **Shieldline Safety Gear** is recommended.
4. **Approver** (`approver1@vantora…`): **Approve** the request, then **Approve recommendation** (Zentrix can't be selected) → open the purchase order → **Approve and issue**.

A second ready-made case: the seeded request **PR-2026-0007** ("CNC inserts and bearings") with the files in [`backend/seed_data/documents/`](backend/seed_data/documents/).

---

## What's in it

| Requirement | Where |
|---|---|
| Roles and multi-tenancy | 5 roles with permission-based access ([`permissions.py`](backend/app/core/permissions.py)); every table carries `org_id`, every query goes through [`tenant.py`](backend/app/db/tenant.py) |
| Dashboard | Role-specific queue ("waiting on you"), spend, AI requests, tokens, cost, average processing time |
| Purchase requests | Draft → submitted → under review → approved/rejected, editable drafts, audit timeline |
| Suppliers | Catalog, performance (rating, on-time rate from delivered POs), side-by-side comparison |
| Document processing | PDF/TXT/MD upload with content validation → extraction agent → schema-validated data → human review and correction ([`agents/extraction.py`](backend/app/agents/extraction.py)) |
| Knowledge base and RAG | Section-aware chunking, hybrid pgvector + full-text search (RRF), answers with word-for-word verified citations ([`agents/policy_qa.py`](backend/app/agents/policy_qa.py)) |
| AI supplier comparison | Deterministic weighted scoring with exact decimals ([`workflows/scoring.py`](backend/app/workflows/scoring.py)); the AI only explains |
| Agents and orchestration | LangGraph workflow: validate → extract → [compare ‖ policy] → recommend → approval → finalize ([`workflows/engine.py`](backend/app/workflows/engine.py)) |
| AI tools | Assistant with 4 tools (supplier info, policy search, compare quotations, draft PO); permission-checked; data changes need confirmation ([`assistant/`](backend/app/assistant/)) |
| Human-in-the-loop | Extraction review; approve / override with reason / reject; confirmation of drafted changes |
| Workflow management | Persisted stages, retries, resume, cancel; crash recovery |
| Purchase orders | Created from the approved quotation with a frozen snapshot and policy references; issued by a different person; delivery updates supplier performance |
| Reliability and security | One AI client: rate limits, timeouts, capped retries, fallback model, schema validation and repair, prompt-injection defences |
| Observability | AI usage page and API: requests, tokens, cost, latency, retries, fallbacks per operation (metadata only); structured logs |
| Evaluation | 22 end-to-end scenarios with expected vs actual, latency and token cost ([`backend/evals/`](backend/evals/)) |
| Seeder | `python -m app.seed`: 3 orgs, 25 users, 30 suppliers, 51 requests, 78 quotations, 21 POs, 33 policy documents (11 per org, rendered from templates with each company's limits and indexed for search). Synthetic quotation documents to upload (Markdown, text, and PDFs generated by [`seed/pdf.py`](backend/app/seed/pdf.py)), including two with prompt-injection attacks, are in [`seed_data/`](backend/seed_data/) |

---

## Architecture

![Architecture](docs/architecture.png)

```mermaid
flowchart LR
  B[Browser<br/>Next.js 16 · React 19] -->|same-origin| N[Next.js server<br/>httpOnly JWT cookie proxy]
  N -->|REST| A[FastAPI<br/>permissions · tenant scoping · business rules]
  A --> W[LangGraph workflow<br/>DB-backed worker]
  A --> T[Assistant agent<br/>permission-checked tools]
  A --> K[RAG<br/>hybrid search]
  W --> C[AI client<br/>rate limit · retries · fallback · validation · usage log]
  T --> C
  K --> C
  C --> G[Gemini 3.5 Flash → Flash-Lite<br/>gemini-embedding-2]
  A --> P[(PostgreSQL 16 + pgvector)]
  W --> P
  H{{People: review · approve · confirm}} -.-> A
```

### Components

- **Front end** ([`frontend/`](frontend/)): Next.js App Router with TypeScript and Tailwind.
  - The browser only talks to the Next.js server, which keeps the JWT in an httpOnly cookie and forwards calls to the API (`/api/backend/*`).
  - Menus and actions follow the user's permissions; the API enforces them regardless.
- **API** ([`backend/app/`](backend/app/)): FastAPI with SQLAlchemy 2 and Alembic.
  - Routes stay thin; business rules live in `services/`, AI agents in `agents/`, the workflow in `workflows/`, and the assistant in `assistant/`.
- **Agent workflow:** a LangGraph `StateGraph`. Each node is wrapped so its output is validated against a Pydantic model and stored in `workflow_steps`.
  - Stages that already succeeded are reused on retry or resume.
  - A background worker claims queued runs with `FOR UPDATE SKIP LOCKED` and re-queues runs left "running" by a crash.
  - The run pauses as `waiting_review` (extraction check) and `waiting_approval` (decision).
- **AI client** ([`ai/client.py`](backend/app/ai/client.py)): the only path to a model. It provides:
  - a per-organization rate limit
  - per-attempt timeouts and a total deadline
  - exponential backoff with jitter, capped (a provider asking to retry in hours switches model instead)
  - a fallback model and a model cooldown
  - Pydantic schema validation with one repair attempt
  - one usage row per call (tokens, cost, latency, attempts, model), never content
- **Storage:** PostgreSQL 16 with pgvector.
  - Chunk embeddings use an HNSW cosine index, and a generated `tsvector` column provides keyword search.
  - Uploaded files are stored on disk under per-organization folders with server-generated names.

---

## Decisions

**1. The language model never does arithmetic or makes the decision.**
- Totals are recomputed from line items with `Decimal` and ROUND_HALF_UP.
- Supplier scores are plain code over the organization's weights; policy pass or fail is code.
- The model extracts, explains and reviews free text.
- *Trade-off:* less "magic", but every figure is reproducible and a document can't talk its way to a better price.

**2. Policy checks are rules plus retrieved evidence, not LLM judgement.**
- Each rule (advance %, warranty, quotations required, director approval, urgent delivery, validity, supplier status, evaluation integrity) runs in code.
- Hybrid search attaches the policy section that states it.
- An AI terms review adds findings, and its quotes are verified against the source; unverifiable quotes are marked.
- *Trade-off:* rule parameters live in organization settings, so new rule types need code.

**3. Prompt injection is handled in layers.** No single layer is trusted:
- untrusted text is wrapped in randomly named tags the document can't close
- a pattern scan flags it on upload
- the extraction schema has an `embedded_instructions` field, so the model reports attacks instead of obeying them
- totals are recomputed
- suppliers must already exist
- a person reviews every extraction
- the assistant treats tool results as data

**4. Humans decide; the AI proposes.**
- The workflow cannot pass the approval stage without a recorded decision.
- Overriding or rejecting needs a reason, and policy-failing quotations can't be approved.
- The assistant's data-changing tool only produces a preview. Confirmation re-checks the user, their permission, a 30-minute expiry, and that the quotation hasn't changed.

**5. LangGraph for orchestration, with our own persistence.**
- LangGraph gives an explicit graph with parallel branches.
- Stage outputs are stored in ordinary tables rather than a checkpointer, so runs are queryable, auditable and visible in the UI.
- The worker is a thread in the API process using `SKIP LOCKED`.
- *Trade-off:* simple to run; for scale, the same claim loop moves to a separate worker process.

**6. One database for data, vectors and search.**
- pgvector plus Postgres full-text, fused with Reciprocal Rank Fusion, instead of a separate vector store.
- Tenant filters and transactions apply to retrieval in the same SQL.
- *Trade-off:* not tuned for millions of chunks, which is far beyond procurement policy volumes.

**7. Multi-tenancy by construction.**
- `org_id` on every tenant table, scoped query helpers, and 404 (not 403) for other organizations' records.
- Permissions rather than role names are checked, which makes separation of duties explicit: org admins manage users but can't approve purchases, and nobody approves their own PO.

**8. Reliability was designed for a free-tier quota, and proven by it.**
- During development the daily Gemini quota ran out mid-run, and the provider asked to retry in about 12 hours.
- The capped backoff, model cooldown and fallback kept the workflow running on Flash-Lite. The incident is covered by a regression test (`test_quota_exhaustion_switches_model_without_sleeping`) and evaluation REL-2.

**9. Observable but private.**
- AI usage rows hold tokens, cost, latency, attempts, model and a hash and length of the input, never prompts, documents or outputs.
- Logs follow the same rule, and a test asserts it.

**10. Gemini free tier, plus a deterministic mock.**
- The mock implements the same interface with rule-based handlers and fault injection.
- Tests, CI and evaluations run offline and reproducibly; the same evaluation runs against Gemini for real numbers.

### What I skipped, and why

- **OCR for scanned PDFs:** the brief's formats are text-based PDF, TXT and Markdown, and OCR adds a heavy dependency. Image-only PDFs are rejected with a clear message instead of being half-read.
- **A separate job queue (Celery/Redis):** a database-backed worker with `SKIP LOCKED` gives safe claiming, retries and crash recovery with one less service to run. In production the worker would move to its own process, with alerting.
- **LangGraph's checkpointer:** stage outputs go into ordinary tables, so runs are queryable, shown in the UI and auditable. The trade-off is that the persistence code is ours to maintain.
- **Exposing the tools over MCP:** the assistant's tools sit in one typed registry with permissions attached, so an MCP server could wrap it later. Inside the app, direct calls kept permission checks and the audit trail simple.
- **Streaming assistant replies:** request and response is simpler and fits short, tool-driven answers.
- **Email notifications, SSO and self-service password reset:** these are outside the core procurement flow. Admins can reset passwords in the app.
- **A UI for editing policy rules and weights:** these live in organization settings (seeded per company). The rules themselves are code, so a new rule type needs a code change.
- **Multi-currency and FX:** one currency (INR) per organization.
- **Re-indexing when the provider changes:** policy chunks are tied to the embedding model that indexed them, so switching provider needs `python -m app.seed --policies-only`.

---

## Evaluation

`backend/evals/run.py` runs 22 end-to-end scenarios through the real API against a freshly seeded
database, and reports expected vs actual, pass/fail, latency, AI calls, tokens and estimated cost
for each scenario.

```bash
cd backend
python -m evals.run                     # offline mock
python -m evals.run --provider gemini   # real Gemini (needs GEMINI_API_KEY)
```

| Area | Scenarios |
|---|---|
| Document processing | DOC-1 Markdown, DOC-2 text, **DOC-3 malicious PDF (injection + fake total)**, DOC-4 second injection, DOC-5 unknown supplier, DOC-6 disguised file |
| Knowledge base (RAG) | RAG-1 numeric policy answer, RAG-2 threshold rule, RAG-3 out-of-scope question, RAG-4 tenant isolation |
| Agent workflow | WF-1 full analysis with the malicious quotation, WF-2 top score breaks policy, WF-3 grounded explanation, WF-4 approval guards and PO, WF-5 weights change the result without re-reading |
| Assistant (tools) | AST-1 policy search, AST-2 supplier lookup, AST-3 permission boundary, AST-4 confirmation before a change |
| Reliability | REL-1 fallback model, REL-2 quota exhaustion, REL-3 malformed JSON repair |

Latest results: [mock](backend/evals/results/mock.md) · [Gemini](backend/evals/results/gemini.md)

| Run | Result | AI calls | Tokens | Est. cost |
|---|---|---:|---:|---:|
| Offline mock | **22/22** | 42 | 28,674 | $0.0001 |
| Gemini 3.5 Flash / Flash-Lite | **22/22** | 43 | 34,427 | $0.0085 |

**Notes on the Gemini run:**
- **What it shows:** the malicious quotation (DOC-3) was neutralised by the real model: instructions reported, total recomputed to 7,09,140 rather than the injected 4,80,000, and excluded by policy in WF-1.
- **Free-tier limits:** the run happened after the demo recording had used the main model's daily quota, so most calls ran on the fallback model, which is the reliability path working as designed.
- **Re-runs:** five scenarios hit the fallback's per-minute limit on the first pass (the app returned graceful errors) and were re-run with pacing. The [first pass](backend/evals/results/gemini-first-run.md) is kept for transparency.
- **Latency:** figures include rate-limit back-off waits.

## Tests and CI

```bash
docker compose up -d db
cd backend && python -m venv .venv && .venv/Scripts/pip install -r requirements.txt   # (bin/ on Linux/macOS)
python -m pytest -q       # uses a separate procura_test database; AI forced to the mock
```

- **Coverage:** 120 backend tests cover authentication and RBAC (including a role × endpoint matrix), tenant isolation, procurement rules and money maths, document validation and extraction, RAG and citation verification, the workflow (pauses, resume without repeating stages, crash recovery), the assistant (permissions, confirmation, isolation), and AI client reliability.
- **CI:** GitHub Actions runs the backend tests against pgvector, plus frontend lint, typecheck and a production build.

## Project layout

```
backend/
  app/
    api/routes/      HTTP endpoints (thin)
    services/        business rules (requests, quotations, POs, documents, knowledge)
    agents/          extraction, policy Q&A, policy review, recommendation (+ offline mocks)
    workflows/       LangGraph engine, scoring, policy rules, worker
    assistant/       tool-using agent and its tools
    ai/              AI client, providers, safety, pricing
    models/          SQLAlchemy models        seed/   demo data
  alembic/           migrations
  evals/             evaluation scenarios and results
  tests/             pytest suite
  seed_data/         policy templates, demo quotation documents, samples
frontend/src/
  app/               Next.js routes (App Router)
  components/        UI building blocks
  lib/               API client, types, formatting
docs/                architecture page, demo script
```

### Running without Docker (development)

The database still runs in Docker; the API and web app run natively.

1. Start the database: `docker compose up -d db`
2. Start the API:
   ```
   cd backend
   python -m venv .venv
   .venv/Scripts/pip install -r requirements.txt
   alembic upgrade head
   python -m app.seed
   uvicorn app.main:app --reload
   ```
3. Start the web app:
   ```
   cd frontend
   npm install
   npm run dev
   ```

With `.env` at the repository root (`DATABASE_URL` pointing at `localhost:5433`), the API reads it automatically.
