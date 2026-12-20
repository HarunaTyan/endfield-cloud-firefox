# 离线回归测试

下面这几个脚本都不需要 Steam Deck、不需要 Flatpak、不需要真的 Firefox，用来在改代码后先自查一遍。

## 1. 守护的浏览器侧逻辑

```sh
node tests/tab-guard-logic.mjs
```

直接从 `scripts/tab-guard.py` 里取出注入浏览器的 JS，塞进一个假的 tabbrowser 运行，断言：

- 云游戏标签页被 `pinTab`；
- `removeTab` / `removeCurrentTab` 打到云游戏标签上被拦下，打到别的标签上照常关闭；
- 云游戏标签页消失时会 `addTab` 重建、固定并切回；
- `--list` 是只读的（不建标签、不打补丁、不动选中）；
- 两个同名云游戏页时：有正在播放的 `<video>` 的那页优先，都没视频才留最新打开的那页；
- 懒加载（pending）的标签不会被当成「没有云游戏页」而再开一页；
- 用户手动取消固定后不再抢回去；
- `--close-strays` 只留云游戏标签；
- 没有浏览器窗口时不抛异常。

只依赖 Node（CI 的 ubuntu-latest 自带）。

## 2. 守护的状态日志

```sh
python3 tests/status-log.py
```

`format_status()` 每次状态变化都会被调用。格式串与参数个数对不上时会抛
`TypeError: not all arguments converted`，守护随即退出 —— v1.0.14 到 v1.2.0 就是这个故障，
表现为「标签页能钉住，但之后再没反应」。这个测试把六种状态组合都跑一遍，钉住对应关系。

## 3. Marionette 通信层

```sh
python3 tests/marionette-stub.py
```

`marionette-stub.py` 自动在随机回环端口拉起桩并断言 `--list` / `--once` 的输出，CI 跑这一条。
手工看收发帧时再用：

```sh
python3 tests/marionette-mock.py 2928 -v &
python3 scripts/tab-guard.py --port 2928 --list
python3 scripts/tab-guard.py --port 2928 --once
```

桩按 Marionette 协议回包（握手 `{"applicationType":"gecko","marionetteProtocol":3}`、
命令帧 `[0, id, 命令名, 参数]`、响应帧 `[1, id, error, result]`），用来确认守护脚本的
分帧、握手、`WebDriver:SetContext(chrome)`、`WebDriver:ExecuteScript(sandbox=system)` 序列没写错。

**它验证不了**：Firefox 实际会不会接受这些命令、`gBrowser` 行为是否如预期 ——
那部分要在机器上用 `python3 scripts/tab-guard.py --list` 自测。

## 4. 启动器

```sh
sh -n scripts/launch-firefox.sh
sh -n firefox/appimage/AppRun
sh tests/launch-args.sh
DRY_RUN=1 sh scripts/launch-firefox.sh
```

`tests/launch-args.sh` 用桩命令（`flatpak` / `firefox` / `python3`，受控 PATH）实际跑
`scripts/launch-firefox.sh`，断言最终命令行与环境变量：

- 不再传 Firefox 159 已移除的 `-remote-allow-system-access`（否则会吞掉 `-width`，把 `1280` 当网址）；
- 窗口模式 `-width 1280 -height 800` 成对出现；`--fullscreen` 走 `--kiosk` 且不带宽度；
- Flatpak 用 `--env=MOZ_REMOTE_ALLOW_SYSTEM_ACCESS=1` 授予 system access，native 由启动器 export；
- `XAUTHORITY` 含空格时仍作为单个 `--env=XAUTHORITY=...` 参数传给 Flatpak；
- `ENDFIELD_TAB_GUARD=0` 时不带 `--marionette`，也不 export 该环境变量。

`DRY_RUN=1` 只打印最终命令、不启动、也不拉起守护（此时 `GUARD_ACTIVE=0`，看不到守护相关的
`--marionette` 与环境变量），所以守护参数由 `tests/launch-args.sh` 覆盖。

## 5. Steam 快捷方式

```sh
python3 tests/steam-shortcut.py
```

只在临时目录读写 `shortcuts.vdf`，用 `--force` 跳过 Steam 进程检查，覆盖：

- 二进制 VDF 往返（字段顺序、字符串/整数/布尔/浮点/嵌套对象、末尾结束标记）；
- appid 的确定性、唯一性与 `used` 去重；
- 含空格 `Exe` 的引号且不重复加引号；
- 添加/删除前的备份内容、重复同名拒绝、`--list` 输出、缺失条目报错；
- `--dry-run` 添加/删除都不写盘、不产生备份。

## 6. 守护的成本

```sh
node tests/bench-guard.mjs
```

从 `tab-guard.py` 取出注入的 JS，用假 tabbrowser 跑 5000 次，报单次执行耗时与折算 CPU。
用来核对「每 3 秒一轮」的实际开销，改动注入脚本后重跑一次即可。
