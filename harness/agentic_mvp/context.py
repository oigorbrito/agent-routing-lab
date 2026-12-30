"""Request-only observation masking, inspired by LastNObservations."""
from dataclasses import replace
from pydantic_ai import ModelRequestContext
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.messages import ModelRequest, ToolReturnPart

def project(messages, keep=8):
    if keep < 1:
        raise ValueError("keep must be positive")
    slots = [(i,j) for i,m in enumerate(messages) if isinstance(m, ModelRequest)
             for j,p in enumerate(m.parts) if isinstance(p, ToolReturnPart) and isinstance(p.content,str)]
    omit = set(slots[1:-keep])
    return [replace(m, parts=[replace(p, content=f"Old environment output: ({len(p.content.splitlines())} lines omitted)")
                              if (i,j) in omit else p for j,p in enumerate(m.parts)])
            if isinstance(m,ModelRequest) else m for i,m in enumerate(messages)]

class ObservationMasking(AbstractCapability):
    async def before_model_request(self, ctx, request_context: ModelRequestContext):
        request_context.messages = project(request_context.messages)
        return request_context
