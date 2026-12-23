## 有限返工

用户直接发起且希望负责人根据复核结果连续派工时，发起方在首轮用下列命令授权一次。先用 list 确认负责人的直属 Worker。保留返回的 id，重试复用原键、团队和额度。

```sh
python3 scripts/peers.py rework-start 负责人 '先复核，拒绝则派修再复验，通过即停止' --team 修复 复核 --limit 4 --key check-731
python3 scripts/peers.py rework-status ID
```

负责人收到带返工提示的委托或回信后，用 `rework-status` 核对授权与剩余次数。用提示首行当轮的 decision 值替换 DECISION，每轮只选下一步，派出后结束本轮。

```sh
python3 scripts/peers.py rework-send DECISION 复核 '检查结果并给出结论'
python3 scripts/peers.py rework-send DECISION 修复 '按复核指出的问题修复'
python3 scripts/peers.py rework-stop ID
```

Worker 直接在最终答复中给结果。每次派工含初审消耗一次额度（上限 1–8），同一决定重试须保持目标和正文一致。回信自动触发负责人下一轮。通过或无法继续时停止，停止会撤销排队消息并阻止在途结果触发续办。发起方与负责人也可在用户直接轮次按 ID 查停。普通消息仍用 send，无法补开返工。

Goal 的巡检员通过 `patrol_sid` 关联决策分身，独立于 Worker。收到巡检触发时用 `read`、`status` 检查对应团队，用最终答复的首行标记报告结果。`【正常】` 留在本会话，`【建议】`、`【已修复】` 和 `【异常】` 自动送达分身，无需另行 send 或 reply。

## 独立异步实验空间

仅限 lab start 启用的实验。负责人创建 Worker 后可授权旁观，观察者按需查看，取消授权立即停止后续读取。

```sh
python3 scripts/peers.py observe Servant Steward
python3 scripts/peers.py watch Servant --limit 10
python3 scripts/peers.py observe Servant Steward --off
```

负责人只用 send 加 --worker --return-result 委派。Worker 不入群、不设心跳、不主动联系他人，直接给出最终答复。旁观只显示该负责人与 Worker 的委托、状态、最终结果和回信。其他角色通过群聊沟通。read 只读自己，status 只查本人参与的消息。此范围适用于同伴接口，文件系统仍共享。
