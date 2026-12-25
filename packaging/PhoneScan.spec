# pyinstaller packaging/PhoneScan.spec   （Mac、Windows 共用）
import os, re, sys
root = SPECPATH + "/.."
version = re.search(r'VERSION = "(.+)"', open(root + "/iphone_scan.py", encoding="utf-8").read())[1]
mac = sys.platform == "darwin"
a = Analysis([root + "/iphone_scan.py"], pathex=[root], excludes=["tkinter", "PIL", "numpy"],
             datas=[(root + "/web/site", "web/site"), (root + "/models.json", "."), (root + "/packaging/driver.ps1", ".")] + [(root + "/server.txt", ".")] * os.path.exists(root + "/server.txt"))
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="PhoneScan", console=False, icon=root + "/packaging/icons/app." + ("icns" if mac else "ico"))
coll = COLLECT(exe, a.binaries, a.datas, name="PhoneScan")
if mac:
    app = BUNDLE(coll, name="识机.app", icon=root + "/packaging/icons/app.icns", bundle_identifier="com.phonescan.app", version=version, info_plist={
        "CFBundleName": "识机", "CFBundleDisplayName": "识机", "CFBundleDevelopmentRegion": "zh-Hans", "CFBundleLocalizations": ["zh-Hans", "en"],
        "LSMinimumSystemVersion": "12.0", "NSHighResolutionCapable": True,
        "NSDocumentsFolderUsageDescription": "识机要把库存表格存在“文稿”文件夹里。PhoneScan saves your spreadsheets in the Documents folder."})
