"""One saved step, and how its placeholders are filled in. The same for every application."""

import re

from pydantic import BaseModel, ConfigDict

# These arguments hold a typed value. The others name the control.
VALUE_ARGUMENTS: tuple[str, ...] = ("text", "date")
# These actions change nothing on the screen, so they are not saved.
ACTIONS_LEFT_OUT: frozenset[str] = frozenset({"look", "finish"})


class StepError(Exception):
    """A run cannot be saved as steps, or a step does not fit the task."""


class ScreenState(BaseModel):
    """What the screen shows at one moment, apart from the contents of the windows."""

    model_config = ConfigDict(frozen=True)

    windows: list[str]
    status_bar: str


class Step(BaseModel):
    """One action that can be repeated, and what the screen should show before and after it."""

    model_config = ConfigDict(frozen=True)

    intent: str
    action: str
    arguments: dict[str, str]
    expect_before: ScreenState
    expect_after: ScreenState


def fill_placeholders(text: str, values: dict[str, str]) -> str:
    """Put this task's values in the place of the placeholders."""

    def value_of(match: re.Match[str]) -> str:
        if match[0] not in values:
            raise StepError(f"there is no value for {match[0]}")
        return values[match[0]]

    return re.sub(r"\{[^{}]*\}", value_of, text)


def fill_step(step: Step, values: dict[str, str]) -> Step:
    """Return the step as it should be done for this task."""

    def fill_state(state: ScreenState) -> ScreenState:
        return ScreenState(
            windows=[fill_placeholders(title, values) for title in state.windows],
            status_bar=fill_placeholders(state.status_bar, values),
        )

    return Step(
        intent=fill_placeholders(step.intent, values),
        action=step.action,
        arguments={
            name: fill_placeholders(value, values) for name, value in step.arguments.items()
        },
        expect_before=fill_state(step.expect_before),
        expect_after=fill_state(step.expect_after),
    )


def whole_words(value: str) -> re.Pattern[str]:
    """Return a pattern that finds a value, but not as a part of a longer word or number."""
    return re.compile(rf"(?<!\w){re.escape(value)}(?!\w)")
