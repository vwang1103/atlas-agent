"""Bounded model and tool execution with caller-owned history."""

from anthropic import Anthropic
from anthropic.types import MessageParam, ToolResultBlockParam, ToolUseBlock

from .tools import TOOLS, execute_tool

SYSTEM_PROMPT = (
    "You are AtlasAgent, a helpful assistant. Answer clearly and concisely. "
    "Use get_current_time when you need the current date or time."
)


def _tool_result(call: ToolUseBlock) -> ToolResultBlockParam:
    try:
        output = execute_tool(call.name, call.input)
        is_error = False
    except (ValueError, OSError, OverflowError) as exc:
        output = f"Tool error: {exc}"
        is_error = True
    return {
        "type": "tool_result",
        "tool_use_id": call.id,
        "content": output,
        "is_error": is_error,
    }


def agent_loop(
    client: Anthropic, model: str, messages: list[MessageParam], max_steps: int = 20
) -> str:
    """Answer the pending user message, counting each model call as one step."""
    pending = messages.copy()
    for _ in range(max_steps):
        response = client.messages.create(
            model=model,
            system=SYSTEM_PROMPT,
            messages=pending.copy(),
            tools=TOOLS,
            max_tokens=4096,
        )
        pending.append({"role": "assistant", "content": response.content})

        if response.stop_reason == "end_turn":
            answer = "\n".join(
                block.text for block in response.content if block.type == "text"
            )
            if not answer.strip():
                raise RuntimeError("The model returned no text.")
            messages.extend(pending[len(messages) :])
            return answer

        if response.stop_reason != "tool_use":
            raise RuntimeError(f"Unexpected model stop reason: {response.stop_reason}")

        calls = [block for block in response.content if block.type == "tool_use"]
        if not calls:
            raise RuntimeError("Missing tool requests")
        results = [_tool_result(call) for call in calls]
        pending.append({"role": "user", "content": results})

    raise RuntimeError(f"Maximum agent steps exceeded ({max_steps})")


def chat(
    client: Anthropic,
    model: str,
    messages: list[MessageParam],
    user_input: str,
    *,
    max_steps: int = 20,
) -> str:
    """Save the entire turn only after a complete reply."""
    if not user_input.strip():
        raise ValueError("Enter a non-empty message.")
    pending: list[MessageParam] = [*messages, {"role": "user", "content": user_input}]
    answer = agent_loop(client, model, pending, max_steps)
    messages.extend(pending[len(messages) :])
    return answer
