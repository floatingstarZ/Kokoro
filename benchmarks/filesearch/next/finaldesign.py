"""Render the one permitted final design from the pre-K rule. Never execute an experiment."""
from ledger2 import *
from choose import select,dev
from pathlib import Path
N=Path(__file__).resolve().parent
BASE={'W2':'wide2:fixed','FlexF':'flexfixed:active','Flex':'flex:active'}
CONDITIONAL={'Flex':{},'Ask':{'Ask':'catalogue:seek','Index':'catalogue:program'},
             'Auto':{'Auto':'compiled:auto','AutoF':'fixedroute:fixed'}}
def arms(primary):
    return dict(BASE,**CONDITIONAL[primary])
def flags(primary):
    return ' '.join(a+'='+m for a,m in arms(primary).items())
def body(p):
    option=p['primary']
    chosen='候选通过双阶段门槛' if p['passed'] else '没有候选通过双阶段门槛。本次只做失败可见的挑战者验证，不据此宣告升级'
    line=flags(option)
    inputs=read(V/'proof/choice.json')
    text=f"""# 第二轮预留题 Y528 的唯一主比较

{chosen}。主比较固定为 {option} 减 W2 的五核心等权分差。所有模型调用使用研究工作树统一的八路总上限。可用 Weekly 不高于 20% 或未知时禁止新请求，收到停止通知立即在安全边界停。仅在核实恢复后补已冻结程序缺失的调用。

- 选拔由 [CHOICE.md](CHOICE.md) 和 choose.py 确定。开发核心 149 问，K100 每套 20 问。二者都只使用五核心推理 token 选型。选型依据的哈希列在下方。K100 的逐题反馈不能进入任何实现。
- 执行参数为 `{line}`。FlexF 这里复用控制器接口的 active 参数，只选择程序路径，搜索模型调用必须为零。Flex 与 FlexF 共享选路与阅读指令。Auto 若入选则对照相同规则换为固定检索，Ask 若入选则对照相同目录关闭改写。每组都利用完全相同的截止档案与问题。
- Y 样本量 528，五套各 80 问，MEME 六个完整情境 72 问，MAB 14 来源各 4 问。所有 528 问的本地回答先封存，再按固定 AMB 与扩展协议判分。MEME 前测只作后测门控，不把前测当成错误。各项成本按所有 528 问计算，另报核心 400 的口径。题目与分层变更记录见 [PLAN.md](PLAN.md)。
- 主比较分套按历史成簇配对重抽 10,000 次，种子 20261231，使用双侧 95% 分位区间。区间下界大于零才允许声称在此本地对照领先。若去掉单个任务后反转或强固定对照不能复现，明确报告。未通过不得按其他行替代。其他比较、逐套、开关与去掉一组的估计为诊断，无多重比较确证。画像字母分复核不取代主计分。
- 另报告逻辑推理与评审量、模型服务时间第 95 百分位、完整请求去重、获益及退化。结构路由提速只做 [TIMING.md](TIMING.md) 约定的离线等价回放。全批封存后才读异协议 Hindsight 已公开的同题评分。匹配题目不能消除 Reader、检索和 Judge 的差异，不能声称通用超过公开最佳。
- 不在验收集继续筛改策略，任何后验错误分析都归入未来研究。推理确切起止、依赖清单、执行快照、原始帧与独立复核按本机目录保存。

| 封存项 | SHA-256 |
|---|---|
| 开发门槛与输入 | `{digest(inputs)}` |
| K100 全组收据 | `{p['k']}` |
| 选拔决定 | `{digest(p)}` |
| 评估队列 | `{read(V/'panels/y/panel.json')['id']}` |
| 离线速度对照 | `{digest(read(V/'proof/timing-plan.json'))}` |
"""
    return text
def check(write=False):
    p=read(V/'proof/promotion.json');k=read(V/'studies/K100/done.json')
    assert digest(k)==p['k'] and digest(read(V/'proof/choice.json'))==p['plan']
    assert dev()==p['dev']
    assert all(p[i]==v for i,v in select(p['dev'],p['validation']).items())
    assert set(k['receipts'])==set(p['validation'])
    text=body(p)
    path=N/'FINAL2.md'
    if write:
        assert not (V/'proof/y-once.json').exists()
        if not path.exists():
            with path.open('x') as f:f.write(text)
    if not path.exists() or path.read_text()!=text:raise ValueError('different FINAL2')
    flag=flags(p['primary'])
    if (V/'proof/y-once.json').exists():
        d=read(V/'studies/Y528/lock.json')
        assert d['arms']=={k:v.split(':') for k,v in arms(p['primary']).items()}
        assert filehash(path)==d['code']['next/FINAL2.md']
        assert digest(d)==read(V/'proof/y-once.json')['digest']
    print(flag)
if __name__=='__main__':
    assert __debug__ and sys.argv[1:] in ([],['write'])
    check(sys.argv[1:]==['write'])
