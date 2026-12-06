"""Pax native editor + session, streamed ARL handoff, no provider or host tools."""
import asyncio
import io
from prompt_toolkit.application import create_app_session
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput
from prompt_toolkit.history import InMemoryHistory
from rich.console import Console
from pydantic_ai_pax import Session
from pydantic_ai_pax.commands import Commands
from pydantic_ai_pax.ui.prompt.live_prompt import LivePrompt
from pydantic_ai_pax.ui.prompt.image_input import ImageInput
from pydantic_ai_pax.ui.prompt.interrupts import Interrupts
from harness.agentic_mvp.pax_demo import agent
from pydantic_ai.messages import ModelRequest, UserPromptPart

async def main():
    output=io.StringIO()
    console=Console(file=output,force_terminal=True,width=80,height=24)
    with create_pipe_input() as pipe, create_app_session(input=pipe,output=DummyOutput()):
        live=LivePrompt(console=console,commands=Commands(),history=InMemoryHistory(),
                        images=ImageInput(),interrupts=Interrupts(),toolbar=lambda:[('','ready')],
                        clock=lambda:0,panel=lambda _:(),full_screen=True)
        async with live.opened():
            pipe.send_text('interactive probe\r')
            prompt=await asyncio.wait_for(live.read(),10)
            assert prompt=='interactive probe'
            session=Session(agent,deps=None)
            result=await asyncio.wait_for(session.prompt(prompt),20)
            assert result.output=='ARL_PAX_HANDOFF_PASS'
            assert any(isinstance(p,UserPromptPart) and p.content==prompt for m in session.messages if isinstance(m,ModelRequest) for p in m.parts)
            assert live.history.get_strings()==[prompt]
            pipe.send_text('\x04')
            try:
                await asyncio.wait_for(live.read(),10)
            except EOFError:
                pass
            else:
                raise AssertionError('EOF not respected')
        assert console.file is output
        assert '\x1b[?1049h' in output.getvalue() and '\x1b[?1049l' in output.getvalue()
    print('ARL_PAX_INTERACTIVE_PASS')

if __name__=='__main__':
    asyncio.run(main())
