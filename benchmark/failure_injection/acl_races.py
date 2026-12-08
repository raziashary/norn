"""P12-T03: change access between ranking and release."""

from collections.abc import Callable
from typing import Any


def between(original: Callable[..., Any], change: Callable[[], object]) -> Callable[..., Any]:
    """Run ``change`` once, just before ``original``."""
    done: list[bool] = []

    def wrapped(*args: Any, **kwargs: Any) -> Any:
        if not done:
            done.append(True)
            change()
        return original(*args, **kwargs)

    return wrapped
