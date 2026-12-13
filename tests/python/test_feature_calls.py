"""Every `<x>_feature.<name>` that main.py uses must exist on the class that feature is.

    python tests/run.py feature_calls

The Javis 0.704.1 sync removed LearnFeature.tick() while main.py still called it from the
30-second scheduler, so every tick printed "[learn tick] 'LearnFeature' object has no
attribute 'tick'" and self-learning stopped. The scheduler calls tick() on the loop, Kanban,
reminder and habit features the same way, each inside a try/except that only prints, so a
later sync could break any of them just as silently.

Read from the source, no server started: each `<x>_feature = <module>.register(...)` in
main.py names its class through register()'s return annotation.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import ast

fails = []


def check(name, cond, extra=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or extra is None else f"  [{extra}]"))
    if not cond:
        fails.append(name)


def class_names(module: str) -> tuple:
    """(class name, every attribute it has: methods, class attributes, self.<x> assignments)."""
    tree = ast.parse((SERVER / f"{module}.py").read_text(encoding="utf-8"))
    reg = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "register")
    cls_name = reg.returns.id if isinstance(reg.returns, ast.Name) else ""
    cls = next((n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls_name), None)
    if cls is None:
        return cls_name, None
    names = set()
    for n in cls.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            names.add(n.name)
        elif isinstance(n, ast.Assign):
            names |= {t.id for t in n.targets if isinstance(t, ast.Name)}
        elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
            names.add(n.target.id)
    for n in ast.walk(cls):
        targets = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) else []
        names |= {t.attr for t in targets
                  if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self"}
    return cls_name, (names, [ast.unparse(b) for b in cls.bases])


main = ast.parse((SERVER / "main.py").read_text(encoding="utf-8"))
alias = {}
for n in ast.walk(main):
    if isinstance(n, ast.Import):
        for a in n.names:
            alias[a.asname or a.name] = a.name

features = {}
for n in ast.walk(main):
    if (isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
            and n.targets[0].id.endswith("_feature") and isinstance(n.value, ast.Call)
            and isinstance(n.value.func, ast.Attribute) and n.value.func.attr == "register"
            and isinstance(n.value.func.value, ast.Name) and n.value.func.value.id in alias):
        features[n.targets[0].id] = alias[n.value.func.value.id]

for must in ("learn_feature", "loop_feature", "tasks_feature", "reminders_feature", "my_tasks_feature"):
    check(f"{must} found in main.py", must in features, sorted(features))

for var, module in sorted(features.items()):
    used = sorted({n.attr for n in ast.walk(main)
                   if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == var})
    cls_name, found = class_names(module)
    if found is None:
        check(f"{var}: register() in {module}.py names its class", False, cls_name or "no return annotation")
        continue
    names, bases = found
    if bases:   # inherited attributes are not in the AST of this class: import it instead
        import importlib
        cls = getattr(importlib.import_module(module), cls_name)
        missing = [a for a in used if not hasattr(cls, a) and a not in names]
    else:
        missing = [a for a in used if a not in names]
    check(f"{var}: every attribute main.py uses exists on {module}.{cls_name}", not missing, missing)

check("the scheduler calls learn_feature.curator_tick, not the removed tick",
      "curator_tick" in {n.attr for n in ast.walk(main) if isinstance(n, ast.Attribute)
                         and isinstance(n.value, ast.Name) and n.value.id == "learn_feature"})

print("\n" + ("PASS" if not fails else f"FAIL {len(fails)}: {fails}"))
raise SystemExit(1 if fails else 0)
