"""Standalone offline integration test, intentionally outside default pytest discovery."""
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.messages import ModelRequest, ModelResponse, ToolCallPart, ToolReturnPart, TextPart
from pydantic_ai.usage import UsageLimits
from harness.agentic_mvp.agent import build_agent
from harness.agentic_mvp.context import project

def main():
    called=[]
    def weak(messages, info):
        called.append('weak')
        return ModelResponse(parts=[ToolCallPart('echo', {'value':'alpha'}, tool_call_id='call_a')])
    def strong(messages, info):
        called.append('strong')
        returns=[p for m in messages if isinstance(m,ModelRequest) for p in m.parts if isinstance(p,ToolReturnPart)]
        assert len(returns)==1 and returns[0].tool_call_id=='call_a' and returns[0].content=='result-alpha'
        return ModelResponse(parts=[TextPart('confirmed')])
    agent=build_agent(FunctionModel(weak,model_name='weak'),FunctionModel(strong,model_name='strong'))
    executions=[]
    @agent.tool_plain
    def echo(value: str) -> str:
        executions.append(value)
        return 'result-'+value
    result=agent.run_sync('synthetic',usage_limits=UsageLimits(request_limit=2))
    assert result.output=='confirmed' and called==['weak','strong'] and executions==['alpha'],(called,executions)
    original=[ModelRequest(parts=[ToolReturnPart('echo',f'payload-{i}',tool_call_id=f'call_{i}')]) for i in range(12)]
    masked=project(original,keep=3)
    assert original[1].parts[0].content=='payload-1'
    assert 'omitted' in masked[1].parts[0].content
    assert masked[0].parts[0].content=='payload-0'
    assert masked[-1].parts[0].content=='payload-11'
    assert [m.parts[0].tool_call_id for m in original]==[m.parts[0].tool_call_id for m in masked]
    print('ARL_AGENTIC_HANDOFF_AND_CONTEXT_PASS')

if __name__=='__main__':
    main()
