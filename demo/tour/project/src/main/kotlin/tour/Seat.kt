package tour

data class Seat(val row: Int, val window: Boolean)

/** The seat to offer when this one is taken. */
fun nextSeat(seat: Seat, skip: Int?): Seat = Seat(seat.row + (skip ?: 1), seat.window)
