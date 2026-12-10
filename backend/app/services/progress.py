from __future__ import annotations

from typing import Any, Protocol


class ProgressCallback(Protocol):
    """Receives coarse, human-readable progress while a search runs.

    Implementations must not raise: a broken listener must never fail a paid search.
    """

    def __call__(self, *, stage: str, message: str, **fields: Any) -> None: ...


def tell(
    progress: ProgressCallback | None,
    stage: str,
    message: str,
    **fields: Any,
) -> None:
    if progress is not None:
        progress(stage=stage, message=message, **fields)
