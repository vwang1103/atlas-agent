"""Interactive AtlasAgent session."""

import json
import os
import sys
from argparse import ArgumentParser
from dataclasses import replace
from functools import partial
from pathlib import Path

from anthropic import Anthropic, APIError
from anthropic.types import MessageParam
from dotenv import load_dotenv

from atlas_agent.loop import chat
from atlas_agent.permissions import PermissionMode, PermissionPolicy
from atlas_agent.sandbox.backends.docker import DockerTestRunner
from atlas_agent.sandbox.contracts import SandboxConfig, SandboxError
from atlas_agent.tools.builtin import create_default_registry
from atlas_agent.tools.runtime import ToolCall, ToolRuntime
from atlas_agent.workspace import Workspace


def show_sandbox(config: SandboxConfig | None) -> None:
    if config is None:
        print("Sandbox disabled. Start with --sandbox docker and explicit files.")
        return
    limits = config.limits
    print(f"Local Docker • {config.image}")
    print("Python unittest discovery in tests/ • Network disabled")
    print(
        f"Limits: {limits.timeout_seconds:g}s, {limits.memory_mb} MiB, "
        f"{limits.cpus:g} CPU, {limits.max_processes} processes"
    )
    print("Read-only snapshot:", json.dumps(config.files))


def request_approval(call: ToolCall, *, sandbox: SandboxConfig | None = None) -> bool:
    """Request explicit user approval for a tool operation."""
    print("\nPermission requested")
    print(f"Tool: {call.name}")
    if call.name == "run_tests":
        if sandbox is None:
            return False
        show_sandbox(sandbox)
        print("Run project code and return captured output to the model?")
    else:
        print(json.dumps(call.arguments, indent=2, ensure_ascii=True))

    try:
        answer = input("Approve? [y/N]: ")
    except (EOFError, KeyboardInterrupt):
        print()
        return False

    return answer.strip().lower() == "y"


def run_session(
    client: Anthropic,
    model: str,
    runtime: ToolRuntime,
    sandbox: SandboxConfig | None = None,
) -> None:
    messages: list[MessageParam] = []
    policy = runtime.policy

    print(f"Workspace: {policy.workspace.root}")
    print(f"Permission mode: {policy.mode.value}")
    print("AtlasAgent • Commands: /tools, /mode, /sandbox, exit.")

    while True:
        try:
            prompt = input("Atlas > ").strip()
            if not prompt:
                continue

            if prompt.lower() in {"exit", "quit"}:
                return
            if prompt == "/sandbox":
                show_sandbox(sandbox)
                continue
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
    parser.add_argument(
        "--sandbox", choices=["docker"], help="Enable local test execution"
    )
    parser.add_argument("--sandbox-image", help="Trusted, preinstalled Python image")
    parser.add_argument(
        "--sandbox-file",
        action="append",
        metavar="PATH",
        help="Include a workspace file in each run (repeat for each file)",
    )
    args = parser.parse_args()
    if args.sandbox and not (args.sandbox_image and args.sandbox_file):
        parser.error("Docker requires --sandbox-image and at least one --sandbox-file")
    if not args.sandbox and (args.sandbox_image or args.sandbox_file):
        parser.error("Sandbox options require --sandbox docker")

    load_dotenv(".env")
    key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    model = os.getenv("ANTHROPIC_MODEL", "").strip()
    if not key or not model:
        parser.error(
            "Set ANTHROPIC_API_KEY and ANTHROPIC_MODEL in .env or the environment."
        )

    workspace = Workspace(Path.cwd())
    runner = None
    config = None
    if args.sandbox:
        try:
            config = SandboxConfig(args.sandbox_image, tuple(args.sandbox_file))
            for path in config.files:
                workspace.resolve_file(path)
            # Pin the approved image for this session even if its tag changes.
            image_id = DockerTestRunner(workspace, config).check_available()
            config = replace(config, image=image_id)
            runner = DockerTestRunner(workspace, config)
        except (SandboxError, OSError, ValueError) as exc:
            parser.error(str(exc))
    registry = create_default_registry(workspace, runner)
    policy = PermissionPolicy(workspace, PermissionMode.DEFAULT)
    runtime = ToolRuntime(
        registry, policy, approve=partial(request_approval, sandbox=config)
    )

    with Anthropic(api_key=key) as client:
        run_session(client, model, runtime, config)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
