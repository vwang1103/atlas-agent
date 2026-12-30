"""Interactive AtlasAgent session."""

import json
import os
import sys
from argparse import ArgumentParser
from pathlib import Path

from anthropic import Anthropic, APIError
from anthropic.types import MessageParam
from dotenv import load_dotenv

from atlas_agent.loop import chat
from atlas_agent.permissions import PermissionMode, PermissionPolicy
from atlas_agent.tools.builtin import create_default_registry
from atlas_agent.tools.runtime import ToolCall, ToolRuntime
from atlas_agent.workspace import Workspace


def request_approval(call: ToolCall) -> bool:
    """Request explicit user approval for a tool operation."""
    print("\nPermission requested")
    print(f"Tool: {call.name}")
    print(json.dumps(call.arguments, indent=2, ensure_ascii=True))

    try:
        answer = input("Approve? [y/N]: ")
    except (EOFError, KeyboardInterrupt):
        print()
        return False

    return answer.strip().lower() == "y"


def run_session(client: Anthropic, model: str, runtime: ToolRuntime) -> None:
    messages: list[MessageParam] = []
    policy = runtime.policy

    print(f"Workspace: {policy.workspace.root}")
    print(f"Permission mode: {policy.mode.value}")
    print("AtlasAgent • Type /tools, /mode, or exit to quit.")

    while True:
        try:
            prompt = input("Atlas > ").strip()
            if not prompt:
                continue

            if prompt.lower() in {"exit", "quit"}:
                return
            if prompt == "/tools":
                for schema in runtime.schemas():
                    print(f"{schema['name']}: {schema['description']}")
                continue
            if prompt == "/mode":
                print(f"Current mode: {policy.mode.value}")
                continue
            if prompt.startswith("/mode "):
                value = prompt.split(maxsplit=1)[1]

                try:
                    policy.mode = PermissionMode(value)
                    print(f"Mode changed to {policy.mode.value}")
                except ValueError:
                    print("Invalid mode. Use read-only, default, or accept-edits.")

                continue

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
    policy = PermissionPolicy(workspace, PermissionMode.DEFAULT)
    runtime = ToolRuntime(registry, policy, approve=request_approval)

    with Anthropic(api_key=key) as client:
        run_session(client, model, runtime)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
