"""What the investigator's answer is allowed to change. Plain code, so the model cannot argue."""

from collections.abc import Collection

MAX_ADJUSTMENT = 10
# Impossible travel and a test charge are too strong for an explanation to soften.
NEVER_LOWERED = frozenset({"F3", "F8"})


def allowed_adjustment(
    proposed: int, cited: Collection[str], fired: Collection[str], *, flagged: bool
) -> int:
    """The adjustment to use: at most 10 points either way, and 0 when a rule forbids it."""
    if not cited or not set(cited) <= set(fired):
        return 0
    if proposed < 0 and (flagged or NEVER_LOWERED & set(fired)):
        return 0  # only an analyst can clear a flag
    return max(-MAX_ADJUSTMENT, min(MAX_ADJUSTMENT, proposed))
