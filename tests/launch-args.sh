#!/bin/sh
# 启动器参数回归（离线，不需要 Firefox / Flatpak）：用桩命令跑 scripts/launch-firefox.sh，
# 检查最终命令行与环境变量。覆盖：
#   - Firefox 159+ 根因回归：不得再传已移除的 -remote-allow-system-access；-width 1280 必须成对；
#   - Flatpak 经 --env= 传 MOZ_REMOTE_ALLOW_SYSTEM_ACCESS=1；native 自行 export；
#   - 桌面窗口（-width 1280 -height 800）与 --fullscreen（--kiosk，不带宽度参数）；
#   - ENDFIELD_TAB_GUARD=0 时不带 --marionette、不设 system access。
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
LAUNCH="$ROOT/scripts/launch-firefox.sh"
SH_BIN=$(command -v sh)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

BIN="$TMP/bin"
mkdir -p "$BIN" "$TMP/home" "$TMP/run"
# 启动器无论 native 还是 Flatpak 都可能往运行 profile 追加 marionette.port；
# 用仓库 profile 的临时副本，测试结束仓库仍保持干净。
cp -R "$ROOT/firefox/profile" "$TMP/profile"

# 受控 PATH：只包装脚本用到的基础工具，且不含真实 firefox，分支才可预期。
for tool in mkdir chmod dirname basename head tr cp mv id grep cat sed; do
  p=$(command -v "$tool" 2>/dev/null) || continue
  printf '#!/bin/sh\nexec "%s" "$@"\n' "$p" > "$BIN/$tool"
  chmod +x "$BIN/$tool"
done

# flatpak 桩：info 成功并声明 devices=all；run 只记录收到的全部参数。
cat > "$BIN/flatpak" <<'EOF'
#!/bin/sh
case "${1:-}" in
  info)
    [ "${2:-}" = "--show-permissions" ] && echo "devices=all"
    exit 0
    ;;
  run)
    printf '%s\n' "$@" > "$STUB_ARGS_FILE"
    exit 0
    ;;
esac
exit 0
EOF
chmod +x "$BIN/flatpak"

# python3 桩：端口探测给固定值；被后台拉起的守护立即退出，不碰真实 Firefox。
cat > "$BIN/python3" <<'EOF'
#!/bin/sh
case "${1:-}" in
  -c) echo 39393 ;;
esac
exit 0
EOF
chmod +x "$BIN/python3"

fail() { echo "FAIL: $*" >&2; exit 1; }
has_line() { grep -qxF -- "$1" "$2" || fail "$3（缺少参数: $1）"; }
has_not_line() { if grep -qxF -- "$1" "$2"; then fail "$3（不应出现参数: $1）"; fi; }
no_match() { if grep -q -- "$1" "$2"; then fail "$3（出现禁止内容: $1）"; fi; }
expect_pair() {
  got=$(grep -A1 -xF -- "$1" "$2" | tail -n 1)
  [ "$got" = "$3" ] || fail "$4（期望成对 $1 $3，实际下一行: $got）"
}

# run_launch <输出前缀> <KEY=VALUE...> -- <脚本参数...>
run_launch() {
  prefix="$1"; shift
  envs=""
  while [ "$#" -gt 0 ] && [ "$1" != "--" ]; do
    envs="$envs $1"
    shift
  done
  [ "$#" -gt 0 ] && shift
  : > "$prefix.args"
  : > "$prefix.env"
  # shellcheck disable=SC2086
  if ! env -i PATH="$BIN" HOME="$TMP/home" XDG_RUNTIME_DIR="$TMP/run" \
      STUB_ARGS_FILE="$prefix.args" STUB_ENV_FILE="$prefix.env" \
      ENDFIELD_FIREFOX_PROFILE_DIR="$TMP/profile" \
      ENDFIELD_MARIONETTE_PORT=39393 ENDFIELD_VERSION_NOTIFY=0 $envs \
      "$SH_BIN" "$LAUNCH" "$@" > "$prefix.out" 2> "$prefix.err"; then
    cat "$prefix.err" >&2
    fail "launch-firefox.sh 非零退出: $prefix"
  fi
}

