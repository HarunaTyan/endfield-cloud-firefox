#!/usr/bin/env python3
"""用 Marionette 协议桩自动回归 tab-guard 的通信层（不需要 Firefox）。

起一个随机回环端口的 tests/marionette-mock.py，依次跑：
  tab-guard.py --port N --state-file <tmp> --list
  tab-guard.py --port N --state-file <tmp> --once
只验证握手、分帧、命令序列与输出解码。
"""

import json
import os
import socket
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOCK = os.path.join(ROOT, "tests", "marionette-mock.py")
GUARD = os.path.join(ROOT, "scripts", "tab-guard.py")


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def run_guard(port, state, *extra):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, GUARD, "--port", str(port), "--state-file", state] + list(extra),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=40,
        env=env,
    )


def main():
    port = free_port()
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    mock = subprocess.Popen(
        [sys.executable, MOCK, str(port)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    try:
        line = mock.stdout.readline()
        if "listening" not in line:
            raise SystemExit("[marionette-stub] mock 没起来: %r" % line)
        with tempfile.TemporaryDirectory() as tmp:
            state = os.path.join(tmp, "tab-guard-state.json")

            r = run_guard(port, state, "--list")
            if r.returncode != 0:
                raise SystemExit("[marionette-stub] --list 退出码 %s\n%s\n%s" % (r.returncode, r.stdout, r.stderr))
            try:
                status = json.loads(r.stdout)
            except ValueError as e:
                raise SystemExit("[marionette-stub] --list 输出不是 JSON: %s\n%r" % (e, r.stdout))
            if status.get("ok") is not True or status.get("gameFound") is not True:
                raise SystemExit("[marionette-stub] --list 状态异常: %r" % status)
            if status.get("count") != 2 or len(status.get("tabs", [])) != 2:
                raise SystemExit("[marionette-stub] --list 标签数量异常: %r" % status)
            titles = [t.get("title") for t in status["tabs"]]
            if titles != ["云·终末地", "误触网页"]:
                raise SystemExit("[marionette-stub] --list 标题异常: %r" % titles)

            r = run_guard(port, state, "--once")
            if r.returncode != 0:
                raise SystemExit("[marionette-stub] --once 退出码 %s\n%s\n%s" % (r.returncode, r.stdout, r.stderr))
            if "云游戏标签已锁定" not in r.stdout or "已拦截误关 2 次" not in r.stdout:
                raise SystemExit("[marionette-stub] --once 输出异常: %r" % r.stdout)
        print("[marionette-stub] PASS: --list / --once（随机端口 %d，无 Firefox）" % port)
    finally:
        mock.terminate()
        try:
            mock.wait(timeout=5)
        except subprocess.TimeoutExpired:
            mock.kill()
            mock.wait(timeout=5)


if __name__ == "__main__":
    main()
