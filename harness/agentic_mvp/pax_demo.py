"""Credential-free terminal demo; not a production agent or a shell executor."""
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.messages import ModelRequest, ToolReturnPart
from .agent import build_agent

async def weak(messages, info):
    from pydantic_ai.models.function import DeltaToolCall
    yield {0: DeltaToolCall(name='echo', json_args='{"value":"ARL_PAX_OK"}', tool_call_id='pax_probe')}

async def strong(messages, info):
    returns = [p for m in messages if isinstance(m, ModelRequest) for p in m.parts
               if isinstance(p, ToolReturnPart) and p.tool_call_id=='pax_probe']
    if len(returns)!=1 or returns[0].content!='ARL_PAX_OK':
        raise RuntimeError('Pax handoff lost tool result')
    yield 'ARL_PAX_HANDOFF_PASS'

agent = build_agent(FunctionModel(stream_function=weak, model_name='weak'),
                    FunctionModel(stream_function=strong, model_name='strong'))

@agent.tool_plain
def echo(value: str) -> str:
    return value
