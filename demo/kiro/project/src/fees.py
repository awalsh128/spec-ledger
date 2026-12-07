def late_fee(days_late: int) -> int:
    """The late fee in cents for a book returned `days_late` days after its due date."""
    if days_late <= 2:
        return 0
    return min(25 * days_late, 500)
