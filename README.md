# AtlasAgent

A Python client for Claude. Each call to `chat()` sends the conversation so far and saves the completed turn.

## Project structure

```text
atlas-agent/
├── src/atlas_agent/  # Model calls and conversation history
├── .env.example      # API configuration template
└── pyproject.toml    # Project settings and dependencies
```

## Setup

Install [uv](https://docs.astral.sh/uv/) and run these commands from the project root.

```sh
uv sync --locked
cp -n .env.example .env
```

For live requests, set `ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL` in `.env`.

## Verify the installation

These checks run without an API key.

```sh
uv run python -c "from atlas_agent.loop import chat"
uv run ruff check .
uv run ruff format --check .
```
