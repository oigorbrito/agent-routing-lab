"""Explicitly owned offline workspace; never destroy an attached foreign box."""
from contextlib import asynccontextmanager
from anyio import CancelScope
from pydantic_ai_harness.boxlite_sandbox import BoxLiteSandbox, BoxLiteSandboxBackend

@asynccontextmanager
async def owned_workspace(*, image='python:3.12-slim'):
    backend=BoxLiteSandboxBackend(image=image,allow_internet_access=False)
    try:
        yield backend
    finally:
        with CancelScope(shield=True):
            if backend.ref is not None:
                await BoxLiteSandbox().destroy(backend.ref)
