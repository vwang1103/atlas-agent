"""Exercise the real loop with scripted model responses and no network."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from anthropic.types import MessageParam, TextBlock, ToolUseBlock

from atlas_agent.loop import agent_loop, chat
from atlas_agent.permissions import PermissionPolicy
from atlas_agent.tools.builtin import create_default_registry
from atlas_agent.tools.runtime import ToolRuntime
from atlas_agent.workspace import Workspace


@pytest.fixture
def runtime(tmp_path):
    workspace = Workspace(tmp_path)
    return ToolRuntime(create_default_registry(workspace), PermissionPolicy(workspace))


def reply(reason, *blocks):
    return SimpleNamespace(stop_reason=reason, content=list(blocks))


def tool(call_id, name="get_current_time", **arguments):
    return ToolUseBlock(type="tool_use", id=call_id, name=name, input=arguments)


def answer(text):
    return reply("end_turn", TextBlock(type="text", text=text))


def test_follow_up_includes_previous_turn(runtime):
    client = Mock()
    first = answer("Understood.")
    client.messages.create.side_effect = [first, answer("42")]
    history: list[MessageParam] = []
    chat(client, "test", history, "Remember 42.", runtime)
    assert chat(client, "test", history, "Which number?", runtime) == "42"
    assert client.messages.create.call_args.kwargs["messages"] == [
        {"role": "user", "content": "Remember 42."},
        {"role": "assistant", "content": first.content},
        {"role": "user", "content": "Which number?"},
    ]


def test_tool_results_and_errors_return_together_on_last_allowed_step(
    monkeypatch, tmp_path
):
    now = "2026-01-01T00:00:00+00:00"
    monkeypatch.setattr("atlas_agent.tools.builtin.get_current_time", lambda _: now)
    workspace = Workspace(tmp_path)
    runtime = ToolRuntime(
        create_default_registry(workspace), PermissionPolicy(workspace)
    )
    client = Mock()
    request = reply("tool_use", tool("a"), tool("b", "unknown"), tool("c", zone="UTC"))
    final = answer("Midnight UTC.")
    client.messages.create.side_effect = [request, final]
    history: list[MessageParam] = [{"role": "user", "content": "Time?"}]

    assert agent_loop(client, "test", history, runtime, max_steps=2) == "Midnight UTC."
    sent = client.messages.create.call_args.kwargs["messages"]
    assert sent == history[:-1]
    assert sent[1] == {"role": "assistant", "content": request.content}
    assert sent[2]["role"] == "user"
    results = sent[2]["content"]
    assert [result["tool_use_id"] for result in results] == ["a", "b", "c"]
    assert all(result["type"] == "tool_result" for result in results)
    assert [result["is_error"] for result in results] == [False, True, True]
    assert results[0]["content"] == now
    assert "Unknown tool" in results[1]["content"]
    assert "Validation error" in results[2]["content"]
    assert history[-1] == {"role": "assistant", "content": final.content}


@pytest.mark.parametrize("limit", [0, 1, 3])
def test_repeated_tool_calls_stop_at_limit_without_saving_turn(runtime, limit):
    client = Mock()
    client.messages.create.return_value = reply("tool_use", tool("a"))
    history: list[MessageParam] = [
        {"role": "user", "content": "Hi"},
        {"role": "assistant", "content": "Hello"},
    ]
    before = history.copy()
    with pytest.raises(RuntimeError, match="Maximum agent steps exceeded"):
        chat(client, "test", history, "Time?", runtime, max_steps=limit)
    assert client.messages.create.call_count == limit
    assert history == before


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (reply("tool_use"), "Missing tool requests"),
        (reply("max_tokens"), "Unexpected model stop reason"),
        (answer(" "), "no text"),
    ],
)
def test_invalid_response_leaves_history_unchanged(runtime, response, error):
    client = Mock()
    client.messages.create.return_value = response
    history: list[MessageParam] = []
    with pytest.raises(RuntimeError, match=error):
        chat(client, "test", history, "Hello", runtime)
    assert history == []
