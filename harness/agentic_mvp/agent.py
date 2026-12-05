"""Native capability composition. No provider calls or tools at import time."""
from pydantic_ai import Agent
from pydantic_ai.capabilities import SelectModel
from .context import ObservationMasking

def build_agent(weak, strong, *, capabilities=(), escalate_at=2):
    """Synthetic baseline policy, not a trained agentic router."""
    if escalate_at < 2:
        raise ValueError("escalate_at must be >= 2")
    def select(ctx):
        if ctx.usage.unmeasured_requests:
            raise RuntimeError("Unknown inference usage; refusing another request")
        return weak if ctx.run_step < escalate_at else strong
    return Agent(weak, capabilities=[*capabilities, ObservationMasking(), SelectModel(select)])

def build_isolated_agent(weak, strong, *, image):
    """Composition only; live isolation and budget gate are not yet validated."""
    from pydantic_ai_harness import FileSystem, Shell
    from pydantic_ai_harness.boxlite_sandbox import BoxLiteSandbox
    return build_agent(weak, strong, capabilities=[
        BoxLiteSandbox(image=image, allow_internet_access=False),
        FileSystem(tools=['read_file','write_file','edit_file','search_files','list_directory']),
        Shell(tools=['run_command']),
    ])
