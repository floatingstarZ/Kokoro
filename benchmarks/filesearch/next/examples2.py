"""Post-close illustrations. Reconcile source, actual Reader payloads, search routes and answer changes."""
import re

from attribution import frame
from ledger2 import V, digest, entry, read, save
from life_evidence import source
from preview_cases import candidates
from support import material


def quoted(ctx, address, date, fragment):
    hit = []
    header = None
    for line in ctx['body'].splitlines():
        if re.match(r'^\[S\d+ ',line):
            header = line
        if line.lstrip('*').startswith('@%d '%address):
            hit.append((header,line))
    assert len(hit)==1 and date in hit[0][0] and fragment in hit[0][1]
    return hit[0][1].startswith('*')


def main():
    labels,items = candidates()
    arms = {a:entry('Y528',a) for a in ('W2','Index','Ask')}
    evidence = {}
    cases = []

    def check(s,no,addresses,scores):
        matches = [k for k,v in labels.items() if k.startswith(s+'__') and k.endswith('_q%d'%no)
                   and sorted({i for blocks in v['refs'] for group in blocks for i in group})==addresses]
        assert len(matches)==1
        key = matches[0]
        id_ = items[key]['q']['id'].rsplit('_q',1)[0]
        base = material(s)[id_] if s=='locomo' else source()[id_]
        qa = base['qa'][no]
        assert qa['question'].strip()==items[key]['q']['query'].strip()
        packets = {a:frame(x,key) for a,x in arms.items()}
        assert packets['Ask']['template']==packets['Index']['template']
        assert packets['Ask']['body']!=packets['Index']['body']
        assert [p['calls'] for p in packets.values()]==[0,0,1]
        assert [int(x['rows'][key]['score']) for x in arms.values()]==scores
        for a,p in packets.items():
            assert labels[key]['by'][a]['frame']==p
        ctx = {a:read(x['folder']/'evidence'/(key+'.json')) for a,x in arms.items()}
        answers = {a:x['answers'][key]['answer'] for a,x in arms.items()}
        evidence[key] = dict(frames=packets,source=digest(qa),scores=scores,
                             trace={a:digest(x['trace']) for a,x in ctx.items()})
        return qa,ctx,answers

    qa,ctx,a = check('locomo',57,[403],[1,1,0])
    assert qa['evidence']==['D19:2'] and qa['answer']=='17 August, 2023'
    assert all(quoted(x,403,'2023-08-19','on the 17th') for x in ctx.values())
    ranks = [r[2].index(403)+1 for r in ctx['Ask']['trace']['routes']]
    assert ranks==[2,2,1,1,1,1] and 'August 17' in ctx['Ask']['trace']['routes'][-1][0]
    assert all('August 17' in a[m] for m in ('W2','Index')) and 'September 17' in a['Ask']
    cases.append(dict(title='留出 · LoCoMo conv-48 第 57 问｜找到了 17 日，答错了月份',paragraphs=[
        '问游戏机是何时送出的。三组的 @403 都写着 17 日，所在会话头为 2023-08-19。W2 与 Index 答 8 月 17 日，Ask 答 9 月 17 日。题号按源数据从 0 起算。',
        'Ask 的六路候选中，这行依次排 2、2、1、1、1、1，最后一条改写甚至含有 8 月 17 日。提高该行的召回率无法修复这次错月。可另测把会话日期贴回相对时间所在行，并控制原文预算。']))

    qa,ctx,a = check('life',122,[9641,9702,9707,9711],[1,1,0])
    assert 'motherboard' in qa['answer'].lower()
    for m,x in ctx.items():
        quoted(x,9707,'2025-09-07','motherboard needs to be replaced')
        quoted(x,10182,'2025-09-18','power module')
        assert ('motherboard' in a[m].lower())==(m!='Ask')
        assert 'power module' in a[m].lower()
    assert ctx['Ask']['trace']['routes'][2][2][0]==9707
    cases.append(dict(title='留出 · LifeBench 第 122 问｜两次维修被当成一次',paragraphs=[
        '题目问工程师发现了什么。9 月 7 日的 @9707 是工程师确认主板需更换，9 月 18 日的 @10182 是维修店通知电源模块接触不良。两段在三组都可见。Ask 第一次改写把 @9707 排到第一，最终只报了后一次故障。',
        'W2 与 Index 均区分两次诊断，得到参考分。下一步应核对“谁说的”和“哪一次维修”，不能见到新日期就覆盖前一事件。单次输出无法断定改写造成错误。']))

    qa,ctx,a = check('locomo',55,[669],[1,0,0])
    assert qa['evidence']==['D28:12'] and 'before November 22' in qa['answer']
    quoted(ctx['W2'],669,'2023-11-22','little safe haven')
    for m in ('Index','Ask'):
        assert 669 not in ctx[m]['trace']['ids'] and 670 in ctx[m]['trace']['ids']
    assert min(r[2].index(669)+1 for r in ctx['Ask']['trace']['routes'] if 669 in r[2])==186
    cases.append(dict(title='留出 · LoCoMo conv-44 第 55 问｜候选命中，打包遗漏',paragraphs=[
        '问何时给狗布置室内空间。W2 给了当事人讲床和玩具的 @669。Ask 的最好一路排到第 186，最终只给了附近另一位说话人的回应 @670，Index 也漏了 @669。',
        'W2 得 1，另两组得 0。参考写 11 月 22 日前几天，原话能支持的是截至 22 日已经布置。此例说明展示遗漏，具体日期与判分存在争议，原分保留。']))

    qa,ctx,a = check('life',45,[219,1169,1170,1171,1182,1187,1188],[1,0,1])
    assert 'January 25' in qa['answer']
    for m in ('Ask','Index'):
        assert quoted(ctx[m],1170,'2025-01-25','finally finished')==(m=='Ask')
        quoted(ctx[m],1931,'2025-02-12','last stitch')
        assert 'January 25' in a[m] and 'February 12' in a[m]
    assert 'embroidery group' in a['Ask'] and 'Teacher' in a['Ask']
    cases.append(dict(title='留出 · LifeBench 第 45 问｜补查后得分上升，但原文已经在场',paragraphs=[
        '问木棉花刺绣何时、怎样完成。@1170 说 1 月 25 日完成并分享，@1931 又说 2 月 12 日收针。Index 和 Ask 都看到了七行标注，也都提到了两天。',
        'Ask 给 @1170 加了重点标记，答复中写明 1 月 25 日与老师、群友分享，得 1。Index 主述 2 月收针，得 0。这项胜例不能单独归功于新找到的证据，原文顺序、标记和作答波动都有可能影响结果。']))
    save(V/'proof/rollup/samples.json',dict(cases=cases,evidence=digest(evidence)))
    print('post-close cases checked',len(cases),digest(evidence))


if __name__=='__main__':
    assert __debug__
    main()
