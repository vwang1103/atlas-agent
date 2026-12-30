"""Interactive AtlasAgent session."""

import os
import sys
from argparse import ArgumentParser
from pathlib import Path

from anthropic import Anthropic, APIError
from anthropic.types import MessageParam
from dotenv import load_dotenv

from atlas_agent.loop import chat
from atlas_agent.permissions import PermissionPolicy
from atlas_agent.tools.builtin import create_default_registry
from atlas_agent.tools.runtime import ToolRuntime
from atlas_agent.workspace import Workspace


def run_session(client: Anthropic, model: str, runtime: ToolRuntime):
    messages: list[MessageParam] = []
    print("AtlasAgent • Type /tools to list tools, or exit or quit to leave.")
    while True:
        try:
            prompt = input("Atlas > ").strip()
            if prompt.lower() in {"exit", "quit"}:
                return
            if prompt == "/tools":
                for schema in runtime.schemas():
                    print(f"{schema['name']}: {schema['description']}")
                continue
            if prompt:
                print(chat(client, model, messages, prompt, runtime))

        except (EOFError, KeyboardInterrupt):
            print()
            return

        except (APIError, RuntimeError) as exc:
            print(f"Turn failed: {exc}", file=sys.stderr)


def main() -> int:
    parser = ArgumentParser(description="Start an interactive AtlasAgent session.")
    parser.parse_args()

    load_dotenv(".env")
    key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    model = os.getenv("ANTHROPIC_MODEL", "").strip()
    if not key or not model:
        parser.error(
            "Set ANTHROPIC_API_KEY and ANTHROPIC_MODEL in .env or the environment."
        )

    workspace = Workspace(Path.cwd())
    registry = create_default_registry(workspace)
    policy = PermissionPolicy(workspace)
    runtime = ToolRuntime(registry, policy)

    with Anthropic(api_key=key) as client:
        run_session(client, model, runtime)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
