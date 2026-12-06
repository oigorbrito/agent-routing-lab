"""Exercise configuration boundary and native real workspace session."""
import asyncio
from pydantic_ai_pax import Session
from pydantic_ai_harness.boxlite_sandbox import BoxLiteSandbox
from harness.agentic_mvp.operational import build_from_config

async def main():
    config={'mode':'offline','image':'python:3.12-slim','max_weak_steps':2}
    for bad in [dict(config,mode='live'),dict(config,image='arbitrary'),dict(config,max_weak_steps=0),dict(config,unexpected=True)]:
        try:
            build_from_config(bad)
        except ValueError:
            pass
        else:
            raise AssertionError('Unsafe config accepted')
    session=Session(build_from_config(config),deps=None)
    result=await session.prompt('offline operational probe')
    try:
        assert result.output=='ARL_OPERATIONAL_PASS'
        assert result.workspace.ref.provider=='boxlite'
    finally:
        await BoxLiteSandbox().destroy(result.workspace.ref)
    print('ARL_OPERATIONAL_CONFIG_PASS')

if __name__=='__main__':
    asyncio.run(main())
