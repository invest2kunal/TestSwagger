"""AI Agent: Configure frequency and story backlog for automated runs."""

import json
import subprocess
import sys
from pathlib import Path

_WORKSPACE = Path(__file__).resolve().parents[2]
_JIRA_DIR = _WORKSPACE / "jira_integration"
if str(_WORKSPACE) not in sys.path:
    sys.path.insert(0, str(_WORKSPACE))

import streamlit as st

st.set_page_config(page_title="AI Agent", layout="wide")

CONFIG_PATH = _JIRA_DIR / "agent_config.json"


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        return {"frequency_minutes": 5, "story_backlog": []}
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def save_config(config: dict) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(config, indent=2), encoding="utf-8")


st.title("AI Agent")

st.markdown(
    "Configure the **AI Agent** to automatically run payloads for stories in the backlog. "
    "The agent wakes up at the configured frequency, fetches each story, builds payloads, runs tests, "
    "and creates/updates Jira defects. Tests that now pass have their defects marked Done."
)

config = load_config()

with st.expander("Configuration", expanded=True):
    freq = st.number_input(
        "Run frequency (minutes)",
        min_value=1,
        max_value=1440,
        value=config.get("frequency_minutes", 5),
        help="How often the agent runs (e.g. 5 = every 5 minutes)",
        key="agent_freq",
    )
    if st.button("Save frequency"):
        cfg = load_config()
        cfg["frequency_minutes"] = int(freq)
        save_config(cfg)
        st.success(f"Saved. Agent will run every {freq} minute(s).")
        st.rerun()

st.subheader("Story backlog")
st.caption("Add Jira story keys to run. The agent will fetch, build, and run payloads for each.")

backlog = config.get("story_backlog") or []

# Add story
col_add, _ = st.columns([2, 3])
with col_add:
    new_story = st.text_input("Add story key", placeholder="e.g. PROJ-123", key="new_story")
    if st.button("Add to backlog") and new_story:
        key = new_story.strip()
        if key and key not in backlog:
            cfg = load_config()
            cfg.setdefault("story_backlog", []).append(key)
            save_config(cfg)
            st.success(f"Added {key}")
            st.rerun()
        elif key in backlog:
            st.warning(f"{key} already in backlog")

# List and remove
if backlog:
    st.markdown("**Stories in backlog:**")
    for i, key in enumerate(backlog):
        c1, c2 = st.columns([4, 1])
        with c1:
            st.markdown(f"- **{key}**")
        with c2:
            if st.button("Remove", key=f"rm_{i}"):
                cfg = load_config()
                cfg["story_backlog"] = [k for k in cfg.get("story_backlog", []) if k != key]
                save_config(cfg)
                st.rerun()
else:
    st.info("No stories in backlog. Add story keys above.")

st.divider()
st.subheader("Run the agent")

st.markdown(
    "Start the agent process. It will run until stopped (Ctrl+C). "
    "You can run it in a terminal:"
)
st.code("python -m jira_integration.run_agent", language="bash")

if st.button("Run agent now (one cycle)", key="run_once"):
    with st.spinner("Running agent for all stories..."):
        cfg = load_config()
        backlog_list = cfg.get("story_backlog") or []
        if not backlog_list:
            st.warning("No stories in backlog. Add stories first.")
        else:
            try:
                result = subprocess.run(
                    [sys.executable, "-m", "jira_integration.run_agent", "--once"],
                    capture_output=True,
                    text=True,
                    timeout=300,
                    cwd=str(_WORKSPACE),
                    env={**__import__("os").environ},
                )
                out = result.stdout + result.stderr
                st.text_area("Output", value=out, height=200)
                if result.returncode != 0:
                    st.error(f"Agent exited with code {result.returncode}")
            except subprocess.TimeoutExpired:
                st.warning("Agent run timed out (5 min). Run in terminal for long-running use.")
            except Exception as e:
                st.error(str(e))
