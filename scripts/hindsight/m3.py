"""Local BGE-M3 assets (Xenova/bge-m3, pinned ONNX export) and Hindsight configuration."""

import hashlib
from pathlib import Path

REVISION = "4de13258303883538bd53b696b452bf8099f0858"
FILES = {
    "config.json": "734a79bf12d388c1467a4e3ab625f45de7f6906cffcfb93a1eca1787504bed95",
    "tokenizer.json": "6710678b12670bc442b99edc952c4d996ae309a7020c1fa0096dd245c2faf790",
    "onnx/model_quantized.onnx": "0826f8c1ab9edf1801db86c61919d4d108e8bfc0b809ec823ad366882ff0b77d",
}


def verify(home):
    for name, expected in FILES.items():
        with (home / "bge-m3" / Path(name).name).open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != expected:
                raise ValueError(f"BGE-M3 checksum mismatch: {name}")


def embedding_config(home):
    path = home / "bge-m3"
    return dict(
        EMBEDDINGS_PROVIDER="onnx",
        EMBEDDINGS_ONNX_MODEL_ID="BAAI/bge-m3",
        EMBEDDINGS_ONNX_MODEL_PATH=path / "model_quantized.onnx",
        EMBEDDINGS_ONNX_TOKENIZER_NAME_OR_PATH=path,
        EMBEDDINGS_ONNX_DIMENSIONS=1024,
        EMBEDDINGS_ONNX_POOLING="cls",
        EMBEDDINGS_ONNX_NORMALIZE="true",
        EMBEDDINGS_ONNX_MAX_TOKENS=512,
        EMBEDDINGS_ONNX_BATCH_SIZE=8,
        EMBEDDINGS_ONNX_QUERY_PREFIX="",
        EMBEDDINGS_ONNX_PASSAGE_PREFIX="",
    )
