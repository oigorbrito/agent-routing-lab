"""Native capability composition. No provider calls or tools at import time."""
from pydantic_ai import Agent
from pydantic_ai.capabilities import SelectModel
from .context import ObservationMasking
from .policy import TrajectoryPolicy

def build_agent(weak, strong, *, capabilities=(), escalate_at=2, policy=None, agent_factory=Agent):
    """Compose runtime with baseline or explicit trajectory policy."""
    if escalate_at < 2:
        raise ValueError("escalate_at must be >= 2")
    def select(ctx):
        if policy is not None:
            return policy.select(ctx, weak, strong)
        if ctx.usage.unmeasured_requests:
            raise RuntimeError("Unknown inference usage; refusing another request")
        return weak if ctx.run_step < escalate_at else strong
    return agent_factory(weak, capabilities=[*capabilities, ObservationMasking(), SelectModel(select)])

def build_isolated_agent(weak, strong, *, image, policy=None, managed=False):
    """Native tools and isolated workspace; optional CLI-owned lifetime."""
    from pydantic_ai_harness import FileSystem, Shell
    from pydantic_ai_harness.boxlite_sandbox import BoxLiteSandbox
    sandbox=BoxLiteSandbox(image=image, allow_internet_access=False)
    factory=Agent
    if managed:
        from .managed_agent import OwnedSandbox, ManagedAgent
        sandbox=OwnedSandbox(image=image, allow_internet_access=False)
        def factory(*args, **kwargs):
            return ManagedAgent(*args, owned_sandbox=sandbox, **kwargs)
    return build_agent(weak, strong, policy=policy, agent_factory=factory, capabilities=[
        sandbox,
        FileSystem(tools=['read_file','write_file','edit_file','search_files','list_directory']),
        Shell(tools=['run_command']),
    ])
