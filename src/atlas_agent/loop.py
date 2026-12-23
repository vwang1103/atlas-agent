"""Bounded model and tool execution with caller-owned history."""

from anthropic import Anthropic
from anthropic.types import MessageParam, ToolParam, ToolResultBlockParam

from atlas_agent.tools.runtime import ToolCall, ToolRuntime

SYSTEM_PROMPT = (
    "You are AtlasAgent, a helpful assistant. "
    "Answer clearly and concisely. "
    "Use available tools when appropriate."
)


def agent_loop(
    client: Anthropic,
    model: str,
    messages: list[MessageParam],
    runtime: ToolRuntime,
    max_steps: int = 20,
) -> str:
    """Answer the pending user message, counting each model call as one step."""
    pending = messages.copy()

    for _ in range(max_steps):
        response = client.messages.create(
            model=model,
            system=SYSTEM_PROMPT,
            messages=pending.copy(),
            tools=[
                ToolParam(
                    name=schema["name"],
                    description=schema["description"],
                    input_schema=schema["input_schema"],
                )
                for schema in runtime.schemas()
            ],
            max_tokens=4096,
        )

        pending.append(
            {
                "role": "assistant",
                "content": response.content,
            }
        )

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

        calls = [
            ToolCall(
                id=block.id,
                name=block.name,
                arguments=block.input,
            )
            for block in response.content
            if block.type == "tool_use"
        ]

        if not calls:
            raise RuntimeError("Missing tool requests")

        results = [runtime.execute(call) for call in calls]

        tool_results: list[ToolResultBlockParam] = [
            {
                "type": "tool_result",
                "tool_use_id": result.tool_call_id,
                "content": result.content,
                "is_error": result.is_error,
            }
            for result in results
        ]

        pending.append(
            {
                "role": "user",
                "content": tool_results,
            }
        )

    raise RuntimeError(f"Maximum agent steps exceeded ({max_steps})")


def chat(
    client: Anthropic,
    model: str,
    messages: list[MessageParam],
    user_input: str,
    runtime: ToolRuntime,
    *,
    max_steps: int = 20,
) -> str:
    """Save the entire turn only after a complete reply."""
    if not user_input.strip():
        raise ValueError("Enter a non-empty message.")

    pending: list[MessageParam] = [
        *messages,
        {"role": "user", "content": user_input},
    ]

    answer = agent_loop(
        client,
        model,
        pending,
        runtime,
        max_steps,
    )

    messages.extend(pending[len(messages) :])
    return answer
