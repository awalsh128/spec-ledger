from dataclasses import dataclass
from decimal import Decimal


class TooLate(Exception):
    """The guest has already arrived."""


@dataclass
class Policy:
    """A hotel's refund policy. `fee` is what it keeps from a saver booking."""

    fee: Decimal

    def refund(self, paid: Decimal, plan: str, days_before: int) -> Decimal:
        """The refund for a booking cancelled this many days before arrival."""
        if days_before < 0:
            raise TooLate
        if plan == "flex":
            return paid
        return max(paid - self.fee, Decimal("0.00"))


async def greeting(name: str | None) -> str:
    """The first line of an email to a guest."""
    return f"Hello {name or 'guest'}"
