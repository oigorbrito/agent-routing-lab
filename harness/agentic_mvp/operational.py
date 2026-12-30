"""Offline operational entry point for native Pax; no provider access."""
import json
from pathlib import Path
from pydantic_ai.models.function import FunctionModel, DeltaToolCall
from pydantic_ai.messages import ModelRequest, ToolReturnPart
from .agent import build_isolated_agent
from .policy import TrajectoryPolicy

def build_from_config(config, *, managed=False):
    if not isinstance(config,dict) or set(config)!={'mode','image','max_weak_steps'}:
        raise ValueError('Expected mode, image and max_weak_steps only')
    if config['mode']!='offline':
        raise ValueError('Real provider execution is not authorized')
    if config['image']!='python:3.12-slim':
        raise ValueError('Only the tested sandbox image is supported')
    policy=TrajectoryPolicy(config['max_weak_steps'])
    if policy.max_weak_steps>5:
        raise ValueError('Offline probe supports at most five weak steps')
    async def model(messages,info):
        # The latest user request starts a fresh deterministic probe.
        from pydantic_ai.messages import UserPromptPart
        start=max((i for i,m in enumerate(messages) if isinstance(m,ModelRequest)
                   and any(isinstance(p,UserPromptPart) for p in m.parts)),default=0)
        from hashlib import sha256
        turn=sha256(str(messages[start].run_id).encode()).hexdigest()[:16]
        write_id=f'arl_write_{turn}'
        read_id=f'arl_read_{turn}'
        returns={p.tool_call_id:p.content for m in messages[start:] if isinstance(m,ModelRequest)
                 for p in m.parts if isinstance(p,ToolReturnPart)}
        if write_id not in returns:
            yield {0:DeltaToolCall(name='write_file',json_args='{"path":"arl-probe.txt","content":"ARL_OPERATIONAL_OK"}',tool_call_id=write_id)}
        elif read_id not in returns:
            yield {0:DeltaToolCall(name='run_command',json_args='{"command":"cat arl-probe.txt"}',tool_call_id=read_id)}
        elif 'ARL_OPERATIONAL_OK' in str(returns[read_id]):
            yield 'ARL_OPERATIONAL_PASS'
        else:
            raise RuntimeError('Workspace verification failed')
    return build_isolated_agent(FunctionModel(stream_function=model,model_name='offline-weak'),
        FunctionModel(stream_function=model,model_name='offline-strong'),image=config['image'],policy=policy,managed=managed)

def load_agent(path, *, managed=False):
    return build_from_config(json.loads(Path(path).read_text(encoding='utf-8')),managed=managed)
