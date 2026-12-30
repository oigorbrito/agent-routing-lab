"""Own only fresh BoxLite backends created during this agent's lifetime."""
from dataclasses import dataclass, field
from anyio import CancelScope
from pydantic_ai import Agent
from pydantic_ai_harness.boxlite_sandbox import BoxLiteSandbox

@dataclass(kw_only=True)
class OwnedSandbox(BoxLiteSandbox):
    owned: list = field(default_factory=list,init=False,repr=False)

    def get_workspace(self,ctx,*,ref):
        backend=super().get_workspace(ctx,ref=ref)
        if ref is None and backend is not None:
            self.owned.append(backend)
        return backend

    async def cleanup(self):
        with CancelScope(shield=True):
            for backend in list(self.owned):
                if backend.ref is not None:
                    await self.destroy(backend.ref)
                self.owned.remove(backend)

class ManagedAgent(Agent):
    def __init__(self,*args,owned_sandbox,**kwargs):
        super().__init__(*args,**kwargs)
        self.owned_sandbox=owned_sandbox
        self._arl_depth=0

    async def __aenter__(self):
        await super().__aenter__()
        self._arl_depth+=1
        return self

    async def __aexit__(self,*args):
        try:
            return await super().__aexit__(*args)
        finally:
            self._arl_depth-=1
            if self._arl_depth==0:
                await self.owned_sandbox.cleanup()
