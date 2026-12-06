"""Assert native CLI process exits successfully and removes its owned box."""
import asyncio
import os
import subprocess
import sys
import tempfile
from pathlib import Path

async def names():
    # Each snapshot runs in a separate process: BoxLite holds an exclusive runtime lock.
    code = 'import asyncio; from pydantic_ai_harness.boxlite_sandbox import _backend\nasync def main():\n print(sorted(b.id for b in await _backend.runtime().list_info()))\nasyncio.run(main())'
    result=await asyncio.to_thread(subprocess.run,[sys.executable,'-c',code],capture_output=True,text=True,timeout=30,check=True)
    return result.stdout.strip()

async def main():
    before=await names()
    with tempfile.TemporaryDirectory() as tmp:
        config=Path(__file__).resolve().parents[1]/'examples/agentic-offline.json'
        env=dict(os.environ,ARL_AGENTIC_CONFIG=str(config))
        result=await asyncio.to_thread(subprocess.run,[str(Path(sys.executable).with_name('pax')),
            '--database',str(Path(tmp)/'pax.db'),'--agent','harness.agentic_mvp.pax_operational:agent',
            '-p','native operational probe'],env=env,capture_output=True,text=True,timeout=150)
        assert result.returncode==0,(result.stdout,result.stderr)
        assert 'ARL_OPERATIONAL_PASS' in result.stdout,result.stdout
    assert await names()==before,'CLI leaked a workspace'
    print('ARL_MANAGED_CLI_PASS')

if __name__=='__main__':
    asyncio.run(main())
