"""The part of the safety check that is the same for every application.

This is code and not a prompt, because a model can ignore or misread an instruction. Each
application adds its own rules, and blocks everything it has no rule for.
"""

from typing import Any

from replay_agent.planner import ToolCall
from replay_agent.tools import ToolError


def require(is_allowed: bool, reason: str) -> None:
    """Block the action unless the condition holds."""
    if not is_allowed:
        raise ToolError(f"blocked: {reason}")


def check_arguments(call: ToolCall, tool_definitions: Any) -> None:  # noqa: ANN401
    """Block unknown tools, and arguments that are missing, extra or not text."""
    schemas: dict[str, dict[str, Any]] = {
        definition["name"]: definition["input_schema"] for definition in tool_definitions
    }
    require(call.name in schemas, f"there is no tool '{call.name}'")
    expected: set[str] = set(schemas[call.name]["required"])
    require(set(call.input) == expected, f"{call.name} needs exactly {sorted(expected)}")
    require(
        all(isinstance(value, str) for value in call.input.values()), "every argument must be text"
    )
