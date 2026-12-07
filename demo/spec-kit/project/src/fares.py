def fare(adult_fare: int, age: int) -> int:
    """The fare in cents for a rider of `age` years, given the adult fare in cents for the same trip."""
    if age >= 12:
        return adult_fare
    return round(adult_fare / 2)
