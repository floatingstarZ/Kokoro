"""Compare scripts shipped alongside the archived results. No model calls."""

import ast
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / ".kokoro/benchmarks/alignment"
HEAD = "9905feb48f7f0a820629ac06a88b75ecfef77b7f"
MARCH = "7021c59c3497d1dd08d61f12fa4629be983fcfb1"
APRIL = "5d5e8dbe56f140ad982ae61cbd73f43e100de706"
JUNE = "aa9273ab9e34bbeaff3c6ef2f694142a552d5b22"


def git(*args, repo="lineage"):
    return subprocess.check_output(["git", "-C", ROOT / repo, *args])


def source(sha, name):
    path = "src/memory_bench/" + name + ".py"
    return ast.parse(
        (ROOT / path).read_bytes() if sha == HEAD else git("show", sha + ":" + path)
    )


def method(tree, name):
    return next(
        n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name
    )


def same(name, fn, sha):
    return ast.dump(method(source(sha, name), fn)) == ast.dump(
        method(source(HEAD, name), fn)
    )


def check(value):
    if not value:
        raise ValueError("AMB source history changed")


def main():
    manifest = json.loads((ROOT / "manifest.json").read_text())
    for s, col in manifest["panels"].items():
        ref = col["ref"]
        path = ref["path"]
        commit = git("log", "-1", "--format=%H", HEAD, "--", path).decode().strip()
        check(git("rev-parse", commit + ":" + path).decode().strip() == ref["oid"])
        print(s, commit, ref["oid"])
        if s == "beam":
            check(
                commit == APRIL
                and git("rev-parse", JUNE + ":" + path).decode().strip() == ref["oid"]
            )
            for rev in [APRIL, JUNE, HEAD]:
                scorer = method(source(rev, "dataset/beam"), "score_result")
                check(("_event_ordering_score" in ast.dump(scorer)) == (rev == APRIL))
        else:
            check(same("judge", "score", commit))
            if s == "replay":
                check(same("runner", "_score_mcq", commit))
                check(
                    not any(
                        getattr(n, "name", "") == "build_rag_prompt"
                        for n in ast.walk(source(commit, "dataset/personamem"))
                    )
                )
                print("PersonaMem previously inherited the base MCQ template")
            else:
                mod = (
                    "dataset/"
                    + dict(long="longmemeval", locomo="locomo", life="lifebench")[s]
                )
                check(
                    same(
                        mod,
                        "get_judge_prompt_fn" if s == "long" else "build_judge_prompt",
                        commit,
                    )
                )
                if s != "locomo":
                    check(same(mod, "build_rag_prompt", commit))
                else:
                    # Only the fixed revision's prompt builder. Compare the refactored string literal.
                    tree = source(HEAD, mod)
                    rules = next(
                        ast.literal_eval(n.value)
                        for n in tree.body
                        if isinstance(n, ast.Assign)
                        and getattr(n.targets[0], "id", "") == "ANSWER_RULES"
                    )
                    old = method(source(commit, mod), "build_rag_prompt")
                    new = method(tree, "build_rag_prompt")

                    class InlineRules(ast.NodeTransformer):
                        def visit_JoinedStr(self, n):
                            merged = []
                            for x in n.values:
                                if (
                                    isinstance(x, ast.FormattedValue)
                                    and getattr(x.value, "id", "") == "ANSWER_RULES"
                                ):
                                    x = ast.Constant(rules)
                                if (
                                    isinstance(x, ast.Constant)
                                    and merged
                                    and isinstance(merged[-1], ast.Constant)
                                ):
                                    merged[-1].value += x.value
                                else:
                                    merged.append(x)
                            n.values = merged
                            return n

                    check(ast.dump(old) == ast.dump(InlineRules().visit(new)))
                print("Equivalent archived and pinned judge and RAG template", s)
    for rev in (MARCH, HEAD):
        fn = method(source(rev, "memory/hindsight"), "_recall_kwargs")
        print(
            "Chunk budget branches",
            rev[:7],
            [
                ast.unparse(x.value)
                for x in ast.walk(fn)
                if isinstance(x, ast.Assign)
                and getattr(x.targets[0], "id", "") == "max_chunk_tokens"
            ],
        )


if __name__ == "__main__":
    main()
