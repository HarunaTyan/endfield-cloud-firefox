#!/usr/bin/env python3
"""steam-shortcut.py 的离线回归测试。

不碰真实 Steam 目录：所有读写都在临时目录里，用 --force 跳过 Steam 进程检查。
覆盖：VDF 编解码往返、字段顺序、appid 生成与去重、引号处理、
备份、添加/重复拒绝/列表/删除/dry-run 不落盘。
"""

import glob
import importlib.util
import os
import subprocess
import sys
import tempfile
import time
import unittest

sys.dont_write_bytecode = True

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "steam-shortcut.py")

spec = importlib.util.spec_from_file_location("steam_shortcut", SCRIPT)
sc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sc)


class VdfCodecTests(unittest.TestCase):
    def test_round_trip_keeps_fields_and_types(self):
        used = set()
        with tempfile.TemporaryDirectory() as d:
            exe = os.path.join(d, "My Games", "Endfield Cloud.AppImage")
            entry = sc.new_entry(0, exe, "云·终末地", os.path.join(d, "My Games"),
                                 "--focus", "", "", used)
            expected_exe = '"%s"' % os.path.abspath(exe)
        root = ("shortcuts", [entry])
        data = sc.encode_vdf(root)
        self.assertEqual(sc.parse_vdf(data), root)
        self.assertEqual(data[-1], sc.TYPE_END)
        # 字段顺序按 FIELD_ORDER，tags 是空列表（对象）
        decoded = sc.entry_dict(entry)
        self.assertEqual([k for k, _ in entry[1]], sc.FIELD_ORDER)
        self.assertEqual(decoded["Exe"], expected_exe)
        self.assertEqual(decoded["tags"], [])

    def test_round_trip_nested_and_scalars(self):
        root = (
            "shortcuts",
            [
                (
                    "0",
                    [
                        ("appid", -123456789),
                        ("AppName", "a'\"b\\c\n"),
                        ("FlagTrue", True),
                        ("FlagFalse", False),
                        ("Ratio", 2.5),
                        ("Nested", [("k", "v"), ("n", 7)]),
                        ("tags", []),
                    ],
                )
            ],
        )
        self.assertEqual(sc.parse_vdf(sc.encode_vdf(root)), root)

    def test_parse_rejects_wrong_root_or_truncated(self):
        with self.assertRaises(sc.VdfError):
            sc.parse_vdf(b"\x00not-shortcuts\x00\x08")
        with self.assertRaises(Exception):
            sc.parse_vdf(b"\x00shortcuts\x00")

    def test_save_and_load_round_trip_leaves_no_tmp(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "shortcuts.vdf")
            root = ("shortcuts", [])
            sc.save(path, root)
            self.assertEqual(sc.load(path), root)
            self.assertEqual(glob.glob(path + ".tmp-*"), [])
            self.assertEqual(sc.parse_vdf(sc.encode_vdf(root)), root)


