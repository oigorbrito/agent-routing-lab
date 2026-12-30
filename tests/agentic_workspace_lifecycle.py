"""Real VM cleanup on success, failure and cancellation."""
import asyncio
from anyio import CancelScope
from pydantic_ai.workspaces import WorkspaceUnavailableError
from pydantic_ai_harness.boxlite_sandbox import BoxLiteSandbox
from harness.agentic_mvp.workspace_lifecycle import owned_workspace

async def assert_deleted(ref):
    assert ref is not None
    try:
        await BoxLiteSandbox().backend(ref).run(['true'])
    except WorkspaceUnavailableError:
        return
    raise AssertionError('Owned workspace survived cleanup')

async def main():
    for mode in ('success','failure','cancel'):
        ref=None
        with CancelScope() as scope:
            try:
                async with owned_workspace() as backend:
                    assert (await backend.run(['true'])).exit_code==0
                    ref=backend.ref
                    if mode=='failure':
                        raise RuntimeError('injected failure')
                    if mode=='cancel':
                        scope.cancel()
                        await asyncio.sleep(0)
            except RuntimeError as exc:
                assert mode=='failure' and str(exc)=='injected failure'
        if mode=='cancel':
            assert scope.cancelled_caught
        await assert_deleted(ref)
    print('ARL_WORKSPACE_LIFECYCLE_PASS')

if __name__=='__main__':
    asyncio.run(main())
