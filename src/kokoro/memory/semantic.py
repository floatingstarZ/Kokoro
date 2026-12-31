"""Optional local MemBukkit search. No model downloads or remote requests at query time."""

import hashlib
import sqlite3
from pathlib import Path

REVISION = "ea104dacec62c0de699686887e3f920caeb4f3e3"
HASHES = {
    "model_quantized.onnx": "6c9c6101a956d62dfb5e7190c538226c0c5bb9cb27b651234b6df063ee7dbfe4",
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
}


class LocalEncoder:
    """MemBukkit Encoder interface. Cache only vectors in the current owner's store."""

    def __init__(self, cache, weights):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.np = np
        weights = Path(weights)
        for file, expected in HASHES.items():
            if hashlib.sha256((weights / file).read_bytes()).hexdigest() != expected:
                raise ValueError("Unexpected local encoder weights")
        self.tokenizer = Tokenizer.from_file(str(weights / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=512)
        cfg = ort.SessionOptions()
        cfg.intra_op_num_threads = 3
        cfg.inter_op_num_threads = 1
        cfg.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.session = ort.InferenceSession(
            str(weights / "model_quantized.onnx"), cfg, providers=["CPUExecutionProvider"]
        )
        if Path(cache).is_symlink() or Path(cache).parent.is_symlink():
            raise ValueError("invalid vector index path")
        self.db = sqlite3.connect(cache, timeout=0.2)
        self.db.execute("CREATE TABLE IF NOT EXISTS vectors(key TEXT PRIMARY KEY, data BLOB)")

    def _one(self, text):
        key = hashlib.sha256((REVISION + "\0" + text).encode()).hexdigest()
        row = self.db.execute("SELECT data FROM vectors WHERE key=?", (key,)).fetchone()
        if row:
            return self.np.frombuffer(row[0], dtype=self.np.float32)
        t = self.tokenizer.encode(text)
        feed = {
            k: self.np.asarray([v], dtype=self.np.int64)
            for k, v in (
                ("input_ids", t.ids),
                ("attention_mask", t.attention_mask),
                ("token_type_ids", t.type_ids),
            )
        }
        v = self.session.run(None, feed)[0][0, 0]
        v = v / max(1e-12, self.np.linalg.norm(v))
        self.db.execute(
            "INSERT OR IGNORE INTO vectors VALUES(?,?)", (key, v.astype(self.np.float32).tobytes())
        )
        return v

    def encode(self, texts, normalize=True, show_progress=False):
        with self.db:
            if isinstance(texts, str):
                return self._one("Represent this sentence for searching relevant passages: " + texts)
            return self.np.stack([self._one(x) for x in texts])

    def close(self):
        self.db.close()


def search(encoder, records, query, limit):
    """Use MemBukkit's pre-normalized ingestion and search, bypassing hosted distillation.
    Keep dates outside the engine to retain relevance order instead of presentation time.
    """
    from membukkit.config import PromptConfig, RetrievalConfig
    from membukkit.pipeline import MemorySystem

    if not records:
        return []
    params = RetrievalConfig(select="none", union=False, bucket_mode="flat", candidate_pool=max(50, limit))
    memory = MemorySystem(encoder, None, None, params, PromptConfig())
    memory.ingest_facts([dict(text=r.text, source_ref=str(r.id), fact_id=str(r.id)) for r in records])
    return [int(x.source_ref) for x in memory.search(query, top_k=limit).hits]
