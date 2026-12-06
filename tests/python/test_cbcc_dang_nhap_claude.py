"""CBCC OS - đăng nhập Claude: đợi lâu hơn và nói rõ vì sao không có link.

    python tests/run.py cbcc_dang_nhap_claude
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import sys
import time
import types

import claude_cli

fails = []


def check(name, ok):
    print(("  ok  " if ok else "  FAIL ") + name)
    if not ok:
        fails.append(name)


class SilentProc:
    """CLI chạy nhưng không in gì (lần chạy đầu chậm trên Windows), hoặc thoát ngay."""
    def __init__(self, code=None):
        self.stdout = iter(())
        self.stdin = types.SimpleNamespace(write=lambda *_: None, flush=lambda: None, close=lambda: None)
        self.code = code
        self.returncode = code
        self.pid = 0

    def poll(self):
        return self.code

    def wait(self, timeout=None):
        return self.code


def run(proc, wait="5"):
    os.environ["JAVIS_CLAUDE_LOGIN_WAIT"] = wait
    claude_cli.find_claude_cli = lambda *a, **k: "claude"
    claude_cli.subprocess.Popen = lambda *a, **k: proc
    claude_cli._kill_tree = lambda *a, **k: None
    claude_cli._LOGIN["proc"] = None
    t0 = time.monotonic()
    r = claude_cli.auth_login_ui_start({})
    return r, time.monotonic() - t0


r, dt = run(SilentProc(code=1))
check("CLI thoát không in link: báo lỗi", r.get("ok") is False)
check("CLI thoát: không đợi hết hạn", dt < 3)
check("thông báo chỉ cách đăng nhập bằng PowerShell", "claude auth login" in r.get("error", ""))

r, dt = run(SilentProc(code=None), wait="5")
check("CLI im lặng: đợi đủ thời gian đặt", dt >= 4.5)
check("CLI im lặng: báo lỗi", r.get("ok") is False)

r, dt = run(SilentProc(code=1), wait="abc")
check("giá trị đợi sai không làm hỏng", r.get("ok") is False)

if fails:
    print(f"\nFAIL - test_cbcc_dang_nhap_claude: {len(fails)} lỗi: {fails}")
    sys.exit(1)
print("\nOK - test_cbcc_dang_nhap_claude: tất cả pass")
