from __future__ import annotations


def compute_envelope_month(
    budgeted_minor: int,
    activity_minor: int,
    carryover_minor: int,
    adjustment_minor: int = 0,
) -> int:
    """Return the amount available in one envelope category."""
    return (
        int(budgeted_minor)
        + int(activity_minor)
        + int(carryover_minor)
        + int(adjustment_minor)
    )


def compute_tracking_month(planned_minor: int, activity_minor: int) -> int:
    """Return plan minus actual for a tracking-budget category."""
    return int(planned_minor) - int(activity_minor)


def apply_credit_carryover(
    payment_minor: int,
    budgeted_payment_minor: int,
) -> int:
    """Return the remaining budget needed to cover a credit-card payment."""
    return max(0, int(budgeted_payment_minor) - int(payment_minor))
