# 会话管理

用 list 核对自己的身份和完整名称，workers 查看直属 Worker。以下示例互相独立。改名、分叉和操作脚本不需要复制原生文件。

## 保留身份或复制历史

```sh
python3 scripts/peers.py rename @me 项目负责人
python3 scripts/peers.py rename 校对 数据复核
python3 scripts/peers.py fork-self 备选方向
python3 scripts/peers.py fork-self 深入复核 --as-worker  # KoKoRo 本体专用，继承已完成上下文，使用 Astra，不复制记忆库
python3 scripts/peers.py fork-worker 校对 第二组 --turn TURN_ID
```

改名保留 SID、原生线程、队列和归属。分叉创建新会话，默认到最近已完成的轮次，也可指定已完成的原生 turn ID。当前轮尚未结束的内容不会复制。首轮尚无分叉点时，先完成本轮。分叉不会自动派工。Worker 分叉后仍归原负责人，新的会话不自动加入原群。不要把私有历史转交无关人员。

## 调度和模型

```sh
python3 scripts/peers.py pause 校对
python3 scripts/peers.py models
python3 scripts/peers.py set-model 校对 gpt-6-luna --effort xhigh
python3 scripts/peers.py set-effort 校对 high
python3 scripts/peers.py set-model 校对 gpt-6.3-astra --effort high
python3 scripts/peers.py set-effort @me high
python3 scripts/peers.py resume 校对
```

用 `set-effort 名称 档位` 单独调档。KoKoRo 本体也能用 `@me` 调自己。只影响下一次及以后的队列任务和重新加载的线程，不打断当前轮，不改记忆助手。先用 models 核对可用档位，context 的 next_effort 可核对下次设置。还没有指定模型的 Worker 先用 set-model。按任务难度和实际表现选择即可。

set-model 只改直属 Worker 的派工模型，同一个 Worker 会沿用原生线程和对话。设置会保留，临时切换后需要时再切回。pause 暂停后续队列投递，保留待办，让在途任务继续，手动终端仍可用。解除关系或删除负责人时，清除派工暂停和模型指定，取消原负责人排队的压缩，保留普通委托和 Worker 自己的压缩。resume 允许继续派发。两者都不会重新加载技能。模型名和强度以 models 返回为准，省略强度采用模型默认值。从该 Worker 下一次队列任务生效，不改全局配置。

## 阅读和压缩

```sh
python3 scripts/peers.py context
python3 scripts/peers.py context 校对
python3 scripts/peers.py compact 校对
```

默认查看或压缩自己。context 返回最近一次归档的上下文用量和窗口，usage 为累计消耗，缺少采样时为 null。compact 按队列顺序执行原生压缩，可能丢失细节，先保存关键决定。保留返回的 id，用 status 查看结果。同一会话已在排队或压缩时复用原请求。
