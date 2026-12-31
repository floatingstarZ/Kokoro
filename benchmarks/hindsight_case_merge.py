"""Optional later consolidation on a clone. No feedback from the reader or judge."""

import asyncio
import os
import fcntl
import shutil
import time
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hindsight_case import LAB, BANK, configure, pg, save
import psycopg2


async def merge(snapshot):
    from hindsight_api.engine.memory_engine import MemoryEngine
    from hindsight_api.models import RequestContext

    engine = MemoryEngine()
    await engine.initialize()
    try:
        t = time.monotonic()
        stats = await engine.run_consolidation(BANK, request_context=RequestContext())
        db = psycopg2.connect(host=str(LAB), dbname="postgres", user="kokoro")
        try:
            c = db.cursor()
            c.execute(
                "select id::text,text,source_memory_ids::text[] from memory_units where bank_id=%s and fact_type='observation' order by created_at,id",
                (BANK,),
            )
            obs = c.fetchall()
            c.execute(
                "select count(*) from llm_requests where operation='consolidation' and provider='openai-codex' and status='success'"
            )
            result = dict(stats=stats, observations=obs, elapsed=time.monotonic() - t, llm=c.fetchone()[0])
            if snapshot == "merged-final.json":
                c.execute(
                    "select count(*),count(consolidated_at),count(consolidation_failed_at) from memory_units where bank_id=%s and fact_type in ('world','experience')",
                    (BANK,),
                )
                result["coverage"] = c.fetchone()
            save(snapshot, result)
            print(stats, len(obs), flush=True)
        finally:
            db.close()
    finally:
        await engine.close()


if __name__ == "__main__":
    if sys.argv[1:] != ["--run"]:
        sys.exit("Pass --run to consolidate only the isolated copy.")
    os.umask(0o077)
    with (LAB / "lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (LAB / "merged-final.json").exists():
            sys.exit()
        assert (LAB / "tables.json").is_file() and not (LAB / "data/postmaster.pid").exists()
        configure()
        data = LAB / "consolidated"
        if not data.exists():
            shutil.copytree(LAB / "data", data)
        ctl = ["-D", data, "-w"]
        pg(
            "pg_ctl",
            *ctl,
            "-l",
            LAB / "pg.log",
            "-o",
            f"-h '' -k '{LAB}' -c unix_socket_permissions=0700",
            "start",
        )
        try:
            for snapshot in ["merged.json", "merged-final.json"]:
                if not (LAB / snapshot).exists():
                    asyncio.run(merge(snapshot))
        finally:
            pg("pg_ctl", *ctl, "-m", "fast", "stop")
