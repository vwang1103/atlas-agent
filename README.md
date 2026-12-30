# AtlasAgent

A terminal coding agent that uses Claude to read and edit workspace files and
optionally run Python tests in local Docker. Each turn allows up to 20 model calls.

## Project structure

```text
atlas-agent/
├── src/atlas_agent/   # Agent loop, tools, permissions and sandbox
├── src/atlas_cli/     # Interactive session and approvals
├── tests/             # Offline and opt-in Docker tests
├── examples/          # Calculator repair exercise
├── .env.example       # API configuration template
└── pyproject.toml     # Project settings and dependencies
```

## Setup

Install [uv](https://docs.astral.sh/uv/) and run from the project root.

```sh
uv sync --locked
cp -n .env.example .env
```

Set `ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL` in the working directory's
`.env` or export them for live sessions.

## Verify the installation

These checks require no API credentials.

```sh
uv run atlas-cli --help
uv run ruff check .
uv run ruff format --check .
```

## CLI

Run `uv run atlas-cli` in a trusted workspace. Use `/tools`, `/mode` and
`/sandbox` to inspect the session. Type `exit` to quit.

| Command | File edits | Test execution |
|---|---|---|
| `/mode read-only` | Deny | Deny |
| `/mode default` | Ask | Ask |
| `/mode accept-edits` | Allow eligible edits | Ask |

Only an explicit `y` approves a request. Workspace reads are allowed in all
modes. File contents and test output can be sent to Claude.

## Sandbox

Execution is off by default. The example requires local Docker Desktop with
the `desktop-linux` context and a trusted local Python image. Provision the
image once with `docker pull python:3.11-slim` if needed. AtlasAgent never
pulls images or falls back to host execution.

For a live exercise, export both Anthropic variables first. From the repo
root, start a session in a disposable copy of the intentionally buggy example.

```sh
(
  cli="$PWD/.venv/bin/atlas-cli"
  demo=$(mktemp -d) || exit 1
  cp -R examples/calculator "$demo/" || exit 1
  cd "$demo/calculator" || exit 1
  "$cli" --sandbox docker --sandbox-image python:3.11-slim \
    --sandbox-file calculator.py --sandbox-file tests/test_calculator.py
)
```

Ask “Run the tests, fix addition in calculator.py, and rerun the tests.”
Expect one failing test followed by one pass. Review each approval. The copy
remains in the temporary directory shown at startup.

Each run uses a fresh read-only snapshot of the listed files, an unprivileged
user, no external networking and bounded resources. Discovery runs under
`tests/` using Python's unittest framework. Only a successful run with at
least one recorded pass counts as verified. Use trusted disposable projects.
Project code can manipulate its own test results, and this local setup is
unsuitable for hostile multi-tenant workloads.

## Testing

```sh
uv run pytest -q                      # Offline, no Docker or API key
uv run pytest -m docker -q            # Live Docker, no API key
uv run pytest -m docker -k repair -q  # Scripted model, real tools and Docker
```

Set `ATLAS_TEST_IMAGE` to override the local integration-test image.
