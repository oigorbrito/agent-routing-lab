"""Offline operational entry point for native Pax; no provider access."""
import json
from pathlib import Path
from pydantic_ai.models.function import FunctionModel, DeltaToolCall
from pydantic_ai.messages import ModelRequest, ToolReturnPart
from .agent import build_isolated_agent
from .policy import TrajectoryPolicy

_OFFLINE_KEYS={'mode','image','max_weak_steps'}
_LOCAL_KEYS=_OFFLINE_KEYS|{'base_url','weak_model','strong_model'}
_LOOPBACK_HOSTS=frozenset({'localhost','127.0.0.1','::1'})


def local_models(config, *, client_factory=None):
    """Two OpenAI-compatible models on a loopback server (for example Ollama), no key, no cost.

    Remote providers stay unauthorized: the host must be loopback. The OpenAI SDK
    client is built with max_retries=0, so each model request is a single attempt.
    The model must support tool calling (check `ollama show <model>` or
    scripts/ollama_preflight.py on the textual-cascade branch).
    """
    from urllib.parse import urlparse
    base=config['base_url']
    parsed=urlparse(base) if isinstance(base,str) else None
    if parsed is None or parsed.scheme not in ('http','https') or parsed.hostname not in _LOOPBACK_HOSTS:
        raise ValueError('Local mode requires a loopback base_url (localhost, 127.0.0.1, ::1)')
    if parsed.path not in ('','/') or parsed.query or parsed.fragment or parsed.username or parsed.password:
        raise ValueError('base_url must be scheme://host:port only; /v1 is added here')
    weak,strong=config['weak_model'],config['strong_model']
    if not (isinstance(weak,str) and weak.strip() and isinstance(strong,str) and strong.strip()) or weak==strong:
        raise ValueError('weak_model and strong_model must be two different, non-empty model names')
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.ollama import OllamaProvider
    if client_factory is None:
        from openai import AsyncOpenAI
        def client_factory():
            return AsyncOpenAI(base_url=base.rstrip('/')+'/v1',api_key='ollama-local',max_retries=0)
    provider=OllamaProvider(openai_client=client_factory())
    return OpenAIChatModel(weak,provider=provider),OpenAIChatModel(strong,provider=provider)


def build_from_config(config, *, managed=False):
    if not isinstance(config,dict) or config.get('mode') not in ('offline','local'):
        raise ValueError("mode must be 'offline' or 'local'; remote provider execution is not authorized")
    expected=_OFFLINE_KEYS if config['mode']=='offline' else _LOCAL_KEYS
    if set(config)!=expected:
        raise ValueError(f'Expected exactly these keys for {config["mode"]} mode: {sorted(expected)}')
    if config['image']!='python:3.12-slim':
        raise ValueError('Only the tested sandbox image is supported')
    policy=TrajectoryPolicy(config['max_weak_steps'])
    if policy.max_weak_steps>5:
        raise ValueError('Offline probe supports at most five weak steps')
    if config['mode']=='local':
        weak,strong=local_models(config)
        return build_isolated_agent(weak,strong,image=config['image'],policy=policy,managed=managed)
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
