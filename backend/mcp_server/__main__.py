"""MCP server for the CellarisBio POC. Run over stdio: `cd backend && .venv/bin/python -m mcp_server`.

Register it in a Claude client
------------------------------
Claude Code (CLI):
    claude mcp add cellarisbio -- /abs/path/poc-starter/backend/.venv/bin/python -m mcp_server
    (run it from `backend/`, or add `--env PYTHONPATH=/abs/path/poc-starter/backend`)

Claude Desktop (`claude_desktop_config.json`):
    {"mcpServers": {"cellarisbio": {
        "command": "/abs/path/poc-starter/backend/.venv/bin/python",
        "args": ["-m", "mcp_server"],
        "cwd": "/abs/path/poc-starter/backend",
        "env": {"DATABASE_URL": "sqlite:////abs/path/poc.db", "DATASET_DIR": "data/dev"}}}}

The server reads the same `.env` and database as the web app, so run the cycle first (`POST /api/cycles`)
or ask Claude to "run workflow W1". Tools: search_contacts, get_pipeline, get_deal_timeline, pipeline_changes,
list_pending_actions, approve_action, reject_action, run_workflow, suppress_contact, sender_health.
"""

from mcp_server.server import build_server


def main() -> None:
    build_server().run("stdio")


if __name__ == "__main__":
    main()
