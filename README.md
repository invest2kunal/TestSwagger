# SPYAgentOpenAIBased — Full Working Starter

A scheduled market-monitoring agent that:
- runs on a schedule (APScheduler)
- stores history in SQLite (WAL)
- computes features (ta)
- runs a simple backtest harness
- trains a small model (logistic regression)
- produces a daily report (console / Slack / email)
- optionally uses OpenAI APIs to enrich news (summary/sentiment/topics)

**Educational only — not investment advice.**

---

## 1) Setup

### macOS/Linux
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Windows (PowerShell)
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

---

## 2) Configure secrets (.env)

Copy and edit:
```bash
cp .env.example .env
```

Fill in at least:
- `OPENAI_API_KEY=...` (only needed if OpenAI enrichment enabled)

For Jira integration (`streamlit run jira_integration/app.py`):
- `JIRA_BASE_URL=https://your-domain.atlassian.net`
- `JIRA_EMAIL=your-email@example.com`
- `JIRA_API_TOKEN=your-api-token`
- `PAYMENT_API_BASE_URL=http://localhost:8081` (optional; for Run payloads)
- `JIRA_DEFECT_PROJECT=PROJ` (optional; project key for auto-created defect when API is down)
- `JIRA_DEFECT_ASSIGNEE=account-id-xxx` (optional; Jira account ID to assign defect to)

If using email reporting:
- `SMTP_PASSWORD=...`

---

## 3) Configure config.yaml

Copy and edit:
```bash
cp config.example.yaml config.yaml
```

Key toggles:
- `openai.enabled`: true/false
- `reporting.slack.enabled`: true/false
- `reporting.email.enabled`: true/false

---

## 4) Start everything (Spring Boot + Jira Streamlit UI)

```bash
./start.sh
```

This starts the Spring Boot API (port 8081) and the Streamlit Jira integration. Press Ctrl+C to stop both.

---

## 5) Initialize DB

```bash
python run_pipeline.py init-db
```

This creates `./data/agent.sqlite` by default.

---

## 6) Run once (daily pipeline)

```bash
python run_pipeline.py run-daily
```

---

## 7) Start scheduler (intraday + daily + weekly training)

```bash
python run_pipeline.py run-scheduler
```

Scheduler defaults (local time):
- Intraday: every 15 minutes
- Daily: 16:45
- Weekly train: Saturday 10:00

Adjust in `config.yaml`.

---

## Useful commands

```bash
python run_pipeline.py run-intraday
python run_pipeline.py train-weekly
python run_pipeline.py backtest --start 2022-01-01 --end 2025-12-31
```

---

## Notes / Limits

- Market data uses `yfinance` as a placeholder. Replace with your broker/data vendor for production.
- Options IV/OI/strike selection are **not** implemented (need options chain data). The agent outputs an **action template**.
- Backtest is a toy exposure proxy (sanity check). Replace with options PnL simulation when you have chain data.

