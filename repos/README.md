# Research Repository Snapshots

`repos/` contains local shallow or sparse clones used to audit related systems and reproduce the Kokoro research review. The third-party source trees are intentionally excluded from the Kokoro Git repository: they retain their own histories and licenses, and currently occupy more than 1 GB locally.

Clone an entry and check out the recorded commit when an exact snapshot is needed.

| Local name | Upstream | Audited commit |
|---|---|---|
| `ContextAgent` | [openaiotlab/ContextAgent](https://github.com/openaiotlab/ContextAgent) | `f4674bf2a138` |
| `FingerTip-20K` | [tsinghua-fib-lab/FingerTip-20K](https://github.com/tsinghua-fib-lab/FingerTip-20K) | `e73a4dac3bd1` |
| `MapDia` | [FrontierLabs/MapDia](https://github.com/FrontierLabs/MapDia) | `9e8ac4afc335` |
| `PROBE_benchmark` | [fastino-ai/PROBE_benchmark](https://github.com/fastino-ai/PROBE_benchmark) | `01f9041ef613` |
| `Pi-Bench` | [Simplified-Reasoning/Pi-Bench](https://github.com/Simplified-Reasoning/Pi-Bench) | `383910b16987` |
| `ProactBench` | [boson-ai/ProactBench](https://github.com/boson-ai/ProactBench) | `a8b70abf6f4f` |
| `ProactiveAgent` | [thunlp/ProactiveAgent](https://github.com/thunlp/ProactiveAgent) | `3fcf9beebe25` |
| `UniClawBench` | [HKU-MMLab/UniClawBench](https://github.com/HKU-MMLab/UniClawBench) | `a8ac4df6c554` |
| `VibeLifeBench` | [evolvent-ai/VibeLifeBench](https://github.com/evolvent-ai/VibeLifeBench) | `60a042e40537` |
| `VitaBench-2.0` | [meituan-longcat/VitaBench-2.0](https://github.com/meituan-longcat/VitaBench-2.0) | `f60169e89f30` |
| `awesome-proactive-agent` | [LowEntropyAI/awesome-proactive-agent](https://github.com/LowEntropyAI/awesome-proactive-agent) | `6793b8a370e0` |
| `hermes-agent` | [NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent) | `9514d354ca47` |
| `nanobot` | [HKUDS/nanobot](https://github.com/HKUDS/nanobot) | `042f96f6ba82` |
| `openclaw` | [openclaw/openclaw](https://github.com/openclaw/openclaw) | `40fcb8392a12` |
| `realhumaneval` | [clinicalml/realhumaneval](https://github.com/clinicalml/realhumaneval) | `29de154c6300` |

Example:

```bash
git clone --filter=blob:none --depth 1 https://github.com/NousResearch/hermes-agent.git repos/hermes-agent
git -C repos/hermes-agent fetch --depth 1 origin 9514d354ca47
git -C repos/hermes-agent checkout 9514d354ca47
```

The [archived reviews](../docs/archive/README.md) cite these local names and link to this manifest and the upstream sources. A local snapshot is a research aid, not an endorsement or a dependency of the Kokoro runtime.
