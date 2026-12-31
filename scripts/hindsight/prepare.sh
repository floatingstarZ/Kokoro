#!/bin/sh
# Bootstrap an independent runtime from the verified local benchmark installation.
set -eu
umask 077
cd "$(dirname "$0")/../.."
out="$PWD/.kokoro/hindsight"
lab="$PWD/.kokoro/benchmarks"
src="$lab/codex-lab/hindsight"
models="$HOME/.ollama/models"
test -f .kokoro/id
command -v ollama >/dev/null
command -v python3.12 >/dev/null
test -d "$src/slim/lib/python3.12/site-packages/hindsight_api_slim-1.4.1.dist-info"
test -f "$models/manifests/registry.ollama.ai/library/qwen2.5vl/7b"
test -x "$src/trial1/home/.pg0/installation/18.7.0/bin/initdb"
test -f "$lab/lab/assets/mini-lm/onnx/model_quantized.onnx"
if [ -e "$out" ]; then echo "Existing runtime preserved" >&2; exit 1; fi
mkdir -m 700 "$out"
mkdir "$out/home" "$out/model" "$out/sock"
python3.12 -m venv --without-pip "$out/env"
cp -cR "$src/slim/lib/python3.12/site-packages/." "$out/env/lib/python3.12/site-packages/"
cp -cR "$src/trial1/home/.pg0/installation/18.7.0" "$out/pg"
cp -cR "$models" "$out/models"
cp -c "$lab/lab/assets/mini-lm/onnx/model_quantized.onnx" "$out/model/mini.onnx"
cp "$lab/lab/assets/mini-lm/tokenizer.json" "$out/model/"
echo '{"model_type":"bert"}' >"$out/model/config.json"
"$out/pg/bin/initdb" -D "$out/data" --encoding=UTF8 --locale=C -U kokoro --auth-local=trust --auth-host=reject
