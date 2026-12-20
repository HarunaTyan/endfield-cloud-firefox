# 云·终末地 · Firefox/Gecko 外壳

用 Flatpak `org.mozilla.firefox` 加载《明日方舟：终末地》官方云游戏页的轻量外壳。
面向 **Steam Deck 游戏模式（gamescope，无桌面）**：作为 Steam「非 Steam 游戏」启动，手柄直接操作。

> 非官方项目，与鹰角网络（Hypergryph）不存在隶属或授权关系。请遵守游戏官方用户协议。

## 文件

| 文件 | 作用 |
|---|---|
| `firefox/profile/user.js` | 云游戏 prefs（硬件解码、WebRTC、手柄、自动播放、标签页、去 UI、去遥测） |
| `firefox/profile/chrome/userChrome.css` | 窗口化时隐藏标签栏/导航栏/书签栏/标题栏，黑底，隐藏滚动条，放大 Ctrl+Tab 面板 |
| `firefox/appimage/AppRun` | AppImage 入口；把内置 profile 同步到 Flatpak 可写目录后调用启动器 |
| `scripts/launch-firefox.sh` | 终端启动器；Steam UI 不能直接选 `.sh` |
| `scripts/tab-guard.py` | 标签页守护：锁定云游戏标签页、清场、自愈（由启动器自动拉起） |
| `scripts/build-firefox-appimage.sh` | 重新生成 `dist/endfield-cloud-firefox-<version>.AppImage` |
| `scripts/install-firefox-shell.sh` | 只读环境体检（flatpak/版本/权限/profile/python3/端口） |
| `scripts/steam-shortcut.py` | 可选：写入/列出/删除 Steam 非 Steam 快捷方式（带备份与 dry-run） |

## 运行

```sh
# 需要先安装 Flatpak Firefox，并给手柄权限：
flatpak install flathub org.mozilla.firefox
flatpak override --user --device=all org.mozilla.firefox

# 桌面窗口化（默认 auto：桌面窗口化，检测到 gamescope 时全屏 kiosk）
sh scripts/launch-firefox.sh

# 只打印命令，不执行
DRY_RUN=1 sh scripts/launch-firefox.sh

# 强制后端
ENDFIELD_FIREFOX_BACKEND=x11 sh scripts/launch-firefox.sh
```

参数只有两个：`--fullscreen`（桌面模式强制全屏）、`--focus`（专注模式）。

启动即 kiosk；检测到 gamescope（`GAMESCOPE_WAYLAND_DISPLAY` 或 `WAYLAND_DISPLAY=gamescope-*`）
→ XWayland + `--kiosk`；否则 → Wayland + 1280×800 窗口。

## 版本号与启动提示

版本号只有一处来源：构建时把 `$VERSION` 写进包内 `usr/share/endfield-firefox/version`，
运行期 `firefox/appimage/AppRun` 与 `scripts/launch-firefox.sh` 读同一个文件。
仓库直跑（没走构建）时包内没有该文件，版本为空、也不弹通知。

```sh
./EndfieldCloud.AppImage --version
# Endfield Cloud for Steam Deck with Firefox v1.5.0
```

启动时另外做两件事：

- 标准输出与 `launch-firefox.log` 各写一行 `version=1.5.0`（`unknown` 表示没走构建）；
- 发一条桌面通知 `Endfield Cloud for Steam Deck with Firefox / v1.5.0`：
  `-u low`、`-t 1200`、带 `suppress-sound` 提示位，**后台发起**，DBus 出问题也不会拖住启动。

桌面模式可见；**游戏模式（gamescope）下通常看不到**——那是 Steam 覆盖层的地盘，
用 `--version` 或日志确认版本。想彻底关掉：`ENDFIELD_VERSION_NOTIFY=0`。

通知的响度与静音不归本项目管，由桌面环境的通知服务决定：KDE → 系统设置 → 通知 →
应用 → `EndfieldCloud`（通知里的 `-a` 名）。要换提示音或彻底静音都在那里改。

发版流程：改 `scripts/build-firefox-appimage.sh` 的 `VERSION` 默认值与 `CHANGELOG.md`，
提交后打 tag `vX.Y.Z` 并 push——CI 会构建并上传 Release 附件。

更新到新版：下载 `EndfieldCloud-<版本>.AppImage.tar.gz` → 解压 → 覆盖同目录的同名
`EndfieldCloud.AppImage`（保持文件名不变，Steam 条目不用改；tar.gz 保留可执行位）。

## 加进 Steam

1. 在桌面模式运行 `sh scripts/install-firefox-shell.sh`，确认 Flatpak Firefox 与 `devices=all` 正常。
2. 构建 AppImage：`sh scripts/build-firefox-appimage.sh`。
3. Steam → 库 → 添加非 Steam 游戏 → 浏览，选择 `dist/endfield-cloud-firefox-<version>.AppImage`
   （**不要选 `.sh`**），名称例如 `云·终末地`。
4. 启动选项留空。AppRun 会按环境选择 X11/Wayland 与窗口/全屏。
5. 该快捷方式 → 控制器，布局选 **Gamepad with Joystick Trackpad**；切游戏模式启动。

命令行添加（先完全退出 Steam）：

