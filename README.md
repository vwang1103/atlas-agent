# AtlasAgent

A terminal agent that uses Claude, keeps conversation history in memory, and can check the UTC time. Each turn allows up to 20 model calls.

## Project structure

```text
atlas-agent/
├── src/atlas_agent/  # Agent loop and tools
├── src/atlas_cli/    # Interactive terminal interface
├── tests/            # Offline agent tests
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
uv run atlas-cli --help
```

## CLI

```sh
uv run atlas-cli
```

Type `/tools` to list available tools without calling Claude.
Try “What time is it in UTC?” Type `exit` or `quit` to end the session.

## Testing

Run the offline tests for conversation history, tool calls, errors, and iteration limits.

```sh
uv run pytest -q
```
