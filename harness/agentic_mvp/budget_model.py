"""Reserve before model I/O, including streams.

Only for audited single-attempt transports with independently enforced cost bounds.
The caller certifies that bound; this wrapper does not enforce provider pricing,
SDK retries, server-side continuation or other out-of-band billing.
"""
from contextlib import asynccontextmanager
from pydantic_ai.models.wrapper import WrapperModel
from .budget import BudgetRefused, ReservationLedger

# Exceptions raised while opening the connection: the request body was never sent,
# so nothing can have been billed. Matched by name along the cause chain, because
# SDKs wrap them (for example openai.APIConnectionError around httpx.ConnectError).
_NOT_SENT_NAMES = frozenset({'ConnectionRefusedError', 'ConnectError', 'ConnectTimeout'})


def request_not_sent(exc):
    """True only when the cause chain shows a failure to connect, before any byte was sent."""
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        if type(exc).__name__ in _NOT_SENT_NAMES:
            return True
        exc = exc.__cause__ or exc.__context__
    return False


class ReservedModel(WrapperModel):
    def __init__(self, wrapped, *, ledger: ReservationLedger, upper, price):
        super().__init__(wrapped)
        self.ledger = ledger
        self.upper = upper
        self.price = price

    def _fail(self, ticket, exc):
        """Account for a failed request, then let the caller see the original error.

        A request that never left the process returns its reservation. Any other
        failure is an unknown charge and freezes the ledger, as before; the
        resulting BudgetRefused is attached as a note instead of replacing the
        provider error, so an Ollama outage is not reported as a budget problem.
        """
        if request_not_sent(exc):
            self.ledger.release(ticket)
            return
        try:
            self.ledger.settle(ticket, None)
        except BudgetRefused as refused:
            exc.add_note(f'budget ledger frozen: {refused}')

    def _settle(self, ticket, response):
        try:
            actual = self.price(response)
        except BaseException as exc:
            self._fail(ticket, exc)
            raise
        self.ledger.settle(ticket, actual)

    async def request(self, messages, model_settings, model_request_parameters):
        ticket = self.ledger.reserve(self.upper)
        try:
            response = await super().request(messages, model_settings, model_request_parameters)
        except BaseException as exc:
            self._fail(ticket, exc)
            raise
        self._settle(ticket, response)
        return response

    @asynccontextmanager
    async def request_stream(self, messages, model_settings, model_request_parameters, run_context=None):
        ticket = self.ledger.reserve(self.upper)
        try:
            async with super().request_stream(messages, model_settings, model_request_parameters, run_context) as stream:
                yield stream
                # A stream may have been exited before its terminal usage arrived.
                # Until a provider-specific completeness proof exists, never refund it.
            # Conservatively charge the certified maximum, even on normal exit.
        except BaseException as exc:
            self._fail(ticket, exc)
            raise
        self.ledger.settle(ticket, self.upper)
