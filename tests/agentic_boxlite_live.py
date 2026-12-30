"""Real micro-VM gate; synthetic inference only; never substitute a fake."""
import asyncio
import os
import tempfile
from pathlib import Path
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.messages import ModelResponse, ToolCallPart, ToolReturnPart, ModelRequest, TextPart
from pydantic_ai.usage import UsageLimits
from pydantic_ai_harness.boxlite_sandbox import BoxLiteSandbox, BoxLiteSandboxBackend
from harness.agentic_mvp.agent import build_isolated_agent

async def main():
    with tempfile.TemporaryDirectory() as tmp:
        sentinel=Path(tmp)/'host-only'
        sentinel.write_text('host sentinel')
        os.environ['ARL_HOST_SENTINEL']='host-only-value'
        backend=BoxLiteSandboxBackend(image='python:3.12-slim', allow_internet_access=False)
        try:
            assert (await backend.run(['test','!','-e',str(sentinel)])).exit_code==0
            assert (await backend.run(['python','-c','import os; assert "ARL_HOST_SENTINEL" not in os.environ'])).exit_code==0
            probe=await backend.run(['python','-c','import socket; socket.create_connection(("1.1.1.1",443),timeout=3)'],timeout=10)
            assert probe.exit_code!=0, 'unexpected guest network access'
            calls=[]
            def weak(messages,info):
                calls.append('weak')
                return ModelResponse(parts=[ToolCallPart('write_file',{'path':'probe.txt','content':'ARL_REAL_VM'},tool_call_id='write')])
            def strong(messages,info):
                calls.append('strong')
                if len(calls)==2:
                    return ModelResponse(parts=[ToolCallPart('run_command',{'command':'cat probe.txt'},tool_call_id='read')])
                outputs=[p.content for m in messages if isinstance(m,ModelRequest) for p in m.parts if isinstance(p,ToolReturnPart) and p.tool_call_id=='read']
                assert len(outputs)==1 and 'ARL_REAL_VM' in str(outputs[0]),outputs
                return ModelResponse(parts=[TextPart('confirmed')])
            agent=build_isolated_agent(FunctionModel(weak,model_name='weak'),FunctionModel(strong,model_name='strong'),image='python:3.12-slim')
            result=await agent.run('synthetic real VM probe',workspace=backend,usage_limits=UsageLimits(request_limit=3))
            assert result.output=='confirmed' and calls==['weak','strong','strong']
            assert result.workspace.ref==backend.ref
            assert sentinel.read_text()=='host sentinel'
        finally:
            if backend.ref is not None:
                await BoxLiteSandbox().destroy(backend.ref)
            os.environ.pop('ARL_HOST_SENTINEL',None)
    print('ARL_REAL_BOXLITE_PASS')

if __name__=='__main__':
    asyncio.run(main())
