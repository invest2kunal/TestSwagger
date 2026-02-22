# Jira Integration

Python integration to fetch Jira stories and download Swagger/OpenAPI files from attachments or links in the story description.

## Setup

1. Ensure the project venv is activated and dependencies are installed:
   ```bash
   source .venv/bin/activate  # or .venv\Scripts\Activate.ps1 on Windows
   pip install -r requirements.txt
   ```

2. Add Jira credentials to your `.env` file in the project root:
   ```
   JIRA_BASE_URL=https://your-domain.atlassian.net
   JIRA_EMAIL=your-email@example.com
   JIRA_API_TOKEN=your-api-token
   ```

   Create an API token at: https://id.atlassian.com/manage-profile/security/api-tokens

## Run the UI

From the project root:

```bash
streamlit run jira_integration/app.py
```

(The app runs as a module; run from the project root so `jira_integration` is on the path.)

## Usage

1. Open the Streamlit UI in your browser
2. Enter a Jira story key (e.g. `PROJ-123`) and press Enter — the story is **fetched automatically**
3. YAML/Swagger attachments are **automatically downloaded** to `jira_integration/sampleyaml/`
4. Click **Build payloads** to generate test payloads (positive, negative, boundary) from the specs
5. Payloads are saved to `payment/{YYYY-MM-DD_HH-MM-SS}/payloads.json`
