"""Exercise native tools in upstream's fake BoxLite; not a VM isolation proof."""
import asyncio
import tempfile
from pathlib import Path
from unittest.mock import patch
from pydantic_ai.messages import ModelResponse, ModelRequest, ToolCallPart, ToolReturnPart, TextPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.usage import UsageLimits
from pydantic_ai_harness.boxlite_sandbox import BoxLiteSandbox
from tests.harness.boxlite_sandbox.fake_boxlite import FakeBoxLite
from harness.agentic_mvp.agent import build_isolated_agent

async def main():
    with tempfile.TemporaryDirectory() as tmp:
        fake = FakeBoxLite(Path(tmp).resolve())
        steps = []
        def model(messages, info):
            tools = {t.name for t in info.function_tools}
            assert tools == {'read_file','write_file','edit_file','search_files','list_directory','run_command'}, tools
            n = len(steps)
            steps.append(n)
            if n == 0:
                return ModelResponse(parts=[ToolCallPart('write_file', {'path':'probe.txt','content':'ARL_WORKSPACE_OK'},tool_call_id='write')])
            if n == 1:
                return ModelResponse(parts=[ToolCallPart('run_command', {'command':'cat probe.txt'},tool_call_id='shell')])
            if n == 2:
                outputs = [p.content for m in messages if isinstance(m,ModelRequest) for p in m.parts if isinstance(p,ToolReturnPart) and p.tool_call_id=='shell']
                assert len(outputs)==1 and 'ARL_WORKSPACE_OK' in str(outputs[0]), outputs
                return ModelResponse(parts=[ToolCallPart('read_file', {'path':'probe.txt'},tool_call_id='read')])
            assert n == 3
            outputs = [p.content for m in messages if isinstance(m,ModelRequest) for p in m.parts if isinstance(p,ToolReturnPart) and p.tool_call_id=='read']
            assert len(outputs)==1 and 'ARL_WORKSPACE_OK' in str(outputs[0]), outputs
            return ModelResponse(parts=[TextPart('confirmed')])
        with patch('pydantic_ai_harness.boxlite_sandbox._backend.boxlite',fake.module):
            try:
                agent=build_isolated_agent(FunctionModel(model,model_name='weak'),FunctionModel(model,model_name='strong'),image='alpine:3.20')
                result=await agent.run('synthetic workspace probe',usage_limits=UsageLimits(request_limit=4))
                assert result.output=='confirmed' and len(fake.boxes)==1
                assert result.workspace.ref.provider=='boxlite'
                await BoxLiteSandbox().destroy(result.workspace.ref)
                assert not fake.boxes
            finally:
                fake.close()
    print('ARL_NATIVE_TOOLS_FAKE_BOXLITE_PASS')

if __name__=='__main__':
    asyncio.run(main())
