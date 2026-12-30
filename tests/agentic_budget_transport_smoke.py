"""ReservedModel keeps the provider's own error, and returns reservations that were never sent."""
import asyncio
from decimal import Decimal as D
from pydantic_ai import Agent
from pydantic_ai.models.function import FunctionModel
from harness.agentic_mvp.budget import ReservationLedger, BudgetRefused
from harness.agentic_mvp.budget_model import ReservedModel, request_not_sent


class ConnectError(Exception):
    """Same name as httpx.ConnectError: a failure to connect, before anything was sent."""


class SDKConnectionError(Exception):
    """Stands in for an SDK wrapper such as openai.APIConnectionError."""


def failing(exc):
    def model(messages, info):
        raise exc
    return FunctionModel(model, model_name='failing')


async def outcome(exc):
    ledger = ReservationLedger(D('1'))
    agent = Agent(ReservedModel(failing(exc), ledger=ledger, upper=D('0.4'), price=lambda r: D('0')))
    try:
        await agent.run('probe')
    except BaseException as raised:
        return raised, ledger
    raise AssertionError('the failing model did not raise')


async def main():
    # Refused connection: original error, reservation returned, ledger usable.
    raised, ledger = await outcome(ConnectionRefusedError('ollama is down'))
    assert type(raised) is ConnectionRefusedError, type(raised)
    assert ledger.snapshot() == (D('0'), D('0'), False), ledger.snapshot()
    ledger.reserve(D('0.4'))

    # The same, wrapped by an SDK: the cause chain is followed.
    wrapped = SDKConnectionError('connection error')
    wrapped.__cause__ = ConnectError('connect failed')
    raised, ledger = await outcome(wrapped)
    assert type(raised) is SDKConnectionError, type(raised)
    assert ledger.snapshot() == (D('0'), D('0'), False), ledger.snapshot()

    # Any other failure may have been billed: original error kept, ledger frozen, note attached.
    raised, ledger = await outcome(RuntimeError('500 from provider'))
    assert type(raised) is RuntimeError, type(raised)
    assert any('budget ledger frozen' in note for note in getattr(raised, '__notes__', [])), raised
    assert ledger.snapshot() == (D('0.4'), D('0'), True), ledger.snapshot()
    try:
        ledger.reserve(D('0.1'))
    except BudgetRefused:
        pass
    else:
        raise AssertionError('an unknown charge must freeze the ledger')

    assert request_not_sent(ConnectionRefusedError()) and not request_not_sent(TimeoutError())
    print('ARL_BUDGET_TRANSPORT_PASS')


if __name__ == '__main__':
    asyncio.run(main())
