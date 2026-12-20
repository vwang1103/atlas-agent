"""Interactive AtlasAgent session."""

import os
import sys
from argparse import ArgumentParser

from anthropic import Anthropic, APIError
from anthropic.types import MessageParam
from dotenv import load_dotenv

from atlas_agent.loop import chat


def run_session(client: Anthropic, model: str) -> None:
    messages: list[MessageParam] = []
    print("AtlasAgent • Type exit or quit to leave.")
    while True:
        try:
            prompt = input("Atlas > ").strip()
            if prompt.lower() in {"exit", "quit"}:
                return
            if prompt:
                print(chat(client, model, messages, prompt))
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
    with Anthropic(api_key=key) as client:
        run_session(client, model)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
