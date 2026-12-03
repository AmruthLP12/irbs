class BookingError(Exception):
    """A domain rule rejected the operation. `messages` are safe to show to users."""

    def __init__(self, messages):
        self.messages = [messages] if isinstance(messages, str) else list(messages)
        super().__init__("; ".join(self.messages))


class BookingConflict(BookingError):
    """The requested interval collides with a confirmed booking or an active block."""

    def __init__(self, messages, bookings=(), blocks=()):
        super().__init__(messages)
        self.bookings = list(bookings)
        self.blocks = list(blocks)
