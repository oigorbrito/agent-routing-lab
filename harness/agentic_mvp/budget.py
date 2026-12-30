"""Conservative in-process reservation gate; not a provider pricing oracle."""
from decimal import Decimal
from threading import Lock

class BudgetRefused(RuntimeError):
    pass

class ReservationLedger:
    """Charge the entire certified upper bound until explicit settlement.
    Unknown charges permanently freeze the ledger. No persistence or cross-process guarantee.
    """
    def __init__(self, ceiling: Decimal):
        if not isinstance(ceiling, Decimal) or not ceiling.is_finite() or ceiling <= 0:
            raise ValueError('positive finite Decimal ceiling required')
        self.ceiling = ceiling
        self._spent = Decimal(0)
        self._pending: dict[int, Decimal] = {}
        self._unknown = False
        self._next = 0
        self._lock = Lock()

    def reserve(self, upper: Decimal):
        if not isinstance(upper, Decimal) or not upper.is_finite() or upper <= 0:
            raise ValueError('positive finite certified upper bound required')
        with self._lock:
            if self._unknown or self._spent + sum(self._pending.values(), Decimal(0)) + upper > self.ceiling:
                raise BudgetRefused('budget unavailable')
            self._next += 1
            self._pending[self._next] = upper
            return self._next

    def settle(self, ticket, actual):
        with self._lock:
            upper = self._pending.pop(ticket)
            if not isinstance(actual, Decimal) or not actual.is_finite() or actual < 0:
                self._spent += upper
                self._unknown = True
                raise BudgetRefused('unknown charge')
            self._spent += actual
            if actual > upper:
                self._unknown = True
                raise BudgetRefused('certified upper bound violated')

    def release(self, ticket):
        """Return a reservation whose request provably never left this process.

        Only for failures where nothing was sent, such as a refused TCP connection.
        Anything that may have reached the provider must go through settle().
        """
        with self._lock:
            self._pending.pop(ticket)

    def snapshot(self):
        with self._lock:
            return self._spent, sum(self._pending.values(), Decimal(0)), self._unknown
