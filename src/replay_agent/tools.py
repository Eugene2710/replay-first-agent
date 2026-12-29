"""Describe actions in the way the model's API expects. Each application has its own list."""

from typing import Any


class ToolError(Exception):
    """An action was blocked or failed. The model is told why and may try something else."""


def choice_argument(description: str, options: tuple[str, ...]) -> dict[str, Any]:
    """Describe a text argument that must be one of these options."""
    return {"type": "string", "description": description, "enum": list(options)}


def text_argument(description: str) -> dict[str, Any]:
    """Describe a text argument."""
    return {"type": "string", "description": description}


def define_tool(name: str, description: str, **arguments: dict[str, Any]) -> dict[str, Any]:
    """Describe one action. Every argument is required."""
    return {
        "name": name,
        "description": description,
        "input_schema": {
            "type": "object",
            "properties": arguments,
            "required": list(arguments),
            "additionalProperties": False,
        },
    }


def for_repair(tool_definitions: Any) -> Any:  # noqa: ANN401
    """Return the same actions, but with finish meaning one step and not the whole task."""
    return [
        (
            define_tool("finish", "Say that the step is done and the screen to reach is showing.")
            if definition["name"] == "finish"
            else definition
        )
        for definition in tool_definitions
    ]
