# Meeting CRM

A personal CRM where AI agents do the admin after every sales call. Paste a transcript (or dictate one) and Claude:

- **Scores the call**: an overall score plus discovery, next steps, pricing and rapport, with specific coaching
- **Tracks every promise, both ways**: what you committed to and what the client committed to, with due dates and overdue flags
- **Drafts the follow-up email** in your voice, ready to copy or open in your mail app
- **Moves the deal** through the pipeline (New → Scoping → Proposal → Negotiation → Won/Lost)
- **Builds your contact book**: clients, partners, prospects and the people at each
- **Preps your next call**: open questions, risks and what to bring
- **Answers questions** about everything ("What did I promise Kavita?", "Which deals are stuck?")

![Overview](docs/overview.png)
![Call detail](docs/call.png)

## Run it

You need Python 3.10+ and access to Claude.

```bash
cd meeting-crm
ant auth login            # or: export ANTHROPIC_API_KEY=sk-ant-...
./run.sh                  # first run creates .venv and installs dependencies
```

Open http://127.0.0.1:8000. Click **Load sample data** to explore before logging a real call.

- `ant auth login` signs in through the browser with a Claude Console account; no key to copy. An API key from https://console.anthropic.com works too.
- If Claude Code warns that its own `/login` is expiring, run `/login` there before running `ant auth login`. Otherwise Claude Code may switch to this Console sign-in and bill the conversation to that organization.

## Getting calls in

| Way | How |
|---|---|
| Paste | Copy the transcript from Zoom, Google Meet, Teams or Otter, or type rough notes |
| Upload | `.txt`, `.vtt` or `.srt` (timestamps are stripped automatically) |
| Dictate | The **Dictate** button uses your browser's built-in speech recognition (Chrome, Edge, Safari). Talk through the call right after it ends |

Notes in any format work, including Hinglish. The agents work out who is who.

## Use it from your phone or laptop

The server listens on `127.0.0.1` only, so nobody else on your network can see your CRM. To reach it from your other devices privately, use [Tailscale](https://tailscale.com):

```bash
tailscale serve 8000      # https://<your-machine>.<tailnet>.ts.net, visible only to your devices
```

Avoid `HOST=0.0.0.0` on shared Wi-Fi: the app has no login.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `MEETING_CRM_MODEL` | `claude-opus-5-5` | Claude model used by the agents |
| `MEETING_CRM_DB` | `data/meeting_crm.db` | SQLite file holding all your data (back this file up) |
| `HOST` / `PORT` | `127.0.0.1` / `8000` | Where the server listens |

## How it works

```
browser (static/)  ──►  FastAPI (app/main.py)  ──►  SQLite (data/meeting_crm.db)
                              │
                              └─► Claude (app/ai.py)
                                   • analyze_call: one structured-output call returns
                                     score, promises, email, deal stage, people, prep
                                   • ask: answers questions over a snapshot of the CRM
```

- Each call is analysed in the background; the page updates when the agents finish. **Re-run agents** on a call replaces its promises and follow-up.
- Responses are validated against Pydantic schemas (`app/schemas.py`), so the data that lands in the database is always well-formed.
- Requests use server-side fallback: if a safety classifier declines a request, the API retries it on another model automatically.
- Cost: one analysis is a single request (roughly the transcript length plus ~2k tokens out). At Opus 5.5 prices ($4 / $20 per million tokens) a 30-minute call transcript costs roughly 10 to 20 US cents, including the model's thinking. Questions to Ask cost less.

Transcripts are sent to the Claude API for analysis. Everything else stays in the local SQLite file.