# ---------- Flatpak（PATH 里还没有 firefox 桩）----------
FP="$TMP/flatpak-window"
run_launch "$FP" -- --focus
has_line "--marionette" "$FP.args" "Flatpak 窗口模式带守护"
no_match "remote-allow-system-access" "$FP.args" "不得传已移除的 system-access 旗标"
has_line "--env=MOZ_REMOTE_ALLOW_SYSTEM_ACCESS=1" "$FP.args" "Flatpak 用 --env= 授予 system access"
has_line "-width" "$FP.args" "桌面窗口模式"
expect_pair "-width" "$FP.args" "1280" "窗口宽度不得被当成网址"
expect_pair "-height" "$FP.args" "800" "窗口高度"

FPF="$TMP/flatpak-full"
run_launch "$FPF" -- --fullscreen
has_line "--kiosk" "$FPF.args" "全屏走 kiosk"
has_not_line "-width" "$FPF.args" "全屏不带宽度"
no_match "remote-allow-system-access" "$FPF.args" "全屏也不得传旧旗标"
has_line "--env=MOZ_REMOTE_ALLOW_SYSTEM_ACCESS=1" "$FPF.args" "全屏守护仍靠环境变量"

SP="$TMP/flatpak-xauth-space"
: > "$SP.args"
: > "$SP.env"
if ! env -i PATH="$BIN" HOME="$TMP/home" XDG_RUNTIME_DIR="$TMP/run" \
    STUB_ARGS_FILE="$SP.args" STUB_ENV_FILE="$SP.env" \
    ENDFIELD_FIREFOX_PROFILE_DIR="$TMP/profile" \
    ENDFIELD_MARIONETTE_PORT=39393 ENDFIELD_VERSION_NOTIFY=0 \
    ENDFIELD_FIREFOX_BACKEND=x11 DISPLAY=":1" XAUTHORITY="$TMP/xauth with space" \
    "$SH_BIN" "$LAUNCH" --focus > "$SP.out" 2> "$SP.err"; then
  cat "$SP.err" >&2
  fail "Flatpak X11 + XAUTHORITY 含空格场景启动器失败"
fi
has_line "--socket=x11" "$SP.args" "X11 后端挂载 socket"
has_line "--env=DISPLAY=:1" "$SP.args" "X11 传递 DISPLAY"
has_line "--env=XAUTHORITY=$TMP/xauth with space" "$SP.args" "含空格的 XAUTHORITY 必须保持单个参数"

# ---------- native（加入 firefox 桩后 command -v firefox 命中它）----------
cat > "$BIN/firefox" <<'EOF'
#!/bin/sh
printf '%s\n' "$@" > "$STUB_ARGS_FILE"
printf '%s\n' "${MOZ_REMOTE_ALLOW_SYSTEM_ACCESS:-}" > "$STUB_ENV_FILE"
exit 0
EOF
chmod +x "$BIN/firefox"

NV="$TMP/native-window"
run_launch "$NV" -- --focus
has_line "--marionette" "$NV.args" "native 窗口模式带守护"
no_match "remote-allow-system-access" "$NV.args" "native 不得传旧旗标"
has_line "-width" "$NV.args" "native 桌面窗口"
expect_pair "-width" "$NV.args" "1280" "native 窗口宽度"
expect_pair "-height" "$NV.args" "800" "native 窗口高度"
[ "$(tr -d '[:space:]' < "$NV.env")" = "1" ] || fail "native 守护开启时应 export MOZ_REMOTE_ALLOW_SYSTEM_ACCESS=1"

NVD="$TMP/native-noguard"
run_launch "$NVD" ENDFIELD_TAB_GUARD=0 -- --focus
has_line "-width" "$NVD.args" "关闭守护仍正常窗口启动"
expect_pair "-width" "$NVD.args" "1280" "关闭守护窗口宽度"
has_not_line "--marionette" "$NVD.args" "关闭守护不带 --marionette"
no_match "remote-allow-system-access" "$NVD.args" "关闭守护也不带旧旗标"
[ -z "$(tr -d '[:space:]' < "$NVD.env")" ] || fail "关闭守护时不应 export MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"

echo "[launch-args] PASS: Flatpak/native × 窗口/全屏/关闭守护/X11 含空格路径，共 5 组"