class HelperTests(unittest.TestCase):
    def test_make_appid_stable_signed_and_unique(self):
        used = set()
        a = sc.make_appid("/tmp/EndfieldCloud.AppImage", "云·终末地", used)
        self.assertEqual(a, sc.make_appid("/tmp/EndfieldCloud.AppImage", "云·终末地", used))
        self.assertLess(a, 0)
        self.assertGreaterEqual(a, -(2 ** 31))
        used.add(a)
        b = sc.make_appid("/tmp/EndfieldCloud.AppImage", "云·终末地", used)
        self.assertNotEqual(a, b)
        self.assertNotIn(b, used)

    def test_make_appid_skips_used_signed_value(self):
        # 命中已有 appid 时必须线性探测到下一个空位，而不是直接撞上。
        exe, name = "/tmp/EndfieldCloud.AppImage", "云·终末地"
        first = sc.make_appid(exe, name, set())
        second = sc.make_appid(exe, name, {first})
        self.assertNotEqual(first, second)

    def test_new_entry_registers_appid_in_used(self):
        used = set()
        e0 = sc.new_entry(0, "/tmp/a b.AppImage", "甲", "/tmp", "", "", "", used)
        e1 = sc.new_entry(1, "/tmp/a b.AppImage", "乙", "/tmp", "", "", "", used)
        a0, a1 = sc.entry_dict(e0)["appid"], sc.entry_dict(e1)["appid"]
        self.assertIn(a0, used)
        self.assertIn(a1, used)
        self.assertNotEqual(a0, a1)

    def test_quote_exe(self):
        with tempfile.TemporaryDirectory() as d:
            plain = os.path.abspath(os.path.join(d, "EndfieldCloud.AppImage"))
            spaced = os.path.abspath(os.path.join(d, "My Games", "Endfield Cloud.AppImage"))
            self.assertEqual(sc.quote_exe(plain), plain)
            p = sc.quote_exe(spaced)
            self.assertEqual(p, '"%s"' % spaced)
            self.assertEqual(sc.quote_exe(p), p)


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.vdf = os.path.join(self.dir, "shortcuts.vdf")
        self.exe = os.path.join(self.dir, "Endfield Cloud.AppImage")
        with open(self.exe, "wb") as f:
            f.write(b"stub")
        used = set()
        existing = sc.new_entry(0, self.exe, "旧游戏", self.dir, "", "", "", used)
        sc.save(self.vdf, ("shortcuts", [existing]))
        with open(self.vdf, "rb") as f:
            self.original = f.read()

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        return subprocess.run(
            [sys.executable, SCRIPT, "--vdf", self.vdf, "--force"] + list(args),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )

    def read_vdf_bytes(self):
        with open(self.vdf, "rb") as f:
            return f.read()

    def backups(self):
        return sorted(glob.glob(self.vdf + ".bak-*"))

    def test_list_and_dry_run_add_do_not_write(self):
        r = self.run_cli("--list")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertIn(self.vdf, r.stdout)
        self.assertIn("旧游戏", r.stdout)

        r = self.run_cli("--name", "云·终末地", "--exe", self.exe, "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertIn("未写盘", r.stdout)
        self.assertEqual(self.read_vdf_bytes(), self.original)
        self.assertEqual(self.backups(), [])

    def test_add_backup_duplicate_reject_list_and_remove(self):
        r = self.run_cli("--name", "云·终末地", "--exe", self.exe,
                         "--start-dir", self.dir, "--launch-options=--focus")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertIn("已写入并校验通过", r.stdout)
        baks = self.backups()
        self.assertEqual(len(baks), 1, baks)
        with open(baks[0], "rb") as f:
            self.assertEqual(f.read(), self.original)
        after_add = self.read_vdf_bytes()
        root = sc.load(self.vdf)
        self.assertEqual([e[0] for e in root[1]], ["0", "1"])
        entries = [sc.entry_dict(e) for e in root[1]]
        names = [d["AppName"] for d in entries]
        self.assertEqual(names, ["旧游戏", "云·终末地"])
        self.assertEqual([d["appid"] for d in entries][0], entries[0]["appid"])
        self.assertNotEqual(entries[0]["appid"], entries[1]["appid"])
        new = entries[1]
        self.assertEqual(new["Exe"], '"%s"' % self.exe)
        self.assertEqual(new["StartDir"], self.dir + "/")
        self.assertEqual(new["LaunchOptions"], "--focus")
        self.assertEqual(new["AllowDesktopConfig"], 1)
        self.assertEqual(new["AllowOverlay"], 1)

        r = self.run_cli("--name", "云·终末地", "--exe", self.exe)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("已存在同名快捷方式", r.stderr + r.stdout)
        self.assertEqual(self.read_vdf_bytes(), after_add)

        r = self.run_cli("--list")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertIn("云·终末地", r.stdout)

        r = self.run_cli("--remove", "云·终末地", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertIn("[dry-run]", r.stdout)
        self.assertEqual(self.read_vdf_bytes(), after_add)
        self.assertEqual(len(self.backups()), 1, "删除的 dry-run 不应产生备份")

        # 备份名精确到秒；等一秒保证删除前的备份不会覆盖添加时的备份。
        first = os.path.basename(baks[0])
        deadline = time.time() + 2.0
        while time.time() < deadline and os.path.basename(baks[0]) == first:
            time.sleep(0.05)
            if time.strftime("%Y%m%d-%H%M%S") != first.rsplit(".bak-", 1)[1]:
                break
        time.sleep(0.05)
        r = self.run_cli("--remove", "云·终末地")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertIn("已删除", r.stdout)
        baks = self.backups()
        self.assertEqual(len(baks), 2, baks)
        with open(baks[-1], "rb") as f:
            self.assertEqual(f.read(), after_add)
        root = sc.load(self.vdf)
        self.assertEqual([sc.entry_dict(e)["AppName"] for e in root[1]], ["旧游戏"])

        r = self.run_cli("--remove", "不存在")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("没有找到", r.stderr + r.stdout)

    def test_dry_run_remove_missing_is_error(self):
        r = self.run_cli("--remove", "没有这个", "--dry-run")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.read_vdf_bytes(), self.original)
        self.assertEqual(self.backups(), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
