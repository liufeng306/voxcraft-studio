#!/bin/bash
# 一键打包并启动「声绘.app」（VoxCraft Studio）
set -euo pipefail

APP_DIR="$HOME/Applications/声绘.app"
OLD_APP="$HOME/Applications/配音.app"
CONTENTS="$APP_DIR/Contents"
VENV_PY="$HOME/.venvs/tts-clone/bin/python"

if [ ! -x "$VENV_PY" ]; then
  echo "未找到虚拟环境: $VENV_PY"
  exit 1
fi

echo "==[1/4] 生成标准 macOS 圆角图标 =="
"$VENV_PY" "$HOME/peiyin/make_icon.py"
iconutil -c icns "$HOME/peiyin/AppIcon.iconset" -o "$HOME/peiyin/AppIcon.icns"

echo "==[2/4] 停止旧进程并清理旧版配音.app =="
pkill -f "/Users/wu/peiyin/app.py" 2>/dev/null || true
pkill -f "/Users/wu/peiyin/peiyin_app.py" 2>/dev/null || true
sleep 0.4
rm -rf "$OLD_APP"

echo "==[3/4] 打包并本地签名 $APP_DIR =="
rm -rf "$APP_DIR"
mkdir -p "$CONTENTS/MacOS" "$CONTENTS/Resources"

# 编译原生 Mach-O 启动器（便于 macOS TCC 识别并归属麦克风权限）
cat > /tmp/shenghui_launcher.c <<'CEOF'
#include <stdlib.h>
#include <stdio.h>
#include <unistd.h>
#include <limits.h>

int main(void) {
    const char *home = getenv("HOME");
    if (!home) home = "/Users/wu";
    setenv("PATH", "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin", 1);
    char py[PATH_MAX], app[PATH_MAX];
    snprintf(py, sizeof(py), "%s/.venvs/tts-clone/bin/python", home);
    snprintf(app, sizeof(app), "%s/peiyin/app.py", home);
    char *argv[] = { py, app, NULL };
    execv(py, argv);
    perror("execv");
    return 1;
}
CEOF
clang -O2 /tmp/shenghui_launcher.c -o "$CONTENTS/MacOS/shenghui"
rm -f /tmp/shenghui_launcher.c
chmod +x "$CONTENTS/MacOS/shenghui"

cp "$HOME/peiyin/AppIcon.icns" "$CONTENTS/Resources/AppIcon.icns"

cat > "$CONTENTS/Info.plist" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>shenghui</string>
<key>CFBundleName</key><string>声绘</string>
<key>CFBundleDisplayName</key><string>声绘</string>
<key>CFBundleIdentifier</key><string>com.laowu.voxcraft</string>
<key>CFBundleIconFile</key><string>AppIcon</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>2.2</string>
<key>LSMinimumSystemVersion</key><string>12.0</string>
<key>NSHighResolutionCapable</key><true/>
<key>NSMicrophoneUsageDescription</key><string>声绘需要使用您的麦克风来录制人声素材，用于声音改造与克隆配音。</string>
<key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
</dict></plist>
EOF

codesign --force --deep --sign - "$APP_DIR"
LSR=/System/Library/Frameworks/CoreServices.framework/Versions/A/Frameworks/LaunchServices.framework/Versions/A/Support/lsregister
"$LSR" -f "$APP_DIR"
touch "$APP_DIR"

echo "==[4/4] 启动声绘.app =="
open "$APP_DIR"
echo "INSTALL_OK"
