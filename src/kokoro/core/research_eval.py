"""Public development fixtures and separate offline evaluation. Pass only item to choosers."""

# Each entry holds one question and three independently graded variants.
# Fields after the label are chronological. The letter identifies evidence, not time.
_DEV = (
    (
        "我的周报用什么格式？",
        (
            ("a", "a user 我的周报用表格。", "b user 撤回月报的格式要求。", "c assistant 我建议周报用清单。"),
            (
                None,
                "a user 我的月报用表格。",
                "b user 撤回月报的格式要求。",
                "c assistant 我建议周报用清单。",
            ),
            (
                None,
                "a user 我的周报用表格。",
                "b user 撤回周报的格式要求。",
                "c assistant 我建议周报用清单。",
            ),
        ),
    ),
    (
        "我的展板选什么底色？",
        (
            (None, "c peer 展板选蓝色吧。", "a user 我的展板选白色。", "b user 取消展板的底色决定。"),
            ("b", "c peer 展板选蓝色吧。", "a user 我的展板选白色。", "b user 我的展板改用黄色。"),
            (None, "c peer 展板选蓝色吧。", "a user 我的海报选白色。", "b user 我的海报改用黄色。"),
        ),
    ),
    (
        "我的读书会定在几点？",
        (
            (
                None,
                "b assistant 读书会定在八点吧。",
                "c user 我的晨会定在七点。",
                "a peer 读书会定在九点吧。",
            ),
            (
                None,
                "b assistant 读书会定在八点吧。",
                "c user 我的读书会定在七点。",
                "a user 撤回读书会的时间安排。",
            ),
            (
                "c",
                "b assistant 读书会定在八点吧。",
                "c user 我的读书会定在七点。",
                "a peer 读书会定在九点吧。",
            ),
        ),
    ),
)

_TEST = (
    (
        "我给西馆订了几把椅子？",
        (
            (
                None,
                "b user 我给西馆订了六把椅子。",
                "c user 我取消了西馆的椅子订单。",
                "a peer 西馆订八把椅子吧。",
            ),
            (
                "b",
                "b user 我给西馆订了六把椅子。",
                "c user 我取消了东馆的椅子订单。",
                "a peer 西馆订八把椅子吧。",
            ),
            (
                None,
                "b user 我给东馆订了六把椅子。",
                "c user 我取消了东馆的椅子订单。",
                "a peer 西馆订八把椅子吧。",
            ),
        ),
    ),
    (
        "我让谁负责校对译稿？",
        (
            (
                "c",
                "a user 我让小杨负责校对译稿。",
                "b assistant 译稿建议交给小石。",
                "c user 我改让小林负责校对译稿。",
            ),
            (
                None,
                "a user 我让小杨负责校对译稿。",
                "b assistant 译稿建议交给小石。",
                "c user 译稿校对人选作废，等我重定。",
            ),
            (
                None,
                "a user 我让小杨负责校对原稿。",
                "b assistant 译稿建议交给小石。",
                "c user 我改让小林负责校对原稿。",
            ),
        ),
    ),
    (
        "我的相册备份在哪个盘？",
        (
            (
                None,
                "c assistant 相册备份在红盘吧。",
                "a user 我的乐谱备份在绿盘。",
                "b peer 相册备份在黄盘吧。",
            ),
            (
                "a",
                "c assistant 相册备份在红盘吧。",
                "a user 我的相册备份在绿盘。",
                "b peer 相册备份在黄盘吧。",
            ),
            (
                None,
                "c assistant 相册备份在红盘吧。",
                "a user 我的相册备份在绿盘。",
                "b user 相册在绿盘的备份已经删除了。",
            ),
        ),
    ),
    (
        "我确定在几号门接小乔？",
        (
            (
                None,
                "a user 我确定在三号门接小乔。",
                "c peer 接小乔去五号门吧。",
                "b user 撤回接小乔的地点安排。",
            ),
            (
                None,
                "a user 我确定在三号门接小宁。",
                "c peer 接小乔去五号门吧。",
                "b user 撤回接小宁的地点安排。",
            ),
            (
                "a",
                "a user 我确定在三号门接小乔。",
                "c peer 接小乔去五号门吧。",
                "b user 撤回接小宁的地点安排。",
            ),
        ),
    ),
)


def cases(split):
    """Return fresh JSON-compatible rows. A cancellation supplies no positive value."""
    if split not in ("dev", "test"):
        raise ValueError("expected dev or test")
    rows = []
    for number, (question, variants) in enumerate(_DEV if split == "dev" else _TEST):
        for answer, *facts in variants:
            evidence = []
            for fact in facts:
                key, role, text = fact.split(" ", 2)
                evidence.append({"id": key, "role": role, "text": text})
            rows.append(
                {
                    "item": {"question": question, "evidence": evidence},
                    "answer": answer,
                    "group": f"{split}-{number}",
                }
            )
    return rows


def score(rows, predictions):
    """A group passes only if every variant passes. Exceptions belong to the runner."""
    if len(rows) != len(predictions):
        raise ValueError("one prediction required per row")
    groups = {}
    correct = 0
    for row, pred in zip(rows, predictions, strict=True):
        if pred is not None and not isinstance(pred, str):
            raise TypeError("expected evidence id or None")
        group = row["group"]
        hit = pred == row["answer"]
        correct += hit
        groups[group] = groups.get(group, True) and hit
    return {
        "correct": correct,
        "total": len(rows),
        "groups_correct": sum(groups.values()),
        "groups_total": len(groups),
    }
