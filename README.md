# Cargo Knowledge Assistant: RAG with n8n + Voyage AI + Supabase pgvector + Claude

A chat assistant for a cargo and parts shipping team. It answers questions **only from the team handbook** and shows which part of the handbook each answer comes from. When the handbook does not cover a question, it says so instead of guessing. All documents in this repository are fictional.

## Demo video (1:39)

https://github.com/user-attachments/assets/45100e59-a90b-44e0-9f8c-a084352a75fa

A team member asks a question, the assistant searches the handbook,
and Claude answers with sources.
Automation developed by Teymur Adigozalov. Fake data, AI voice.

## The problem

In a cargo and parts shipping team, the rules live in many places: export documents, dangerous goods, customs steps, booking deadlines, packaging, contacts. New employees ask the same questions again and again, and experienced colleagues lose time answering them. Under time pressure people guess, and a wrong answer about dangerous goods or customs can stop a shipment.

A general chatbot does not help here: it does not know the team's own rules, and it answers confidently even when it is wrong.

## The solution

Retrieval-augmented generation (RAG) with two n8n workflows:

**1. Load documents** (form at `/form/kb-upload`)
1. Upload the handbook files (Markdown).
2. Code splits every file into sections (one per `##` heading), each starting with the document title and section name.
3. **Voyage AI** (`voyage-4`) turns every section into a vector of 1,024 numbers that represents its meaning.
4. The sections and vectors are saved in **Supabase** (PostgreSQL with pgvector). Uploading a file again replaces its old version.

**2. Assistant** (n8n hosted chat)
1. The question is turned into a vector with Voyage AI.
2. A SQL function in Supabase finds the sections closest in meaning (cosine similarity).
3. Sections below a similarity threshold are dropped; the rest go to **Claude** as numbered sources.
4. Claude must answer only from those sources, cite them like `[1]`, and reply "I could not find this in the handbook." when they do not contain the answer.
5. The reply lists the cited sources, and every question is logged in Supabase (`kb_questions`) to see what people ask and what the handbook is missing.

![Chat answer with sources](docs/chat_answer.png)

## The workflows

![Assistant workflow](docs/n8n_assistant_canvas.png)

## Design choices

- **Grounded answers only.** Outside knowledge is not allowed, so the assistant never invents a deadline or a rule.
- **Sources on every answer,** so a person can check the handbook in seconds.
- **"I don't know" is a valid answer.** It is tested on purpose (see Results).
- **Sections as chunks.** The handbook is written in short sections, so one section is one idea, and each chunk carries its title.
- **Never silent.** If Claude is not available, the chat gives a polite fallback message; a logging problem never blocks the reply.
- **Measured, not assumed.** `tests/eval.js` asks 15 questions through the real chat and scores the answers.

## Try it

1. Run `sql/01_knowledge_base.sql` in the Supabase SQL Editor (creates the pgvector table, the question log and the search function).
2. Create a free Voyage AI account and an API key. In n8n create a **Header Auth** credential: name `Authorization`, value `Bearer <your key>`.
3. Import both workflows from `n8n/` and connect credentials: Voyage AI (Header Auth), Supabase API, Anthropic API.
4. Fill in your Supabase project URL in **Config (edit me)** in both workflows.
5. Open `/form/kb-upload` and upload the six files from `knowledge_base/`.
6. Open the chat URL of the **Chat** node and ask a question.

Tests: `node tests/split_test.js` (offline, chunking) and `node tests/eval.js <chat-url>` (live, 15 questions).

## Results

Measured on 15 questions sent through the real chat (`tests/eval.js`), with the six handbook files loaded:

| Check | Result |
|---|---|
| Handbook questions answered correctly, with the right source document | **12 / 12** |
| Off-topic or missing questions answered with "I could not find this in the handbook." (price per kg, a UN number not in the handbook, football) | **3 / 3** |
| Average reply time | **3.8 s** (slowest 5.0 s) |
| Claude cost per question (Haiku, ~720 input / ~140 output tokens) | **~$0.00014** |
| Loading the whole handbook (26 sections) | one form upload, 1,811 Voyage tokens (free tier) |

A question is counted as correct only when the reply cites the expected handbook file and contains the key facts (for example "6000" for volumetric weight, "14:00" for the customs cut-off). For the three off-topic questions, the assistant must say it could not find the answer and must not invent one.

## What I would add next

- Read the handbook straight from Google Drive or SharePoint and reload it when a file changes.
- Add a Telegram or Slack front end for the team.
- Hybrid search (vectors + keywords) for part numbers and codes, which pure vector search can miss.
- A larger test set written by the team, run automatically after every handbook change.

---

Developed by **Teymur Adigozalov** · [GitHub profile](https://github.com/TimMerlo)
