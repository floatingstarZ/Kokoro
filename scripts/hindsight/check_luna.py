"""Exercise Luna as Hindsight's memory model only on a fresh synthetic test bank."""

import asyncio
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from runtime import HOME, engine_config, isolate, memory_llm
from m3 import verify


async def check():
    from hindsight_api.engine.memory_engine import MemoryEngine
    from hindsight_api.engine.response_models import Budget
    from hindsight_api.models import RequestContext

    engine = MemoryEngine()
    await engine.initialize()
    try:
        bank = "synthetic-city"
        ctx = RequestContext()
        await engine.retain_batch_async(
            bank,
            [
                {
                    "document_id": "synthetic-1",
                    "content": "Mira lived in London until 2022. In 2023 she moved to Paris. She still lives in Paris.",
                }
            ],
            request_context=ctx,
        )
        await engine.run_consolidation(bank, request_context=ctx)
        question = "Where does Mira live now?"
        facts = await engine.recall_async(
            bank, question, budget=Budget.MID, max_tokens=4096, request_context=ctx
        )
        answer = await engine.reflect_async(
            bank, question, budget=Budget.LOW, max_tokens=800, request_context=ctx
        )
        if not any("Paris" in fact.text for fact in facts.results) or "Paris" not in answer.text:
            raise RuntimeError("Synthetic city did not survive recall and reflection")
        print("Synthetic city verified. Recall hits:", len(facts.results), flush=True)
    finally:
        await engine.close()


def main(probe=check, model="luna", local_model=None):
    os.umask(0o077)
    verify(HOME)
    with tempfile.TemporaryDirectory(dir=HOME) as folder:
        root = Path(folder)
        codex = isolate(model, root)
        with memory_llm(codex, local_model=local_model, isolated=bool(local_model)) as (_, config):
            os.environ.update(engine_config(root, True, config))

            def pg(cmd, *args, output=subprocess.DEVNULL):
                subprocess.run([HOME / "pg/bin" / cmd, *args], check=True, stdout=output)

            pg(
                "initdb",
                "-D",
                root / "data",
                "--encoding=UTF8",
                "--locale=C",
                "-U",
                "kokoro",
                "--auth-local=trust",
                "--auth-host=reject",
            )
            args = ["-D", root / "data", "-w"]
            pg(
                "pg_ctl",
                *args,
                "-l",
                root / "pg.log",
                "-o",
                f"-h '' -k '{root}' -c unix_socket_permissions=0700",
                "start",
            )
            try:
                asyncio.run(probe())
            finally:
                try:
                    pg(
                        "psql",
                        "-X",
                        "-h",
                        root,
                        "-U",
                        "kokoro",
                        "-d",
                        "postgres",
                        "-Atc",
                        "SELECT operation, provider, model, status, count(*) FROM llm_requests GROUP BY 1,2,3,4",
                        output=None,
                    )
                finally:
                    pg("pg_ctl", *args, "-m", "fast", "stop")


if __name__ == "__main__":
    main()
