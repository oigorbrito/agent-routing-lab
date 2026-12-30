import asyncio
from decimal import Decimal as D
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai import Agent
from harness.agentic_mvp.agent import build_agent
from harness.agentic_mvp.budget import ReservationLedger, BudgetRefused
from harness.agentic_mvp.budget_model import ReservedModel

async def main():
    ledger=ReservationLedger(D('1'))
    calls=[]
    def sync_model(messages, info):
        calls.append('request')
        return ModelResponse(parts=[TextPart('ok')])
    async def stream_model(messages, info):
        calls.append('stream')
        yield 'ok'
    def wrap(model):
        return ReservedModel(model,ledger=ledger,upper=D('0.6'),price=lambda response:D('0.2'))
    weak=wrap(FunctionModel(sync_model,model_name='weak'))
    strong=wrap(FunctionModel(stream_function=stream_model,model_name='strong'))
    assert (await build_agent(weak,strong).run('probe')).output=='ok'
    assert ledger.snapshot()==(D('0.2'),D('0'),False)
    async with Agent(strong).run_stream('probe') as result:
        assert await result.get_output()=='ok'
    assert ledger.snapshot()==(D('0.8'),D('0'),False)
    try:
        await Agent(weak).run('refused')
    except BudgetRefused:
        pass
    else:
        raise AssertionError('unfunded request sent')
    assert calls==['request','stream'], calls
    print('ARL_RESERVED_MODEL_PASS')

if __name__=='__main__':
    asyncio.run(main())
