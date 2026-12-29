"""Ask a language model for the next action, and work out what each answer cost.

The rest of the program uses only the Planner interface, so another provider can be added
without changing the loop.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol

import anthropic

# Dollars for one million tokens: new input, written to cache, read from cache, output.
# From platform.claude.com/docs/en/about-claude/pricing, read on 28 December 2026.
Prices = tuple[Decimal, Decimal, Decimal, Decimal]
HAIKU_PRICES: Prices = (Decimal("0.10"), Decimal("0.125"), Decimal("0.01"), Decimal("0.50"))
# Haiku costs five times as much for a prompt above this many tokens.
LONG_PROMPT_TOKENS: int = 100_000
LONG_PROMPT_FACTOR: int = 5
PRICES: dict[str, Prices] = {"claude-haiku-5-5": HAIKU_PRICES}

MAX_OUTPUT_TOKENS: int = 16_000
MAX_ATTEMPTS: int = 4
DEFAULT_WAIT_SECONDS: float = 10


@dataclass(frozen=True)
class ToolCall:
    """One action, chosen by the model or repeated from a saved step."""

    call_id: str
    name: str
    input: dict[str, Any]
    is_saved: bool = False


@dataclass(frozen=True)
class ToolResult:
    """What happened when an action was tried."""

    call_id: str
    text: str
    is_error: bool


@dataclass(frozen=True)
class Usage:
    """Tokens of one model call, kept apart because each kind has its own price."""

    input_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True)
class Turn:
    """One answer from the model."""

    calls: list[ToolCall] = field(default_factory=list)
    usage: Usage = Usage()
    cost: Decimal = Decimal("0")
    stop_reason: str = ""


class Planner(Protocol):
    """Anything that can choose the next actions."""

    model: str
    rate_limit_seconds: float

    def next_turn(self, results: list[ToolResult]) -> Turn:
        """Report what happened since the last turn, and return the next actions."""


def cost_of(model: str, usage: Usage) -> Decimal:
    """Return the dollars charged for one call."""
    if model not in PRICES:
        raise ValueError(f"no price is known for model '{model}', so its cost cannot be limited")
    new_input, cache_write, cache_read, output = PRICES[model]
    total: Decimal = (
        usage.input_tokens * new_input
        + usage.cache_write_tokens * cache_write
        + usage.cache_read_tokens * cache_read
        + usage.output_tokens * output
    ) / 1_000_000
    prompt_tokens: int = usage.input_tokens + usage.cache_write_tokens + usage.cache_read_tokens
    return total * LONG_PROMPT_FACTOR if prompt_tokens > LONG_PROMPT_TOKENS else total


class ClaudePlanner:
    """Plans with a Claude model through the Messages API."""

    def __init__(
        self,
        client: anthropic.Anthropic,
        model: str,
        task: str,
        instructions: str,
        tool_definitions: Any,  # noqa: ANN401
    ) -> None:
        """Start a conversation about one task."""
        # Fail before the first call, and not after paying for it.
        cost_of(model, Usage())
        self.model = model
        self.rate_limit_seconds = 0.0
        self._client = client
        self._instructions = instructions
        self._tool_definitions = tool_definitions
        # Any, because the library's own types for messages and tools are far longer than the data.
        self._messages: Any = [{"role": "user", "content": task}]

    def next_turn(self, results: list[ToolResult]) -> Turn:
        """Send the results of the last actions, and return the actions Claude chose next."""
        # The API keeps no memory, so every request holds the whole conversation. It is only ever
        # added to: that keeps the cache valid, and the API rejects changes to earlier parts.
        if results:
            self._messages.append(
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": result.call_id,
                            "content": result.text,
                            "is_error": result.is_error,
                        }
                        for result in results
                    ],
                }
            )
        response: Any = self._create()
        self._messages.append({"role": "assistant", "content": response.content})
        usage: Usage = Usage(
            input_tokens=response.usage.input_tokens,
            cache_write_tokens=response.usage.cache_creation_input_tokens or 0,
            cache_read_tokens=response.usage.cache_read_input_tokens or 0,
            output_tokens=response.usage.output_tokens,
        )
        # An answer that was cut off or refused can hold half an action, which must not run.
        calls: list[ToolCall] = [
            ToolCall(block.id, block.name, dict(block.input))
            for block in response.content
            if block.type == "tool_use" and response.stop_reason == "tool_use"
        ]
        return Turn(calls, usage, cost_of(self.model, usage), str(response.stop_reason))

    def _create(self) -> Any:  # noqa: ANN401
        """Call the API, waiting and trying again when the rate limit is reached."""
        # The client could wait by itself, but would not tell for how long. The experiment needs
        # that time separately, because it says nothing about how fast the approach is.
        attempt: int = 1
        while True:
            try:
                return self._client.messages.create(
                    model=self.model,
                    max_tokens=MAX_OUTPUT_TOKENS,
                    system=self._instructions,
                    tools=self._tool_definitions,
                    messages=self._messages,
                    output_config={"effort": "medium"},
                    # Reading the earlier conversation from the cache costs a tenth.
                    cache_control={"type": "ephemeral"},
                )
            except anthropic.RateLimitError as error:
                if attempt == MAX_ATTEMPTS:
                    raise
                try:
                    wait: float = float(error.response.headers["retry-after"])
                except (KeyError, ValueError):
                    # The header is missing, or holds a date instead of a number of seconds.
                    wait = DEFAULT_WAIT_SECONDS
                time.sleep(wait)
                self.rate_limit_seconds += wait
                attempt += 1


# Starts a new conversation about one task.
StartPlanner = Callable[[str], Planner]


def make_start_planner(
    api_key: str, model: str, instructions: str, tool_definitions: Any  # noqa: ANN401
) -> StartPlanner:
    """Return the function that starts a conversation with the real model about a task."""
    # Refuses a model without a price now, and not when a task is half done.
    cost_of(model, Usage())
    # Retries inside the client would hide how long a rate limit made us wait.
    client: anthropic.Anthropic = anthropic.Anthropic(api_key=api_key, max_retries=0)

    def start_planner(task: str) -> Planner:
        return ClaudePlanner(client, model, task, instructions, tool_definitions)

    return start_planner
