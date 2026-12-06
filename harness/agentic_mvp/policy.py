"""Conservative trajectory policy, not a trained router or quality estimator."""
from dataclasses import dataclass
from pydantic_ai.messages import ModelRequest, RetryPromptPart

@dataclass(frozen=True)
class TrajectoryPolicy:
    max_weak_steps: int = 3

    def __post_init__(self):
        if type(self.max_weak_steps) is not int or self.max_weak_steps < 1:
            raise ValueError('max_weak_steps must be a positive integer')

    def select(self, ctx, weak, strong):
        if ctx.usage.unmeasured_requests:
            raise RuntimeError('Unknown inference usage; refusing another request')
        if ctx.run_step > 1 and ctx.model is strong:
            return strong
        if ctx.retry > 0 or ctx.run_step > self.max_weak_steps:
            return strong
        if ctx.run_step > 1 and ctx.messages:
            last = ctx.messages[-1]
            if isinstance(last, ModelRequest) and any(isinstance(p, RetryPromptPart) for p in last.parts):
                return strong
        return weak
