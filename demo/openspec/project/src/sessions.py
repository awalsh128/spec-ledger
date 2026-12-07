def signed_out(idle_minutes: int) -> bool:
    """Whether a member who has been idle for `idle_minutes` minutes is signed out."""
    return idle_minutes >= 15
