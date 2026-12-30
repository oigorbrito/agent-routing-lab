from pydantic_ai.models.function import FunctionModel
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.exceptions import ModelRetry
from pydantic_ai.usage import UsageLimits
from harness.agentic_mvp.agent import build_agent
from harness.agentic_mvp.policy import TrajectoryPolicy

def scenario(mode):
    calls=[]
    def weak(messages, info):
        calls.append('weak')
        if mode=='simple' or (mode=='progress' and len(calls)==2):
            return ModelResponse(parts=[TextPart('done')])
        return ModelResponse(parts=[ToolCallPart('probe',{},tool_call_id='probe'+str(len(calls)))])
    def strong(messages, info):
        calls.append('strong')
        return ModelResponse(parts=[TextPart('done')])
    agent=build_agent(FunctionModel(weak,model_name='weak'),FunctionModel(strong,model_name='strong'),
                      policy=TrajectoryPolicy(max_weak_steps=3))
    @agent.tool_plain
    def probe() -> str:
        if mode=='retry':
            raise ModelRetry('synthetic validation failure')
        return 'ok'
    result=agent.run_sync('probe',usage_limits=UsageLimits(request_limit=5))
    assert result.output=='done'
    return calls

assert scenario('simple')==['weak']
assert scenario('progress')==['weak','weak']
assert scenario('retry')==['weak','strong']
assert scenario('limit')==['weak','weak','weak','strong']
print('ARL_TRAJECTORY_POLICY_PASS')
