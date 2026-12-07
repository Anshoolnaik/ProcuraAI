# ProcuraAI demo video script (about 9–10 minutes)

The brief asks the video to show: **the application, document processing, AI supplier comparison,
agent orchestration, human approval, architecture and technical decisions.** Each part below is
marked with the requirement it covers.

One browser window; sign out and in between roles. Password for every account: `Demo@1234`.

## Before recording

- App running (API + website), http://localhost:3000 open on the login page.
- Second tab open: `file:///D:/ProcuraAI/docs/architecture.html`
- Quotation files ready: `D:\ProcuraAI\backend\seed_data\samples\safety-demo\`
- `.env` closed, notifications off, other apps closed.

---

## Part 1 · The application (≈1 min) · *application*

**Sign in:** `employee1@vantora.example.com`

> "This is ProcuraAI, an AI procurement platform. Procurement is how a company buys things: someone
> raises a request, suppliers send quotations, the company compares them, checks its policies,
> approves, and issues a purchase order. ProcuraAI runs that whole process and uses AI agents for
> the slow parts. It is multi-tenant: three companies with separate data, and five roles, each
> seeing only what it is allowed to."

1. **Purchase requests → New purchase request**:

| Field | Value |
|---|---|
| Title | `Safety gloves and helmets for Line 2` |
| Department | `Production` |
| Priority | High |
| Estimated budget (₹) | `300000` |
| Needed by | 31 Dec 2026 |
| Item 1 | `Cut-resistant safety gloves` · `500` · `pair` · `180` |
| Item 2 | `Industrial safety helmet` · `200` · `unit` · `650` |

2. **Submit for review.**

> "The employee raises the request; once submitted it's locked and enters the approval workflow.
> Every step is recorded in this audit timeline."

**Sign out.**

## Part 2 · Document processing (≈2 min) · *document processing*

**Sign in:** `procurement1@vantora.example.com`

1. **Dashboard** → the new request → **Start review**.
2. **Upload quotation** → the three files from `safety-demo`.

> "Three suppliers sent quotations in three formats: Markdown, plain text and PDF. Each upload is
> checked by its real content, not just its name. Look at Zentrix: the red stamp means its PDF
> contains hidden instructions aimed at the AI. That's a prompt-injection attack, and it's caught
> on upload."

## Part 3 · Agent orchestration (≈1 min) · *agent orchestration*

3. **AI analysis → Run AI analysis.** Point at the stage pipeline as it runs.

> "This starts a LangGraph workflow of agents running in a background worker: an extraction agent
> reads each document, then a comparison agent and a policy agent run in parallel, then a
> recommendation agent. Every stage's output is validated and saved, so if a stage fails or the
> server restarts, it resumes from the last finished stage without repeating work. Here it has
> paused: a person must check what the AI read before anything is compared."

4. Back on the request → **Review extraction** on **Zentrix**.

> "The extraction agent filled a strict schema: supplier, items, prices, terms. The supplier must
> already exist in our records. The model reported the hidden instructions instead of obeying them.
> The document claims a total of ₹1,50,000, but totals are recomputed in code from the line items:
> the real total is ₹2,21,860. And it demands 100% advance payment with only a 6-month warranty."

5. **Confirm quotation.** Do the same for **Shieldline** and **Bharat** (quickly).
6. Request → **AI analysis → Open latest → Continue analysis.**

## Part 4 · AI supplier comparison (≈1.5 min) · *AI supplier comparison*

Scroll through the results.

> "Scores: each supplier is rated on price, delivery, payment terms, availability and track record,
> using this company's own weights. This is deterministic code, not the language model: the same
> inputs always give the same scores. Zentrix actually scores highest: it's cheapest and fastest."

> "Policy checks: Zentrix fails two rules: 100% advance against a 20% maximum, and a 6-month
> warranty against the 12 required. Each check cites the exact section of the company's own policy
> document, found by retrieval. The AI also reviewed each quotation's terms, and its quotes from the
> policy are verified word for word."

> "So the recommendation is Shieldline Safety Gear at ₹2,44,580: the best-scoring supplier that
> follows every rule. The explanation is written by the AI, and the app checks it names the same
> supplier and doesn't invent numbers."

**Sign out.**

## Part 5 · Human approval (≈1.5 min) · *human approval*

**Sign in:** `approver1@vantora.example.com`

1. **Dashboard** → the request → **Approve** (the request itself).
2. **AI analysis → Open latest.**

> "The AI recommends; a person decides. Zentrix isn't even selectable, because it failed policy.
> I could choose a different supplier, but that requires a written reason, and so does rejecting."

3. **Approve recommendation** → wait for **Completed** → open the **purchase order** link.

> "The approval resumes the workflow, and the final stage prepares a purchase order with the
> policy references attached."

4. **Approve and issue** → **Issued**.

> "The order was prepared by the manager's analysis, and a different person issues it, which
> keeps duties separate."

(Optional, 20 s) Sign in as `procurement1@vantora.example.com` → **Assistant** → *"Can we pay a
supplier 100% in advance?"*

> "There's also a tool-using assistant. It only gets the tools this role allows, and anything that
> changes data is a draft until a person confirms it."

## Part 6 · Architecture (≈1.5 min) · *architecture*

Switch to the `architecture.html` tab, top section.

> "The front end is Next.js with TypeScript. The login token lives in an httpOnly cookie, and calls
> go through the Next.js server to a FastAPI backend. Every query is scoped to the user's
> organization, and every action checks a permission."

> "The agent workflow is LangGraph, run by a database-backed worker. The assistant is a separate
> tool-using agent. Knowledge-base search is hybrid: pgvector similarity plus Postgres full-text,
> combined, all inside one PostgreSQL database."

> "Every AI call goes through one client: rate limits per organization, retries, a deadline, schema
> validation, and a fallback model. That runs on Gemini, with an offline mock for tests and CI.
> And people sit at the decision points, shown in amber."

Scroll to **Agent workflow**: point at the two dashed boxes (the human pauses) and the parallel stages.

## Part 7 · Technical decisions (≈1.5 min) · *technical decisions*

Scroll to **Technical decisions**. Pick four or five, one sentence each:

> "First, the AI never does the maths: totals and scores are code, so money is exact and a document
> can't lie its way to a better price."

> "Second, policy pass or fail is code; the AI adds evidence and explanation."

> "Third, prompt-injection defence in depth: untrusted text is fenced, scanned, reported, and
> recomputed, and the attack you saw changed nothing."

> "Fourth, humans decide: two pauses in the workflow, and confirmation for any change the assistant
> drafts."

> "Fifth, reliability: when the free Gemini quota ran out during development, the app switched to
> the fallback model on its own."

Optionally switch back to the app → **AI usage** (sign in as procurement1):

> "Every AI call is logged with tokens, cost, latency and model, but never the content."

## Close (≈15 s)

> "It runs with one `docker compose up`, has over a hundred automated tests, and the README
> documents setup, test logins and these decisions. Thanks for watching."

---

**Timing if you're running long:** skip the optional assistant step and the AI usage page.
**If something goes wrong:** stop, create a fresh request with the same details, and redo from Part 1.
