"""Single-turn model inference with caller-owned conversation history."""

from anthropic import Anthropic
from anthropic.types import MessageParam

SYSTEM_PROMPT = "You are AtlasAgent, a helpful assistant. Answer clearly and concisely."


def chat(
    client: Anthropic, model: str, messages: list[MessageParam], user_input: str
) -> str:
    """Send one turn and save both messages only after a complete reply."""
    if not user_input.strip():
        raise ValueError("Enter a non-empty message.")

    user: MessageParam = {"role": "user", "content": user_input}
    response = client.messages.create(
        model=model,
        system=SYSTEM_PROMPT,
        messages=[*messages, user],
        max_tokens=4096,
    )
    if response.stop_reason != "end_turn":
        raise RuntimeError(f"Unexpected model stop reason: {response.stop_reason}")

    answer = "\n".join(block.text for block in response.content if block.type == "text")
    if not answer.strip():
        raise RuntimeError("The model returned no text.")

    messages.append(user)
    messages.append({"role": "assistant", "content": response.content})
    return answer
