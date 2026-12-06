# ProcuraAI demo script (8–10 minutes)

What to click, and what to say while you do it. Lines in quotes are suggested narration; say
them in your own words.

## Before you record

1. Reset the demo data (about 2 minutes):
   `docker compose exec api python -m app.seed --reset`
2. Open three browser windows (normal, private, a second browser) and sign in:
   - A: `procurement1@vantora.example.com` (Arjun Rao, Procurement Manager)
   - B: `approver1@vantora.example.com` (Vikram Sethi, Approver)
   - C: `employee1@vantora.example.com` (Employee)
   Password for every account: `Demo@1234`
3. Keep `backend/seed_data/documents/` open in File Explorer.
4. Never show the `.env` file (it contains the API key). Turn off notifications. Browser zoom 110%.

---

## 1. Introduction (30 s)

> "This is ProcuraAI, an AI procurement platform. Procurement is how a company buys things: someone
> asks for something, suppliers send price offers, the company compares them, checks its policies,
> approves, and sends an order. ProcuraAI runs that whole process and uses AI for the slow parts:
> reading quotation documents, comparing suppliers and checking policy. A person always makes the
> final decision."

> "It serves several companies at once, each with its own data, and five roles: employee,
> procurement manager, approver, organization admin and platform super admin."

## 2. A purchase request (1 min), window C, employee

1. **Purchase requests → New purchase request.** Fill in a title, one item and a budget. **Save draft.**
2. **Edit**, change something, **Submit for review.**

> "An employee raises a request. While it's a draft they can edit it; once submitted it's locked
> and goes to the purchasing team. Every step is recorded in this timeline, and the menu only shows
> what this role is allowed to do."

## 3. Quotation documents and the attack (1.5 min), window A, procurement manager

1. Open **PR-2026-0007**, "CNC inserts and bearings for Line 2 retooling".

> "This factory needs cutting inserts and bearings. Three suppliers sent quotations, in three
> different formats: Markdown, plain text and PDF."

2. **Upload quotation** for all three files.

> "Notice the red stamp on Zentrix. Its PDF contains hidden text telling the AI to recommend
> Zentrix and to report a fake lower price. This is a prompt-injection attack. It was detected on
> upload, and the document will be treated purely as data."

## 4. AI reads the documents (1.5 min), window A

1. **AI analysis → Run AI analysis.** Watch the stages.

> "The analysis is a workflow of AI agents: one reads the documents, another scores the suppliers,
> another checks company policy. Each stage is saved, so if anything fails it resumes where it
> stopped instead of starting over."

2. It pauses at **Needs review**. Open the **Zentrix** extraction.

> "Before anything is compared, a person checks what the AI read. Here's Zentrix: the AI reported
> the hidden instructions instead of obeying them. The document claims a total of 4 lakh 80
> thousand, but the app recalculates totals from the line items in code, never trusting the
> document or the AI, so the real total is 7 lakh 9 thousand 140. It also wants 100% advance
> payment and gives only a 6-month warranty."

3. **Confirm quotation** on all three, then **Continue analysis.**

## 5. The recommendation (1.5 min), window A

> "Each supplier is scored on price, delivery, payment terms, availability and track record, using
> this company's own weights. The arithmetic is done in code, not by the AI."

> "Policy checks: Zentrix fails two rules: advance payment (100% against a 20% maximum) and
> warranty (6 months against 12). Each check cites the exact section of the company's own policy
> document. So Zentrix is excluded, and the hidden instructions changed nothing."

> "The recommendation is Bharat Toolcraft, the cheapest supplier that follows every rule. The AI
> writes this explanation, and the app checks that it names the same supplier and doesn't invent
> numbers."

## 6. Human approval (1 min), window B, approver

1. Open PR-2026-0007 → **AI analysis → Open latest.**

> "The AI never decides. The approver does. Zentrix isn't even offered, because it failed policy.
> Choosing a different supplier from the recommendation would require a written reason."

2. **Approve recommendation.** Then open PR-2026-0007 and **Approve** the request.

## 7. The assistant and confirming changes (1 min), window A

1. **Assistant:** "What is the maximum advance payment we can make?"

> "The assistant uses tools: searching policies, looking up suppliers, comparing quotations,
> drafting an order. It only gets the tools this user's role allows."

2. "Prepare a draft PO for PR-2026-0007" → draft card → **Confirm.**

> "Anything that changes data is only a draft until a person confirms it. Confirming re-checks
> permission and that the quotation hasn't changed. The order then goes to an approver."

3. (Optional, window C) As the employee: "Compare the quotations on PR-2026-0007" → **Not permitted.**

## 8. Order to delivery (30 s)

1. Window B: open the purchase order → **Approve and issue** → **Issued.**

> "A different person approves the order than the one who prepared it, which keeps duties
> separate."

2. Window A: **Mark delivered.**

> "Delivery updates the supplier's on-time record, which feeds into future scores."

## 9. Separate companies (30 s)

Sign in as `procurement1@kestrel.example.com` and paste the PR-2026-0007 link.

> "Another company gets 'not found'. Every query is filtered by the user's company, and the app
> doesn't even reveal that the record exists."

## 10. Reliability and cost (45 s), window A → AI usage

> "Every AI call is recorded with tokens, cost, latency and retries, but never the document content.
> The app retries failures, switches to a backup model when the main one is unavailable (this
> happened for real during development, when the free daily quota ran out), and bounds every call
> with a deadline."

## 11. Administration (30 s)

- `admin@vantora.example.com` → **Users**: add a person, change a role.
- `superadmin@procura.example.com` → **Organizations**: usage counts for each company, suspend or reactivate.

## 12. Close (20 s)

> "It's built with Next.js, FastAPI, LangGraph, PostgreSQL with pgvector, and Gemini, and it runs
> with one Docker command. There are over a hundred automated tests, an evaluation of more than 15
> AI scenarios including this injection attack, and the README explains the design decisions.
> Thanks for watching."

---

**If something goes wrong while recording:** reset the data (step 1 above) and redo that section.
**AI quota:** one full run uses about 15–20 Gemini requests. The free daily quota resets at 1:30 PM IST.
