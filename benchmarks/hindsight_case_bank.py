"""Export sanitized tables from the isolated benchmark DB. Requires the writer to have exited."""

import os
import fcntl
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hindsight_case import pg, LAB, BANK, read, save
import psycopg2


def export(c):
    def rows(sql):
        c.execute(sql, (BANK,))
        return c.fetchall()

    c.execute("set time zone 'UTC'")
    if rows("select count(*) from memory_units where bank_id<>%s")[0][0]:
        raise ValueError("Not an isolated bank")
    units = rows(
        "select id::text,document_id,chunk_id,text,fact_type,mentioned_at,occurred_start,occurred_end,vector_dims(embedding),left(embedding::text,120) from memory_units where bank_id=%s order by document_id,mentioned_at,id"
    )
    entities = rows("select id::text,canonical_name from entities where bank_id=%s order by id")
    members = rows(
        "select unit_id::text,entity_id::text from unit_entities u join entities e on e.id=u.entity_id where e.bank_id=%s order by 1,2"
    )
    edges = rows(
        "select from_unit_id::text,to_unit_id::text,link_type,weight from memory_links where bank_id=%s order by 1,2,3"
    )
    chunks = rows("select document_id,chunk_id,length(chunk_text) from chunks where bank_id=%s order by 1,2")
    docs = rows("select id,original_text from documents where bank_id=%s order by 1")
    calls = rows(
        "select operation,scope,provider,model,status,duration_ms,input_tokens,output_tokens from llm_requests where bank_id=%s order by started_at"
    )
    recount = [json.loads(t) for _, t in docs]
    assert len(docs) == 43 and sum(map(len, recount)) == 455
    assert all(
        json.loads(d["content"]) == turns
        for d, turns in zip(read("source.json")["docs"], recount, strict=True)
    )
    save(
        "tables.json",
        dict(units=units, entities=entities, members=members, edges=edges, chunks=chunks, calls=calls),
    )
    print("DB", len(docs), len(chunks), len(units), len(entities), len(members), len(edges))


if __name__ == "__main__":
    os.umask(0o077)
    with (LAB / "lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        ctl = ["-D", LAB / "data", "-w"]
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
            db = psycopg2.connect(host=str(LAB), dbname="postgres", user="kokoro")
            db.set_session(readonly=True)
            try:
                export(db.cursor())
            finally:
                db.close()
        finally:
            pg("pg_ctl", *ctl, "-m", "fast", "stop")
