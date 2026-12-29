"""Check costs, and how Claude's answers are read, without calling the API."""

from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx2
import pytest

from replay_agent.gnucash_tools import (
    INSTRUCTIONS,
    REPAIR_INSTRUCTIONS,
    REPAIR_TOOL_DEFINITIONS,
    TOOL_DEFINITIONS,
)
from replay_agent.planner import ClaudePlanner, ToolResult, Turn, Usage, cost_of

MODEL: str = "claude-haiku-5-5"


def test_cost_uses_a_separate_price_for_each_kind_of_token() -> None:
    """One million of each kind is far above the long prompt limit, so use small numbers."""
    usage: Usage = Usage(
        input_tokens=10_000,
        cache_write_tokens=20_000,
        cache_read_tokens=50_000,
        output_tokens=2_000,
    )
    # 0.001 + 0.0025 + 0.0005 + 0.001
    assert cost_of(MODEL, usage) == Decimal("0.005")


def test_long_prompts_cost_more() -> None:
    """Above 100,000 tokens in one prompt, cached ones included, Haiku costs five times more."""
    at_limit: Usage = Usage(input_tokens=50_000, cache_read_tokens=50_000)
    above_limit: Usage = Usage(input_tokens=50_001, cache_read_tokens=50_000)
    assert cost_of(MODEL, at_limit) == Decimal("0.0055")
    assert cost_of(MODEL, above_limit) == Decimal("0.0275005")


def test_unknown_model_is_refused() -> None:
    """Without a price the cost limit could not work."""
    with pytest.raises(ValueError, match="no price"):
        cost_of("claude-unknown", Usage())


class PretendClient:
    """Stands in for the Anthropic client and returns prepared answers."""

    def __init__(self, *answers: Any) -> None:  # noqa: ANN401
        """Prepare the answers. An exception is raised instead of returned."""
        self.answers = list(answers)
        self.requests: list[dict[str, Any]] = []
        self.messages = self

    def create(self, **request: Any) -> Any:  # noqa: ANN401
        """Return the next answer."""
        # Copy the list, because the planner adds to the same one afterwards.
        self.requests.append(request | {"messages": list(request["messages"])})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def make_answer(stop_reason: str = "tool_use") -> Any:  # noqa: ANN401
    """Return an answer with a thinking block, which comes first, and one action."""
    return SimpleNamespace(
        stop_reason=stop_reason,
        content=[
            SimpleNamespace(type="thinking", thinking="", signature="abc"),
            SimpleNamespace(type="tool_use", id="t1", name="press_key", input={"key": "Tab"}),
        ],
        usage=SimpleNamespace(
            input_tokens=5,
            cache_creation_input_tokens=7,
            cache_read_input_tokens=None,
            output_tokens=3,
        ),
    )


def make_planner(client: PretendClient) -> ClaudePlanner:
    """Return a planner that uses the pretend client."""
    return ClaudePlanner(
        client,  # type: ignore[arg-type]
        MODEL,
        "Enter the bill.",
        INSTRUCTIONS,
        TOOL_DEFINITIONS,
    )


def test_answer_is_read_and_the_conversation_only_grows() -> None:
    """The API rejects a conversation whose earlier parts were changed."""
    client: PretendClient = PretendClient(make_answer(), make_answer())
    claude: ClaudePlanner = make_planner(client)
    turn: Turn = claude.next_turn([])
    assert [(call.call_id, call.name, call.input) for call in turn.calls] == [
        ("t1", "press_key", {"key": "Tab"})
    ]
    assert turn.usage == Usage(input_tokens=5, cache_write_tokens=7, output_tokens=3)

    claude.next_turn([ToolResult("t1", "Enter the Entry Description", False)])
    first, second = client.requests
    assert second["messages"][: len(first["messages"])] == first["messages"]
    assert second["messages"][-1]["content"][0]["tool_use_id"] == "t1"


def test_a_repair_has_its_own_instructions() -> None:
    """Told to enter a whole bill, the model would not stop after one step."""
    client: PretendClient = PretendClient(make_answer(), make_answer())
    make_planner(client).next_turn([])
    ClaudePlanner(
        client,  # type: ignore[arg-type]
        MODEL,
        "Enter the vendor.",
        REPAIR_INSTRUCTIONS,
        REPAIR_TOOL_DEFINITIONS,
    ).next_turn([])
    whole, repair = client.requests
    assert whole["system"] == INSTRUCTIONS
    assert whole["tools"] == TOOL_DEFINITIONS
    assert repair["system"] == REPAIR_INSTRUCTIONS
    names: list[list[str]] = [
        [tool["name"] for tool in request["tools"]] for request in client.requests
    ]
    assert names[0] == names[1]
    changed: list[str] = [
        new["name"] for old, new in zip(whole["tools"], repair["tools"], strict=True) if old != new
    ]
    assert changed == ["finish"]


def test_actions_of_a_cut_off_answer_are_not_run() -> None:
    """An answer that stopped for another reason can hold half an action."""
    turn: Turn = make_planner(PretendClient(make_answer("max_tokens"))).next_turn([])
    assert turn.calls == []
    assert turn.stop_reason == "max_tokens"


@pytest.mark.parametrize(
    ("header", "expected_wait"),
    [("4", 4.0), ("Mon, 28 Dec 2026 12:00:00 GMT", 10.0)],
)
def test_waiting_for_a_rate_limit_is_measured(
    monkeypatch: pytest.MonkeyPatch, header: str, expected_wait: float
) -> None:
    """The experiment must not count this waiting as slowness of the agent."""
    waits: list[float] = []
    monkeypatch.setattr("replay_agent.planner.time.sleep", waits.append)
    response: httpx2.Response = httpx2.Response(
        429, headers={"retry-after": header}, request=httpx2.Request("POST", "https://example.com")
    )
    error: anthropic.RateLimitError = anthropic.RateLimitError(
        "slow down", response=response, body=None
    )
    claude: ClaudePlanner = make_planner(PretendClient(error, make_answer()))
    assert len(claude.next_turn([]).calls) == 1
    assert waits == [expected_wait]
    assert claude.rate_limit_seconds == expected_wait
