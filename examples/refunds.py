"""Small refund example for the PR Reviewer demo."""


def refund(amount_cents: int, remaining_cents: int) -> int:
    """Subtract a valid refund from the remaining balance.

    >>> refund(400, 1000)
    600
    >>> refund(1000, 1000)
    0
    """
    if amount_cents <= 0:
        raise ValueError("Refund must be positive")
    if amount_cents >= remaining_cents:
        raise ValueError("Refund exceeds the remaining balance")
    return remaining_cents + amount_cents
