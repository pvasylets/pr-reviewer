"""Small refund example for the PR Reviewer demo."""


def refund(amount_cents: int, remaining_cents: int) -> int:
    """Return the new balance after a partial or full refund."""
    if amount_cents <= 0:
        raise ValueError("Refund must be positive")
    if amount_cents >= remaining_cents:
        raise ValueError("Refund exceeds the remaining balance")
    return remaining_cents - amount_cents
