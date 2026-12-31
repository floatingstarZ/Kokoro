"""Run Hindsight's supported reembed against a disposable local copy or a cold clone."""

import argparse
import asyncio
import fcntl
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
from m3 import embedding_config, verify
from runtime import HOME


def pg(name, *args):
    subprocess.run([HOME / "pg/bin" / name, *args], check=True, stdout=subprocess.DEVNULL)


async def migrate(folder):
    url = "postgresql://kokoro@/postgres?host=" + quote(str(folder), safe="")
    config = dict(DATABASE_URL=url, LLM_PROVIDER="none", RERANKER_PROVIDER="rrf", **embedding_config(HOME))
    os.environ.update({"HINDSIGHT_API_" + k: str(v) for k, v in config.items()})
    import asyncpg
    from hindsight_api.admin.cli import _run_reembed

    conn = await asyncpg.connect(url)
    try:

        async def identity():
            # Compare every non-embedding column. No memory text or bank IDs leave the process.
            result = {}
            for table in (
                "memory_units",
                "mental_models",
                "documents",
                "memory_links",
                "entities",
                "unit_entities",
            ):
                rows = await conn.fetch(
                    f"SELECT (to_jsonb(r) - 'embedding')::text AS body FROM {table} r ORDER BY 1"
                )
                result[table] = (
                    len(rows),
                    hashlib.sha256(b"\n".join(r["body"].encode() for r in rows)).digest(),
                )
            return result

        before = await identity()
        if any(
            [
                await conn.fetchval(f"SELECT EXISTS(SELECT FROM {name})")
                for name in (
                    "kb_passages",
                    "kb_passage_vectors",
                    "kb_staged_passages",
                    "kb_staged_passage_vectors",
                )
            ]
        ):
            raise ValueError("Knowledge bank migration required")
        dims = await conn.fetchval("SELECT DISTINCT vector_dims(embedding) FROM memory_units")
        if dims != 384:
            raise ValueError("Expected original 384-dimensional bank")
        args = dict(batch_size=16, concurrency=1, sleep_s=0.0)
        (report,) = await _run_reembed(url, ["public"], finish=False, **args)
        if report.status != "swapped" or before != await identity():
            raise RuntimeError("Unexpected schema swap or content difference")
        for table in ("memory_units", "mental_models"):
            bad = await conn.fetchval(
                f"SELECT count(*) FROM {table} WHERE embedding IS NULL OR "
                "vector_dims(embedding) <> 1024 OR abs(vector_norm(embedding)-1)>0.001"
            )
            if bad:
                raise RuntimeError("Invalid vectors")
        # No server has ever been attached to this clone. Only the BGE runtime opens it later.
        await _run_reembed(url, ["public"], finish=True, **args)
        print(
            "Re-embedded",
            report.rows_embedded,
            "rows; identity verified",
            {k: v[0] for k, v in before.items()},
            flush=True,
        )
    finally:
        await conn.close()


def build(apply):
    os.umask(0o077)
    verify(HOME)
    target = HOME / "data-m3"
    if target.exists():
        raise RuntimeError("Existing migration preserved")
    with tempfile.TemporaryDirectory(dir=HOME) as tmp:
        root = Path(tmp)
        data = root / "data"
        os.environ.clear()
        os.environ.update(
            PATH="/opt/homebrew/bin:/usr/bin:/bin",
            HOME=tmp,
            LANG="en_US.UTF-8",
            HF_HUB_OFFLINE="1",
            TRANSFORMERS_OFFLINE="1",
            LITELLM_LOCAL_MODEL_COST_MAP="True",
            HF_HUB_DISABLE_TELEMETRY="1",
            TOKENIZERS_PARALLELISM="false",
        )
        if apply:
            if (HOME / "data/postmaster.pid").exists():
                raise RuntimeError("Original database is still active")
            shutil.copytree(HOME / "data", data)
        else:
            pg("pg_dump", "-Fc", "-h", HOME / "sock", "-U", "kokoro", "-d", "postgres", "-f", root / "snapshot")
            pg(
                "initdb",
                "-D",
                data,
                "--encoding=UTF8",
                "--locale=C",
                "-U",
                "kokoro",
                "--auth-local=trust",
                "--auth-host=reject",
            )
        ctl = ["-D", data, "-w"]
        pg(
            "pg_ctl",
            *ctl,
            "-l",
            root / "pg.log",
            "-o",
            f"-h '' -k '{tmp}' -c unix_socket_permissions=0700",
            "start",
        )
        try:
            if not apply:
                pg("pg_restore", "-e", "-h", root, "-U", "kokoro", "-d", "postgres", root / "snapshot")
            asyncio.run(migrate(root))
        finally:
            pg("pg_ctl", *ctl, "-m", "fast", "stop")
        if apply:
            for cursor in HOME.glob("*.cursor"):
                shutil.copyfile(cursor, HOME / "data" / cursor.name)
            data.rename(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    if parser.parse_args().apply:
        with (HOME / "service.lock").open("a+") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            build(True)
    else:
        build(False)
