#!/bin/bash
# 出 Mac 安装包：bash packaging/build_mac.sh
set -euo pipefail
cd "$(dirname "$0")/.."
[ -d venv ] || { uv venv -q -p 3.12 venv; uv pip install -q -p venv/bin/python -r packaging/requirements.txt; }
venv/bin/python iphone_scan.py --test
venv/bin/pyinstaller --noconfirm --log-level WARN --distpath build/dist --workpath build/work packaging/PhoneScan.spec
app=build/dist/识机.app
codesign --verify --deep --strict "$app"
stage=$(mktemp -d); trap 'rm -rf "$stage"' EXIT
cp -R "$app" "$stage/"; ln -s /Applications "$stage/应用程序 Applications"
mkdir -p 安装包
out="安装包/识机PhoneScan-Mac(M芯片)-$(venv/bin/python -c "import iphone_scan; print(iphone_scan.VERSION)").dmg"
hdiutil create -quiet -ov -volname "识机 PhoneScan" -srcfolder "$stage" -format UDZO "$out"
ls -lh "$out"
