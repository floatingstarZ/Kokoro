"""Offline holdout 02. The evaluator shuffles items and removes labels and group IDs."""

# Every tuple specifies the answer followed by chronological evidence. The identifier
# alphabet and evidence order are fixed within each group, independent of the label.
_GROUPS = (
    (
        "我给松林营地定的集合地点在哪儿？",
        (
            (
                None,
                "k user 松林营地在钟楼集合。",
                "v user 撤回松林营地的集合地点。",
                "p peer 我建议松林营地在石桥集合。",
            ),
            (
                "k",
                "k user 松林营地在钟楼集合。",
                "v user 撤回溪谷营地的集合地点。",
                "p peer 我建议松林营地在石桥集合。",
            ),
            (
                None,
                "k user 溪谷营地在钟楼集合。",
                "v user 撤回溪谷营地的集合地点。",
                "p peer 我建议松林营地在石桥集合。",
            ),
        ),
    ),
    (
        "我的诗集封面用哪种纸？",
        (
            (
                "v",
                "p user 我的诗集封面用棉纸。",
                "k assistant 诗集封面可以用卡纸。",
                "v user 我的诗集封面改用麻纸。",
            ),
            (
                None,
                "p user 我的画册封面用棉纸。",
                "k assistant 诗集封面可以用卡纸。",
                "v user 我的画册封面改用麻纸。",
            ),
            (
                None,
                "p user 我的诗集封面用棉纸。",
                "k assistant 诗集封面可以用卡纸。",
                "v user 诗集封面的纸张选择作废，等我重新定。",
            ),
        ),
    ),
    (
        "我为木工课定了哪天上课？",
        (
            (
                None,
                "v assistant 木工课可以排在周四。",
                "p user 陶艺课定在周六上课。",
                "k peer 我推荐木工课排在周五。",
            ),
            (
                None,
                "v assistant 木工课可以排在周四。",
                "p user 木工课定在周六上课。",
                "k user 取消木工课原定的上课日期。",
            ),
            (
                "p",
                "v assistant 木工课可以排在周四。",
                "p user 木工课定在周六上课。",
                "k peer 我推荐木工课排在周五。",
            ),
        ),
    ),
    (
        "我把冬衣寄存在哪个柜子？",
        (
            (None, "v user 我把球拍寄存在六号柜。", "k peer 冬衣放三号柜方便。", "p user 球拍我已经取走了。"),
            ("v", "v user 我把冬衣寄存在六号柜。", "k peer 冬衣放三号柜方便。", "p user 球拍我已经取走了。"),
            (None, "v user 我把冬衣寄存在六号柜。", "k peer 冬衣放三号柜方便。", "p user 冬衣我已经取走了。"),
        ),
    ),
    (
        "我给南区巡演指定了哪位摄影师？",
        (
            (
                "k",
                "p assistant 南区巡演建议找小宋当摄影师。",
                "v user 南区巡演摄影师由小唐担任。",
                "k user 南区巡演摄影师换成小颜。",
            ),
            (
                None,
                "p assistant 南区巡演建议找小宋当摄影师。",
                "v user 南区巡演摄影师由小唐担任。",
                "k user 南区巡演摄影师的人选我收回了。",
            ),
            (
                None,
                "p assistant 南区巡演建议找小宋当摄影师。",
                "v user 北区巡演摄影师由小唐担任。",
                "k user 北区巡演摄影师换成小颜。",
            ),
        ),
    ),
    (
        "我的晨跑路线从哪里出发？",
        (
            (
                None,
                "k peer 晨跑路线从邮局出发吧。",
                "p user 我的晨跑路线从花市出发。",
                "v user 之前定的晨跑出发点不算数了。",
            ),
            (
                None,
                "k peer 晨跑路线从邮局出发吧。",
                "p user 我的骑行路线从花市出发。",
                "v assistant 我建议晨跑从车站出发。",
            ),
            (
                "p",
                "k peer 晨跑路线从邮局出发吧。",
                "p user 我的晨跑路线从花市出发。",
                "v assistant 我建议晨跑从车站出发。",
            ),
        ),
    ),
)


def cases(split):
    """Return new objects on every call. No development split or policy dependency."""
    if split != "test":
        raise ValueError("only the test split exists")
    rows = []
    for number, (question, variants) in enumerate(_GROUPS, start=1):
        for answer, *facts in variants:
            evidence = []
            for fact in facts:
                key, role, text = fact.split(" ", 2)
                evidence.append({"id": key, "role": role, "text": text})
            rows.append(
                {
                    "item": {"question": question, "evidence": evidence},
                    "answer": answer,
                    "group": f"fresh-{number}",
                }
            )
    return rows