```sh
python3 scripts/steam-shortcut.py \
  --name "云·终末地" \
  --exe "$PWD/dist/endfield-cloud-firefox-<version>.AppImage" \
  --start-dir "$PWD/dist"
```

## 标签页

标签栏被 `userChrome.css` 隐藏，但 `Ctrl+Tab` / `Ctrl+Shift+Tab` / `Ctrl+1` / `Ctrl+W` / `Ctrl+Shift+T`
照常工作。启动器额外拉起 `scripts/tab-guard.py`：把云游戏标签页固定在第一位，并拦截对它的关闭请求
（`Ctrl+W` 在云游戏标签上无效），消失后自动重建。

`ENDFIELD_TAB_GUARD=0` 可关闭守护；此时启动器也不会给 Firefox 加 `--marionette`。

## X11 与手柄

- **游戏模式必须走 XWayland**：启动器在 x11 后端起 `flatpak run --socket=x11 --env=MOZ_ENABLE_WAYLAND=0 --env=DISPLAY=…`。
  只写 `--env=DISPLAY` 不够，Flatpak 默认 Wayland 路径会吃掉 DISPLAY，导致没有 X11 窗口。
- Flatpak 的 `devices=all` 是 `navigator.getGamepads()` 能看到 Steam Input 虚拟手柄的前提。
- 刚加载页面、未按手柄时可能先返回 0 个 gamepad；按一下键后再读即可。
- 日志：`$HOME/.var/app/org.mozilla.firefox/endfield-cloud/launch-firefox.log`（`ENDFIELD_LOG=1` 时保留）。

## 已知限制

- 页面源码对 UA 含 `firefox` 的浏览器禁用 WLRTC（WebTransport + WebCodecs），Firefox 只能走 **WebRTC H264**；
  H264 可用，但 `powerEfficient=false`，1080p60 有软解/发热风险。
- 登录使用官方二维码/手机号，本项目不做绕过。
- Firefox 版本升级后个别 prefs 可能改名；启动前用 `about:support` 或 `prefs.js` 核对。
- 标签页守护走 Firefox 内置的 Marionette 协议；Firefox 大版本改动协议时要同步更新 `scripts/tab-guard.py`。
- 守护切 chrome 上下文靠环境变量 `MOZ_REMOTE_ALLOW_SYSTEM_ACCESS=1` 授予（Flatpak 由启动器用
  `--env=` 传入，native 由启动器 export）。Firefox 159 起移除了旧的 `-remote-allow-system-access`
  旗标，别再把它加回 `FF_ARGS`：159+ 会把它当未知旗标并吞掉后面的 `-width`，使窗口宽度 `1280`
  被当成网址打开 `https://0.0.5.0/`，桌面窗口模式卡在「页面加载出错」、进不了云游戏主页。
- **云端起哪种客户端由「开始游戏」那一下的输入类型决定**：页面在按钮的 `pointerdown` 记 `pointerType`，
  `mouse` → 端游客户端（有手柄/键鼠两套），`touch` → 移动端客户端（只有触控，且不会再切回键鼠）。
  判定只发生一次，之后的加载界面不参与；浏览器侧改不了，只能改变"点击时用的是鼠标还是触屏"。
- **指针锁一丢失，页面会在 200 ms 后自己补发一次 Esc**（`enableReplenishEsc` 默认 `true`，只在悬浮菜单收起时触发）。
  所以从外部 `exitPointerLock()` 显示光标，一定会被游戏当成按了 Esc；「一锁就放」的方案因此不可行。

## 验证

```sh
sh -n scripts/launch-firefox.sh
sh -n scripts/build-firefox-appimage.sh
sh -n firefox/appimage/AppRun
python3 -m py_compile scripts/tab-guard.py
node tests/tab-guard-logic.mjs          # 守护的浏览器侧逻辑（不需要 Firefox）
sh tests/launch-args.sh                 # 启动器参数与环境变量回归（桩命令，不需要 Firefox）
DRY_RUN=1 sh scripts/launch-firefox.sh
sh scripts/build-firefox-appimage.sh
./dist/EndfieldCloud.AppImage --version   # 打印版本，确认 version 文件进了包
```

构建期用 `--appimage-extract-and-run` 是为了在没有 FUSE 的 CI 环境里跑 appimagetool；运行期分发的 `EndfieldCloud.AppImage` 仍是标准 AppImage，需要 FUSE（缺失时手动 `--appimage-extract` 再跑 AppRun）。

## 排障开关（只有环境变量形式）

| 变量 | 作用 |
|---|---|
| `ENDFIELD_TAB_GUARD=0` | 不启动标签页守护 |
| `ENDFIELD_KEY_BLOCK=0` | 放行被屏蔽的浏览器快捷键 |
| `ENDFIELD_TAB_DEDUPE=0` | 允许多个云游戏页共存 |
| `ENDFIELD_SHOW_CHROME=1` | 窗口模式下显示标签栏与地址栏 |
| `ENDFIELD_MARIONETTE_PORT=N` | 固定守护端口 |
| `ENDFIELD_NAV_ALLOW=/a,/b` | 额外放行的同站路径 |
| `ENDFIELD_VERSION_NOTIFY=0` | 不在启动时弹出显示版本的通知（日志里仍写 `version=`） |
| `ENDFIELD_VERSION=1.3.9` | 覆盖版本号（构建与直跑都生效，一般不设） |
