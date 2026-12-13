"""Every `learn_feature.<name>` that main.py uses must exist on LearnFeature.

    python tests/run.py learn_feature_calls

The Javis 0.704.1 sync removed LearnFeature.tick() while main.py still called it from the
30-second scheduler, so every tick printed "[learn tick] 'LearnFeature' object has no
attribute 'tick'" and self-learning stopped. Read from the source, no server started.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import ast

import learn  # noqa: E402

fails = []


def check(name, cond, extra=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or extra is None else f"  [{extra}]"))
    if not cond:
        fails.append(name)


tree = ast.parse((SERVER / "main.py").read_text(encoding="utf-8"))
used = sorted({n.attr for n in ast.walk(tree)
               if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "learn_feature"})
check("main.py uses learn_feature", bool(used))
# Instance attributes (self.deps = ...) count too: they exist on every LearnFeature.
cls = next(n for n in ast.walk(ast.parse((SERVER / "learn.py").read_text(encoding="utf-8")))
           if isinstance(n, ast.ClassDef) and n.name == "LearnFeature")
on_self = {t.attr for n in ast.walk(cls) if isinstance(n, (ast.Assign, ast.AnnAssign))
           for t in (n.targets if isinstance(n, ast.Assign) else [n.target])
           if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self"}
missing = [a for a in used if not hasattr(learn.LearnFeature, a) and a not in on_self]
check("every learn_feature attribute main.py uses exists on LearnFeature", not missing, missing)
check("the scheduler calls curator_tick, which exists", "curator_tick" in used and hasattr(learn.LearnFeature, "curator_tick"))

print("\n" + ("PASS" if not fails else f"FAIL {len(fails)}: {fails}"))
raise SystemExit(1 if fails else 0)
