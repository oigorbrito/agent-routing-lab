"""Reserve before model I/O, including streams.

Only for audited single-attempt transports with independently enforced cost bounds.
The caller certifies that bound; this wrapper does not enforce provider pricing,
SDK retries, server-side continuation or other out-of-band billing.
"""
from contextlib import asynccontextmanager
from pydantic_ai.models.wrapper import WrapperModel
from .budget import ReservationLedger

class ReservedModel(WrapperModel):
    def __init__(self, wrapped, *, ledger: ReservationLedger, upper, price):
        super().__init__(wrapped)
        self.ledger = ledger
        self.upper = upper
        self.price = price

    def _settle(self, ticket, response):
        try:
            actual = self.price(response)
        except BaseException:
            self.ledger.settle(ticket, None)
            raise
        self.ledger.settle(ticket, actual)

    async def request(self, messages, model_settings, model_request_parameters):
        ticket = self.ledger.reserve(self.upper)
        try:
            response = await super().request(messages, model_settings, model_request_parameters)
        except BaseException:
            self.ledger.settle(ticket, None)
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
        except BaseException:
            self.ledger.settle(ticket, None)
            raise
        self.ledger.settle(ticket, self.upper)
