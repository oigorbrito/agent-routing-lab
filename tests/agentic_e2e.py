"""Single seven-module integration gate: explicit fake or real VM."""
import asyncio
import io
import tempfile
from pathlib import Path
from unittest.mock import patch
from prompt_toolkit.application import create_app_session
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput
from prompt_toolkit.history import InMemoryHistory
from rich.console import Console
from pydantic_ai_pax import Session
from pydantic_ai_pax.commands import Commands
from pydantic_ai_pax.ui.prompt.live_prompt import LivePrompt
from pydantic_ai_pax.ui.prompt.image_input import ImageInput
from pydantic_ai_pax.ui.prompt.interrupts import Interrupts
from pydantic_ai.models.function import FunctionModel, DeltaToolCall
from pydantic_ai.messages import ModelRequest, ToolReturnPart
from pydantic_ai_harness.boxlite_sandbox import BoxLiteSandbox
import argparse
from contextlib import nullcontext
from harness.agentic_mvp.agent import build_isolated_agent
from harness.agentic_mvp.policy import TrajectoryPolicy
import json

def tool(name,args,ident):
    return {0:DeltaToolCall(name=name,json_args=json.dumps(args),tool_call_id=ident)}

async def main(real=False):
    calls=[]
    def returns(messages):
        return {p.tool_call_id:p.content for m in messages if isinstance(m,ModelRequest)
                for p in m.parts if isinstance(p,ToolReturnPart)}
    async def weak(messages,info):
        calls.append('weak')
        if len(calls)==1:
            yield tool('write_file',{'path':'probe.txt','content':'ARL_E2E'},'write')
        else:
            yield tool('run_command',{'command':'cat probe.txt'},'shell')
    async def strong(messages,info):
        calls.append('strong')
        if len(calls)==3:
            assert 'ARL_E2E' in str(returns(messages)['shell'])
        if len(calls)<11:
            yield tool('read_file',{'path':'probe.txt'},'read'+str(len(calls)))
        else:
            observed=returns(messages)
            assert any('Old environment output:' in str(v) for v in observed.values()),observed
            assert 'ARL_E2E' in str(observed['read10'])
            yield 'ARL_E2E_PASS'
    with tempfile.TemporaryDirectory() as tmp:
        fake=None
        if not real:
            from tests.harness.boxlite_sandbox.fake_boxlite import FakeBoxLite
            fake=FakeBoxLite(Path(tmp).resolve())
        ref=None
        with (nullcontext() if real else patch('pydantic_ai_harness.boxlite_sandbox._backend.boxlite',fake.module)):
            try:
                agent=build_isolated_agent(FunctionModel(stream_function=weak,model_name='weak'),
                    FunctionModel(stream_function=strong,model_name='strong'),
                    image='python:3.12-slim' if real else 'alpine:3.20',policy=TrajectoryPolicy(max_weak_steps=2))
                output=io.StringIO()
                with create_pipe_input() as pipe, create_app_session(input=pipe,output=DummyOutput()):
                    live=LivePrompt(console=Console(file=output,force_terminal=True,width=80,height=24),
                        commands=Commands(),history=InMemoryHistory(),images=ImageInput(),
                        interrupts=Interrupts(),toolbar=lambda:[('','ready')],clock=lambda:0,
                        panel=lambda _:(),full_screen=True)
                    async with live.opened():
                        pipe.send_text('seven module probe\r')
                        prompt=await asyncio.wait_for(live.read(),10)
                        session=Session(agent,deps=None)
                        result=await asyncio.wait_for(session.prompt(prompt),120)
                        ref=result.workspace.ref
                        assert ref.provider=='boxlite'
                        assert result.output=='ARL_E2E_PASS'
                        assert calls==['weak']*2+['strong']*9,calls
                        if fake is not None:
                            assert len(fake.boxes)==1
                        assert 'Old environment output:' not in str(returns(session.messages))
                        assert 'ARL_E2E' in str(returns(session.messages)['read10'])
            finally:
                try:
                    if ref is not None:
                        await BoxLiteSandbox().destroy(ref)
                    if fake is not None and ref is not None:
                        assert not fake.boxes
                finally:
                    if fake is not None:
                        fake.close()
    print('ARL_SEVEN_MODULE_REAL_E2E_PASS' if real else 'ARL_SEVEN_MODULE_E2E_PASS')

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--real',action='store_true')
    asyncio.run(main(parser.parse_args().real))
