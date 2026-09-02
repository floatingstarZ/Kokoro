"""Content-addressed immutable artifact storage, migrated from HAI 041."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Iterable


@dataclass(frozen=True, slots=True)
class ArtifactRef:
    digest: str
    size_bytes: int
    media_type: str = "application/octet-stream"
    logical_name: str | None = None

    def __post_init__(self) -> None:
        hexadecimal = self.digest.removeprefix("sha256:")
        if not self.digest.startswith("sha256:") or len(hexadecimal) != 64:
            raise ValueError("digest must be sha256:<64 lowercase hex characters>")
        if hexadecimal.lower() != hexadecimal or any(ch not in "0123456789abcdef" for ch in hexadecimal):
            raise ValueError("invalid sha256 digest")
        if self.size_bytes < 0 or not self.media_type:
            raise ValueError("invalid artifact metadata")
        if self.logical_name is not None:
            normalized = self.logical_name.replace("\\", "/")
            path = PurePosixPath(normalized)
            if not normalized or path.is_absolute() or ".." in path.parts:
                raise ValueError("logical_name must be a safe relative path")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "ArtifactRef":
        return cls(str(value["digest"]), int(value["size_bytes"]), str(value.get("media_type") or "application/octet-stream"), value.get("logical_name"))


class ArtifactIntegrityError(RuntimeError):
    pass


class ArtifactStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.blobs = self.root / "blobs" / "sha256"
        self.index = self.root / "index.jsonl"
        self.blobs.mkdir(parents=True, exist_ok=True)

    def path_for(self, ref: ArtifactRef) -> Path:
        hexadecimal = ref.digest.removeprefix("sha256:")
        return self.blobs / hexadecimal[:2] / hexadecimal[2:]

    def put_bytes(self, data: bytes, *, media_type: str = "application/octet-stream", logical_name: str | None = None) -> ArtifactRef:
        hexadecimal = hashlib.sha256(data).hexdigest()
        ref = ArtifactRef(f"sha256:{hexadecimal}", len(data), media_type, logical_name)
        destination = self.path_for(ref)
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            if destination.read_bytes() != data:
                raise ArtifactIntegrityError(f"corrupt blob: {ref.digest}")
        else:
            descriptor, temporary_name = tempfile.mkstemp(prefix=".artifact-", dir=destination.parent)
            try:
                with os.fdopen(descriptor, "wb") as handle:
                    handle.write(data)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temporary_name, destination)
            finally:
                Path(temporary_name).unlink(missing_ok=True)
        self.index.parent.mkdir(parents=True, exist_ok=True)
        with self.index.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(ref.to_dict(), sort_keys=True) + "\n")
        return ref

    def put_text(self, text: str, *, media_type: str = "text/plain; charset=utf-8", logical_name: str | None = None) -> ArtifactRef:
        return self.put_bytes(text.encode(), media_type=media_type, logical_name=logical_name)

    def put_json(self, value: Any, *, logical_name: str | None = None) -> ArtifactRef:
        data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        return self.put_bytes(data, media_type="application/json", logical_name=logical_name)

    def read_bytes(self, ref: ArtifactRef, *, verify: bool = True) -> bytes:
        data = self.path_for(ref).read_bytes()
        if verify:
            actual = "sha256:" + hashlib.sha256(data).hexdigest()
            if actual != ref.digest or len(data) != ref.size_bytes:
                raise ArtifactIntegrityError(f"integrity mismatch for {ref.digest}")
        return data

    def read_text(self, ref: ArtifactRef, *, verify: bool = True) -> str:
        return self.read_bytes(ref, verify=verify).decode()


def verify_artifact_refs(store: ArtifactStore, values: Iterable[ArtifactRef | dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    for value in values:
        try:
            ref = value if isinstance(value, ArtifactRef) else ArtifactRef.from_dict(value)
            store.read_bytes(ref)
        except Exception as exc:  # report all damaged refs
            digest = value.digest if isinstance(value, ArtifactRef) else value.get("digest", "<missing>")
            errors.append(f"{digest}: {type(exc).__name__}: {exc}")
    return errors
