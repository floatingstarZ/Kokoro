"""Plain terminal session picker for native sessions."""

from session_presentation import session_details, session_tree, tree_summary


def choose_startup(store, endpoint=None, *, backend="app-server"):
    def ask(prompt):
        try:
            return input(prompt).strip()
        except EOFError:
            raise SystemExit(0) from None
        except KeyboardInterrupt:
            print()
            raise SystemExit(130) from None

    def resolve(choice, rows):
        selected = (
            rows[int(choice) - 1]["session_id"]
            if choice.isdecimal() and 1 <= int(choice) <= len(rows)
            else choice
        )
        return store.get(selected)

    label = "App Server" if backend == "app-server" else "CLI"
    notice = ""
    while True:
        tree = session_tree(store.list())
        rows = [row for row, _, _ in tree]
        print(f"\nKoKoRo  ·  {label}  ·  选择会话")
        if rows:
            for number, (row, heading, continuation) in enumerate(tree, 1):
                print(tree_summary(row, heading, continuation, number))
            print("\n输入序号 / 名称 / SID 恢复  ·  i 1 查看详情  ·  r 1 改名")
        else:
            print(f"\n暂无 {label} 会话。新建后可在这里选择会话，输入 i 1 查看详情。")
        print("Enter / n 新建  ·  l 刷新  ·  q 退出")
        if notice:
            print("\n" + notice)
            notice = ""
        choice = ask("选择 > ")
        if choice == "q":
            raise SystemExit(0)
        if choice in ("", "n"):
            name = ask("新会话名称（Enter 自动命名） > ")
            return None, name or None
        if choice == "l":
            continue
        try:
            command, _, target = choice.partition(" ")
            if command in ("r", "rename", "i", "info"):
                target = target.strip() or ask("会话序号 / 名称 / SID（Enter 取消） > ")
                if not target:
                    continue
                session = resolve(target, rows)
                if command in ("i", "info"):
                    notice = "会话详情\n" + session_details(session.info())
                else:
                    print(f"当前名称  {session.manifest['name']}")
                    name = ask("新名称（Enter 取消） > ")
                    if name:
                        renamed = store.rename(session.sid, name)
                        notice = f"已改名为 {renamed.manifest['name']}"
                continue
            session = resolve(choice, rows)
            if session.info()["busy"]:
                workers = endpoint.status().get("sessions", []) if endpoint else []
                if not any(
                    w["sid"] == session.sid and not w["closed"] and not w["input_owner"] for w in workers
                ):
                    notice = "该会话正在使用中。请先在原终端按 → 输入 detach 断开，或选择其他会话。"
                    continue
            return session, None
        except (OSError, ValueError) as error:
            notice = str(error)
