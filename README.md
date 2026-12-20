# AtlasAgent

A Python 3.13 starter package for building an agent with Claude.

## Project structure

```text
atlas-agent/
├── src/atlas_agent/  # Core Python package
├── .env.example      # API configuration template
└── pyproject.toml    # Project settings and dependencies
```

## Setup

Install [uv](https://docs.astral.sh/uv/) and run these commands from the project root.

```sh
uv sync --locked
cp -n .env.example .env
```

## Verify the installation

These checks run without an API key.

```sh
uv run python -c "import atlas_agent, anthropic, dotenv"
uv run ruff check .
uv run ruff format --check .
```
