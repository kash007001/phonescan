"""插上 iPhone 自动读取信息，写进 iPhone库存.xlsx，并在窗口里显示（界面在 web/site，和网页版共用）。只读手机，不改手机。自检：python3 iphone_scan.py --test"""
import glob, json, os, plistlib, re, socket, ssl, struct, subprocess, sys, tempfile, threading, time, urllib.request, webbrowser, zipfile
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from openpyxl import Workbook, load_workbook
from openpyxl.formula.translate import Translator
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties

VERSION = "1.1.0"
APP = "识机 PhoneScan"
WIN = os.name == "nt"
HERE = os.path.dirname(os.path.abspath(__file__))


def folders():
    """(表格放哪, 设置放哪)。表格在“文稿/文档”里，卸载、升级都不会动它。"""
    if os.environ.get("PHONESCAN_HOME"):  # 测试用，不碰真表格
        return (os.environ["PHONESCAN_HOME"],) * 2
    if not WIN:
        return os.path.expanduser(f"~/Documents/{APP}"), os.path.expanduser("~/Library/Application Support/PhoneScan")
    import ctypes, uuid  # “文档”可能被 OneDrive 或用户挪过位置，要问系统
    out, key = ctypes.c_wchar_p(), (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("FDD39AD0-238F-46AF-ADB4-6C85480369C7").bytes_le)
    ok = ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(key), 0, None, ctypes.byref(out)) == 0
    return os.path.join(out.value if ok else os.path.expanduser("~/Documents"), APP), os.path.join(os.environ["LOCALAPPDATA"], "PhoneScan")


DATA, CONF = folders()
BOOK = os.path.join(DATA, "iPhone库存.xlsx")
PORT = 8317


def server():
    """网页版地址：环境变量，或同目录 server.txt 里的一行（不进 git）。都没有就不显示登录。"""
    try:
        with open(os.path.join(HERE, "server.txt"), encoding="utf-8-sig") as f:
            saved = f.read().strip()
    except OSError:
        saved = ""
    return os.environ.get("PHONESCAN_SERVER", saved)


SERVER = server()
SITE = os.path.join(HERE, "web", "site")
KINDS = {".js": "text/javascript", ".css": "text/css", ".woff2": "font/woff2", ".webp": "image/webp", ".png": "image/png"}  # 写死：Windows 上问系统会问错
FAKE = int(os.environ.get("PHONESCAN_FAKE") or 0)  # 测试用：连 packaging/fake_phone.py 的假手机
lock = threading.RLock()  # 扫描和界面会同时改表
TOTAL, STATS = "总表(自动生成) All", "数量统计 Count"
# 列名：中文 -> 英文。表头写成“型号 Model”，程序里只认中文部分
COLS = {
    "型号": "Model", "容量": "Storage", "颜色": "Color", "国家版本": "Region", "IMEI1": "", "IMEI2": "",
    "序列号": "Serial No.", "录入时间": "Time Added",
}

# 机身颜色代号（DeviceEnclosureColor），按 iCloud“查找”和 macOS 自带的机型图核对，名称取自 support.apple.com/zh-cn/108044
P13 = {1: "石墨色", 2: "银色", 3: "金色", 9: "远峰蓝色", 18: "苍岭绿色"}
UNSURE = "待确认:沙漠色或原色"  # 16 Pro 的 4 和 5，苹果两套图互相矛盾，有真机对照前不猜
C = {
    "7": {1: "黑色", 2: "银色", 3: "金色", 4: "玫瑰金色", 5: "亮黑色", 6: "红色"},
    "8": {1: "深空灰色", 2: "银色", 3: "金色", 6: "红色", 7: "金色", 8: "深空灰色"},
    "8 Plus": {1: "深空灰色", 2: "银色", 3: "金色", 6: "红色"},
    "X": {1: "深空灰色", 2: "银色"},
    "XR": {1: "黑色", 2: "白色", 6: "红色", 7: "黄色", 8: "珊瑚色", 9: "蓝色"},
    "XS": {1: "深空灰色", 2: "银色", 4: "金色"},
    "11": {1: "黑色", 2: "白色", 6: "红色", 7: "黄色", 11: "紫色", 12: "绿色", 17: "紫色", 18: "绿色"},
    "11 Pro": {1: "深空灰色", 2: "银色", 4: "金色", 12: "暗夜绿色", 18: "暗夜绿色"},
    "SE 2": {1: "黑色", 2: "白色", 6: "红色"},
    "SE 3": {1: "午夜色", 2: "星光色", 6: "红色"},
    "12": {1: "黑色", 2: "白色", 6: "红色", 9: "蓝色", 11: "紫色", 12: "绿色", 17: "紫色", 18: "绿色"},
    "12 Pro": {1: "石墨色", 2: "银色", 3: "金色", 9: "海蓝色"},
    "13": {1: "午夜色", 2: "星光色", 4: "粉色", 6: "红色", 9: "蓝色", 18: "绿色"},
    "13 Pro": P13,
    "14": {1: "午夜色", 2: "星光色", 6: "红色", 7: "黄色", 9: "蓝色", 17: "紫色"},
    "14 Pro": {1: "深空黑色", 2: "银色", 3: "金色", 17: "暗紫色"},
    "15": {1: "黑色", 4: "粉色", 7: "黄色", 9: "蓝色", 18: "绿色"},
    "15 Pro": {1: "黑色钛金属", 2: "白色钛金属", 5: "原色钛金属", 9: "蓝色钛金属"},
    "16": {1: "黑色", 2: "白色", 4: "粉色", 9: "群青色", 18: "深青色"},
    "16 Pro": {1: "黑色钛金属", 2: "白色钛金属", 4: UNSURE + "(4)", 5: UNSURE + "(5)"},
    "16e": {1: "黑色", 2: "白色"},
    "17": {1: "黑色", 2: "白色", 9: "青雾蓝色", 17: "薰衣草紫色", 18: "鼠尾草绿色"},
    "Air": {1: "深空黑色", 2: "云白色", 3: "浅金色", 9: "天蓝色"},
    "17 Pro": {2: "银色", 8: "星宇橙色", 9: "深蓝色"},
    "17e": {1: "黑色", 2: "白色", 4: "浅粉色", 6: "浅粉色"},
    "18 Pro": {1: "黑色", 2: "银色", 6: "勃艮第酒红色", 9: "冰川蓝色"},
    "Duo": {2: "星光白色", 9: "夜空色"},
}
# 苹果没有公开的官方对照表，这里是业内通行说法；没收录的直接显示原代码
REGION = {
    "CH": "国行", "LL": "美版", "AM": "美版/加拿大版", "TA": "台版", "J": "日版",
    "KH": "韩版", "HN": "印度版", "VN": "越南版", "MY": "马来西亚版", "PP": "菲律宾版", "B": "英版", "D": "德版",
    "DN": "德/奥/荷版", "ZD": "欧版", "FB": "法版", "NF": "法/比版", "FD": "瑞士/奥地利版", "Y": "西班牙版",
    "T": "意大利版", "TY": "意大利版", "IP": "意大利版", "PO": "葡萄牙版", "PL": "波兰版", "CZ": "捷克版", "GR": "希腊版",
    "RU": "俄版", "RS": "俄版", "TU": "土耳其版", "AE": "阿联酋/海湾版", "AA": "中东版", "AB": "中东版", "AH": "中东版",
    "HB": "以色列版", "C": "加拿大版", "CL": "加拿大版", "VC": "加拿大版", "E": "墨西哥版", "BR": "巴西版", "BZ": "巴西版",
    "LE": "阿根廷版", "LZ": "智利/巴拉圭/乌拉圭版", "LA": "拉美版", "SO": "南非版", "X": "澳版/新西兰版",
}
# 11 到 16 系列里，“中国大陆、香港、澳门”共用的 A 型号，取自 support.apple.com/zh-cn/108044
HKMO = {"iPhone 11": "A2223", "iPhone 11 Pro": "A2217", "iPhone 11 Pro Max": "A2220",
        "iPhone 12": "A2404", "iPhone 12 Pro": "A2408", "iPhone 12 Pro Max": "A2412",
        "iPhone 13": "A2634", "iPhone 13 Pro": "A2639", "iPhone 13 Pro Max": "A2644",
        "iPhone 14": "A2884", "iPhone 14 Plus": "A2888", "iPhone 14 Pro": "A2892", "iPhone 14 Pro Max": "A2896",
        "iPhone 15": "A3092", "iPhone 15 Plus": "A3096", "iPhone 15 Pro": "A3104", "iPhone 15 Pro Max": "A3108",
        "iPhone 16": "A3288", "iPhone 16 Plus": "A3291", "iPhone 16 Pro": "A3294", "iPhone 16 Pro Max": "A3297"}


# 表格内容的英文。颜色取自 support.apple.com/en-us/108044
EN = {
    "黑色": "Black", "白色": "White", "银色": "Silver", "金色": "Gold", "红色": "Red", "蓝色": "Blue", "绿色": "Green",
    "黄色": "Yellow", "紫色": "Purple", "粉色": "Pink", "珊瑚色": "Coral", "深空灰色": "Space Gray", "石墨色": "Graphite",
    "暗夜绿色": "Midnight Green", "海蓝色": "Pacific Blue", "远峰蓝色": "Sierra Blue", "苍岭绿色": "Alpine Green",
    "午夜色": "Midnight", "星光色": "Starlight", "深空黑色": "Space Black", "暗紫色": "Deep Purple",
    "黑色钛金属": "Black Titanium", "白色钛金属": "White Titanium", "蓝色钛金属": "Blue Titanium",
    "原色钛金属": "Natural Titanium", "沙漠色钛金属": "Desert Titanium", "群青色": "Ultramarine", "深青色": "Teal",
    "青雾蓝色": "Mist Blue", "薰衣草紫色": "Lavender", "鼠尾草绿色": "Sage", "玫瑰金色": "Rose Gold", "亮黑色": "Jet Black",
    UNSURE + "(4)": "Unconfirmed: Desert or Natural", UNSURE + "(5)": "Unconfirmed: Desert or Natural",
    "云白色": "Cloud White", "浅金色": "Light Gold", "天蓝色": "Sky Blue", "星宇橙色": "Cosmic Orange", "深蓝色": "Deep Blue",
    "浅粉色": "Soft Pink", "勃艮第酒红色": "Burgundy", "冰川蓝色": "Glacier", "星光白色": "Star White", "夜空色": "Night Sky",
    "国行": "China", "美版": "USA", "美版/加拿大版": "USA/Canada", "港澳版": "Hong Kong/Macao",
    "非港澳版(ZA)": "Not HK/Macao", "非港澳版(ZP)": "Not HK/Macao", "台版": "Taiwan", "日版": "Japan", "韩版": "Korea", "印度版": "India",
    "越南版": "Vietnam", "马来西亚版": "Malaysia", "菲律宾版": "Philippines", "英版": "UK", "德版": "Germany",
    "德/奥/荷版": "Germany/Austria/Netherlands", "欧版": "Europe", "法版": "France", "法/比版": "France/Belgium",
    "瑞士/奥地利版": "Switzerland/Austria", "西班牙版": "Spain", "意大利版": "Italy", "葡萄牙版": "Portugal", "波兰版": "Poland",
    "捷克版": "Czechia", "希腊版": "Greece", "俄版": "Russia", "土耳其版": "Turkey", "阿联酋/海湾版": "UAE/Gulf",
    "中东版": "Middle East", "以色列版": "Israel", "加拿大版": "Canada", "墨西哥版": "Mexico", "巴西版": "Brazil",
    "阿根廷版": "Argentina", "智利/巴拉圭/乌拉圭版": "Chile/Paraguay/Uruguay", "拉美版": "Latin America",
    "南非版": "South Africa", "澳版/新西兰版": "Australia/New Zealand",
    "未知": "Unknown",
}


class NeedTrust(Exception):
    pass


class Denied(Exception):
    pass


class Oops(Exception):
    """给用户看的提示。这里只给代号，中文、英文的说法都在 web/site/words.js。"""


# ---------- 和手机通信（Mac 走系统自带的 usbmuxd，Windows 走苹果驱动） ----------
def recv(s, n):
    b = b""
    while len(b) < n:
        c = s.recv(n - len(b))
        if not c:
            raise ConnectionError("手机断开了")
        b += c
    return b


def mux(msg, s=None):
    if not s:
        with mux_socket() as s:
            return mux(msg, s)
    p = plistlib.dumps({"ClientVersionString": "1", "ProgName": "iphone_scan", "kLibUSBMuxVersion": 3, **msg})
    s.sendall(struct.pack("<4I", 16 + len(p), 1, 8, 1) + p)
    return plistlib.loads(recv(s, struct.unpack("<4I", recv(s, 16))[0] - 16))


def mux_socket():
    if WIN or FAKE:
        return socket.create_connection(("127.0.0.1", FAKE or 27015), 10)
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(10)
    s.connect("/var/run/usbmuxd")
    return s


def connect(dev_id, port):
    s = mux_socket()
    if mux({"MessageType": "Connect", "DeviceID": dev_id, "PortNumber": socket.htons(port)}, s).get("Number") != 0:
        s.close()
        raise ConnectionError("连不上手机")
    return s


def ask(s, **msg):
    p = plistlib.dumps({"Label": "iphone_scan", **msg})
    s.sendall(struct.pack(">I", len(p)) + p)
    return plistlib.loads(recv(s, struct.unpack(">I", recv(s, 4))[0]))


def read_phone(dev_id, udid):
    """返回 (基本信息, 容量字节)；没点信任时抛 NeedTrust。"""
    found = [mux({"MessageType": "ReadPairRecord", "PairRecordID": udid}).get("PairRecordData")]
    if WIN or FAKE:
        for d in (os.path.join(os.environ.get("ProgramData", ""), "Apple", "Lockdown"), os.path.join(CONF, "pair")):
            pc = os.path.join(d, udid + ".plist")
            if os.path.exists(pc):
                with open(pc, "rb") as f:
                    found.append(f.read())
    for rec in filter(None, found):
        try:
            return read_with(dev_id, plistlib.loads(rec))
        except NeedTrust as e:
            if "InvalidHostID" not in str(e):  # 只有“手机不认这份授权”才换下一份
                raise
    if not (WIN or FAKE):  # Mac 系统自己会让手机弹“信任”
        raise NeedTrust
    import pairing  # 网页版的服务器也用本文件，它不需要这个
    s = connect(dev_id, 62078)
    try:
        how, rec = pairing.pair(lambda **k: ask(s, **k), udid, mux({"MessageType": "ReadBUID"}).get("BUID") or "30142955-444094379208051516")
    finally:
        s.close()
    if how != "ok":
        raise Denied if how == "denied" else NeedTrust
    pairing.save(os.path.join(CONF, "pair"), udid, rec)
    mux({"MessageType": "SavePairRecord", "PairRecordID": udid, "PairRecordData": plistlib.dumps(rec), "DeviceID": dev_id})
    return read_with(dev_id, rec)


def read_with(dev_id, rec):
    # 手机用的是自签证书，走的是 USB 线，所以不校验证书
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    ctx.set_ciphers("ALL:@SECLEVEL=0")
    with tempfile.TemporaryDirectory() as d:
        pem = os.path.join(d, "pem")
        with open(pem, "wb") as f:
            f.write(rec["HostCertificate"] + b"\n" + rec["HostPrivateKey"])
        ctx.load_cert_chain(pem)

    s = connect(dev_id, 62078)
    try:
        if error := ask(s, Request="StartSession", HostID=rec["HostID"], SystemBUID=rec["SystemBUID"]).get("Error"):
            raise NeedTrust(error)
        s = ctx.wrap_socket(s)
        get = lambda **k: ask(s, Request="GetValue", **k).get("Value")
        info = get()
        if not info or not info.get("SerialNumber"):
            raise NeedTrust
        size = get(Domain="com.apple.disk_usage", Key="TotalDiskCapacity")
        # 这几项不在全量结果里，要单独问。DeviceColor 只是正面玻璃的颜色，不能当机身颜色
        for k in ("DeviceEnclosureColor", "DeviceHousingColor", "RegulatoryModelNumber"):
            info[k] = get(Key=k)
    finally:
        s.close()
    return info, size


# ---------- 翻译成人话 ----------
def model_names():
    # Windows 没有 macOS 的机型库，用从 Mac 导出的 models.json
    with open(os.path.join(HERE, "models.json"), encoding="utf-8") as f:
        names = json.load(f)
    for f in glob.glob("/System/Library/CoreServices/CoreTypes.bundle/Contents/**/Info.plist", recursive=True):
        with open(f, "rb") as fh:
            types = plistlib.load(fh).get("UTExportedTypeDeclarations", [])
        for t in types:
            codes = t.get("UTTypeTagSpecification", {}).get("com.apple.device-model-code", [])
            for c in [codes] if isinstance(codes, str) else codes:
                if re.match(r"iPhone\d+,\d+$", c) and t.get("UTTypeDescription"):
                    names.setdefault(c, t["UTTypeDescription"].split(" (Model")[0])
    return names


def color_name(model, code):
    base = re.sub(r"^iPhone ", "", model)
    table = C.get(base) or C.get(re.sub(r" (Max|Plus|mini)$", "", base), {})
    return table.get(int(code) if str(code).isdigit() else code, f"待确认 Unconfirmed({code})")


def region_name(model, region, a_number):
    code = region.split("/")[0]
    new = re.match(r"iPhone (17|18|Air|Duo)", model)
    if code in ("ZP", "ZA"):  # 同一个代码，每代卖的地方不同，要看 A 型号
        if a_number and model in HKMO:
            return "港澳版" if a_number == HKMO[model] else f"非港澳版({code})"
        if new and code == "ZP":
            return "待确认:可能东南亚或台湾版(ZP) Unconfirmed: SE Asia/Taiwan?"
        return f"待确认:可能港澳版({code}) Unconfirmed: HK/Macao?"
    if new and code == "X":
        return "待确认:可能澳新或东南亚版(X) Unconfirmed: AU/NZ/SE Asia?"
    return REGION.get(code, f"未收录 Unlisted({region or '-'})")


def capacity(size):
    if not size:
        return "未知"
    gb = min((16, 32, 64, 128, 256, 512, 1024, 2048), key=lambda g: abs(g - size / 1e9))
    return f"{gb // 1024}TB" if gb >= 1024 else f"{gb}GB"


def to_row(raw, names):
    info, size = raw
    model = names.get(info["ProductType"], info["ProductType"])
    body = next((v for k in ("DeviceEnclosureColor", "DeviceHousingColor") if (v := info.get(k)) not in (None, "")), "-")
    return {
        "型号": model,
        "容量": capacity(size),
        "颜色": color_name(model, body),
        "国家版本": region_name(model, info.get("RegionInfo", ""), info.get("RegulatoryModelNumber")),
        "IMEI1": info.get("InternationalMobileEquipmentIdentity", ""),
        "IMEI2": info.get("InternationalMobileEquipmentIdentity2", ""),
        "序列号": info["SerialNumber"],
        "录入时间": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "旧颜色": color_name(model, info.get("DeviceColor", "-")),  # 早先误用正面颜色录的，重插时靠它认出来更正
    }


# ---------- 表格 ----------
def bi(cn, table):
    return f"{cn} {table[cn]}" if table.get(cn) else cn


def is_open(path):
    d, n = os.path.split(path)
    return any(os.path.exists(os.path.join(d, p + x)) for p in ("~$", ".~") for x in (n, n[2:]))


def record(head, row):
    return {str(h): str(c[0]).strip() for h, c in zip(head, row) if h and c[0] is not None}


def same(a, b):
    k = "序列号" if a.get("序列号") and b.get("序列号") else "IMEI1"
    return bool(a.get(k)) and a.get(k) == b.get(k)


def load(ws):
    """读一页任务，返回 (列名, 行)。每格带着格式和坐标，排序后不会错位。"""
    titles = {bi(c, COLS): c for c in COLS}
    head = [titles.get(c.value, c.value) for c in ws[1]]
    for c in COLS:
        if c not in head:
            head.append(c)
            ws.cell(1, len(head), bi(c, COLS))
    rows, in_stats = [], False
    for r in ws.iter_rows(min_row=2, max_col=len(head)):
        in_stats = in_stats or r[0].value == STATS
        # 统计区只占前两列，每次重算；你误写在统计区下面的机器不能丢
        if not any(c.value is not None for c in (r[2:] if in_stats else r)):
            continue
        r = [(c.value, c._style, c.coordinate) for c in r]
        # 手工粘重的合并；自己加的列内容不一样就两行都留着，不替你删
        twin = next((k for k in rows if same(record(head, k), record(head, r))), None)
        if twin and all(h in COLS or not a[0] or not b[0] or a[0] == b[0] for h, a, b in zip(head, twin, r)):
            twin[:] = [a if a[0] not in (None, "") else b for a, b in zip(twin, r)]
        else:
            rows.append(r)
    return head, rows


def order(rec):
    """按型号、容量、颜色排。"""
    size = rec.get("容量", "")
    return ([(0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.findall(r"\d+|\D+", rec.get("型号", ""))],
            int(re.sub(r"\D", "", size) or 0) * (1024 if "TB" in size else 1), rec.get("颜色", ""))


def write(ws, head, rows):
    """同型号排一起，不同型号隔一个空行，最后是数量统计。"""
    rows.sort(key=lambda r: order(record(head, r)))
    if ws.max_row > 1:
        ws.delete_rows(2, ws.max_row)
    y, m, models = 1, head.index("型号"), []
    for r in rows:
        if r[m][0] not in models:
            y += 1 if models else 0  # 换型号，空一行
            models.append(r[m][0])
        y += 1
        for x, (v, style, origin) in enumerate(r, 1):
            cell = ws.cell(y, x)
            if origin and isinstance(v, str) and v.startswith("="):
                v = Translator(v, origin).translate_formula(cell.coordinate)
            cell.value = v
            if style is not None:
                cell._style = style
            if head[x - 1] in ("IMEI1", "IMEI2"):
                cell.number_format = "@"
    ws.freeze_panes = "B2"  # 型号始终可见
    ws.auto_filter.ref = f"A1:{get_column_letter(len(head))}{y}"

    # 用公式统计，你在 Excel 里删掉一台，数量会自己变
    area, top = f"${get_column_letter(m + 1)}$2:${get_column_letter(m + 1)}${y}", y + 2
    stats = [(STATS, "数量 Qty")] + [(n, f'=COUNTIF({area},"{n}")') for n in models if n]
    stats.append(("合计 Total", f"=SUM(B{top + 1}:B{top + len(stats) - 1})" if len(stats) > 1 else 0))
    for i, pair in enumerate(stats):
        for x, v in enumerate(pair, 1):
            ws.cell(top + i, x, v)
    decorate(ws, top)


def task_sheets(wb):
    return [ws for ws in wb if ws.title != TOTAL and bi("序列号", COLS) in [c.value for c in ws[1]]]


_cache = (None, {}, [])


def inventory(path=None):
    """{任务名: [机器]}；文件没变就用上次的结果。"""
    global _cache
    path = path or BOOK
    with lock:
        key = (path, os.stat(path).st_mtime_ns) if os.path.exists(path) else None
        if key != _cache[0]:
            wb, tasks = load_workbook(path) if key else None, {}
            for ws in task_sheets(wb) if wb else []:
                head, rows = load(ws)
                tasks[ws.title] = [record(head, r) for r in rows]
            _cache = (key, tasks, wb.sheetnames if wb else [])
        return _cache[1]


def edit(task, change, path=None):
    """改一个任务页，再重新生成总表。表格正开着时抛 PermissionError。"""
    path = path or BOOK
    with lock:
        if is_open(path):
            raise PermissionError
        if os.path.exists(path):
            wb = load_workbook(path)
        else:
            wb = Workbook()
            wb.remove(wb.active)
        if task not in wb.sheetnames:
            wb.create_sheet(task, 0).append([bi(c, COLS) for c in COLS])
        head, rows = load(wb[task])
        change(head, rows)
        if rows:
            write(wb[task], head, rows)
        else:
            del wb[task]

        everything = []
        for ws in task_sheets(wb):
            head, rows = load(ws)
            everything += [[(r[head.index(c)][0], None, None) for c in COLS] for r in rows]
        if TOTAL in wb.sheetnames:
            del wb[TOTAL]
        total = wb.create_sheet(TOTAL, 0)
        total.append([bi(c, COLS) for c in COLS])
        write(total, list(COLS), everything)
        wb.active = 0
        for ws in wb:  # 同时选中多页时，在 Excel 里改一页会连带改到别的页
            ws.sheet_view.tabSelected = ws is total

        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"  # 先写临时文件再替换，中途断电也不会弄坏原表
        wb.save(tmp)
        finish(wb, tmp)
        os.replace(tmp, path)


def add(new, task, path=None):
    """录入一台。新机返回 None；哪个任务里录过就返回 (任务名, 时间, 更正前的颜色)，不再写。"""
    with lock:
        for name, rows in inventory(path).items():
            for r in rows:
                if same(r, new):
                    was, right = r.get("颜色"), bi(new["颜色"], EN)
                    # 只更正当初读错的；你手改过的、这次也认不准的，都不动
                    fix = was and was != right and (was == bi(new.get("旧颜色"), EN) or was.startswith("待确认")) and "待确认" not in right
                    if fix:
                        def change(head, rows):
                            c = head.index("颜色")
                            for k in rows:
                                if same(record(head, k), new) and k[c][0] == was:
                                    k[c] = (right, *k[c][1:])
                        edit(name, change, path)
                    return name, r.get("录入时间", "未知"), was if fix else ""
        edit(task, lambda head, rows: rows.append([(bi(new[h], EN) if h in new else None, None, None) for h in head]), path)


removed = None  # 刚删掉的一台，给“撤销”用


def delete(task, who, path=None):
    def change(head, rows):
        global removed
        i = next((i for i, r in enumerate(rows) if same(record(head, r), who)), None)
        if i is None:
            raise LookupError
        removed = task, {h: (v, None, at) for h, (v, _, at) in zip(head, rows.pop(i))}
    with lock:
        if task not in inventory(path):
            raise LookupError
        edit(task, change, path)


def undo(path=None):
    global removed
    with lock:
        if not removed:
            raise LookupError
        task, row = removed

        def change(head, rows):
            for h in row:  # 整页删空过的话，自己加的列也要补回来
                if h and h not in head:
                    head.append(h)
            rows.append([row.get(h, (None, None, None)) for h in head])
        edit(task, change, path)
        removed = None
        return record(row, row.values())


FONT = "Microsoft YaHei"  # 微软雅黑：Windows 自带，Mac 版 Excel 也自带


def decorate(ws, top):
    """排版。top 是数量统计的第一行。你自己标的底色、字的颜色和粗细都保留。"""
    line = Side(style="thin", color="D9DEE5")
    ws.sheet_view.showGridLines = False
    for row in ws.iter_rows(max_row=ws.max_row):
        y, stats = row[0].row, row[0].row >= top
        cells = row[:2] if stats else row
        if not any(c.value is not None for c in cells):
            ws.row_dimensions[y].height = 10  # 型号之间的空行
            continue
        title, total = y in (1, top), stats and y == ws.max_row
        ws.row_dimensions[y].height = 28 if title else 22
        for c in cells:
            old = c.font
            c.font = Font(name=FONT, size=11, bold=title or total or old.b, italic=old.i, strike=old.strike, u=old.u, color="FFFFFF" if title else old.color)
            c.alignment = Alignment(horizontal="left" if c.column == 1 else "center", vertical="center", indent=c.column == 1)
            c.border = Border(line, line, line, line)
            if title or total:
                c.fill = PatternFill("solid", fgColor="1F4E78" if title else "E8EEF5")
    for col in ws.columns:
        longest = max(sum(2 if ord(ch) > 255 else 1 for ch in str(c.value or "")) for c in col if not str(c.value).startswith("="))
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(48, longest * 1.15 + 5)
    # 打印：横向 A4，一页宽，每页都有表头
    ws.page_setup.orientation, ws.page_setup.paperSize = "landscape", 9
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.print_title_rows, ws.print_options.horizontalCentered = "1:1", True
    ws.page_margins.left = ws.page_margins.right = 0.4


def finish(wb, path):
    """openpyxl 做不到的两件事：公式旁边存好算出的数，微信预览、Windows 受保护视图里才看得到；去掉 IMEI 格子的绿色小三角。"""
    with zipfile.ZipFile(path) as z:
        parts = [(i, z.read(i)) for i in z.infolist()]
    sheets = {f"xl/worksheets/sheet{i}.xml": ws for i, ws in enumerate(wb.worksheets, 1)}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for info, data in parts:
            ws = sheets.get(info.filename)
            if ws in task_sheets(wb) or ws is not None and ws.title == TOTAL:
                x, total = data.decode("utf-8"), 0
                for (c,) in ws.iter_rows(min_col=2, max_col=2):
                    v = str(c.value)
                    m = re.fullmatch(r'=COUNTIF\(\$([A-Z]+)\$2:\$[A-Z]+\$(\d+),"(.*)"\)', v)
                    if m:
                        n = sum(ws[f"{m[1]}{y}"].value == m[3] for y in range(2, int(m[2]) + 1))
                        total += n
                    elif v.startswith("=SUM(B") and ws.cell(c.row, 1).value == "合计 Total":
                        n = total
                    else:
                        continue
                    x = re.sub(rf'(<c r="{c.coordinate}"[^>]*><f>[^<]*</f>)<v ?(?:/>|></v>)', rf"\g<1><v>{n}</v>", x)
                mark = f'<ignoredErrors><ignoredError sqref="A1:{get_column_letter(ws.max_column)}{ws.max_row}" numberStoredAsText="1"/></ignoredErrors>'
                data = re.sub(r"(?=<(?:drawing|legacyDrawing|tableParts)\b|</worksheet>)", mark, x, count=1).encode("utf-8")
            z.writestr(info, data)


MARK = "iphone-intake"  # 记在导出文件里；你在 Excel 里存过之后会变成你的名字


def export_path(task, path=None):
    name = re.sub(r'[<>:"/\\|?*]', "_", task).strip(" .") or "_"
    return os.path.join(os.path.dirname(path or BOOK), "导出的表格", name + ".xlsx")


def export(task, path=None):
    """把一个任务单独存成同名表格，返回位置。库存表本身不动。"""
    path = path or BOOK
    with lock:
        if task not in inventory(path):
            raise Oops("emptyTask")
        out = export_path(task, path)
        if os.path.exists(out):
            if os.path.getmtime(out) >= os.path.getmtime(path):
                return out  # 库存没变过，不用重出
            if is_open(out):
                raise PermissionError
            old = load_workbook(out)
            if old.properties.lastModifiedBy != MARK:  # 你改过的不覆盖，换个名字留着
                os.replace(out, f"{out[:-5]} 旧版 {datetime.now():%m-%d %H%M%S}.xlsx")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        wb = load_workbook(path)
        for ws in list(wb):
            if ws.title != task:
                del wb[ws.title]
        wb.active = 0
        wb[task].sheet_view.tabSelected = True
        wb.properties.lastModifiedBy = MARK
        tmp = out + ".tmp"
        wb.save(tmp)
        finish(wb, tmp)
        os.replace(tmp, out)
        return out


# ---------- 扫描 ----------
live = {}     # 插着的手机：udid -> {state, text, row, t}
last = {}     # 最近录入的一台，拔掉后界面继续显示
problem = ""  # 整体故障，比如系统服务连不上
task = None   # 正在录的任务；没有任务时插手机只看不录


def say(udid, state, text, row=None, arg=""):
    """更新界面状态；同一状态不重复刷屏。text 是文字的代号，说法在 web/site/words.js。"""
    old = live.get(udid, {})
    if (old.get("state"), old.get("text")) != (state, text):
        live[udid] = {"state": state, "text": text, "arg": arg, "row": row, "t": time.time()}
        print(text, *([row[k] for k in ("型号", "容量", "颜色", "国家版本")] if row else []), flush=True)


def scan_once(names):
    global last
    found = mux({"MessageType": "ListDevices"})["DeviceList"]
    devs = {d["Properties"]["SerialNumber"]: d["DeviceID"] for d in found if d["Properties"]["ConnectionType"] == "USB"}
    for udid in live.keys() - devs.keys():
        del live[udid]
    for udid, dev_id in devs.items():
        old = live.get(udid, {}).get("state")
        if old in ("done", "dup", "skip", "removed", "denied") or old == "look" and not task:
            continue
        if udid not in live:
            say(udid, "reading", "reading")
        try:
            raw = read_phone(dev_id, udid)
            if raw[0].get("DeviceClass") != "iPhone":
                say(udid, "skip", "skip")
                continue
            row = to_row(raw, names)
            shown = {k: bi(v, EN) for k, v in row.items() if k in COLS}
            with lock:
                if not task:
                    old = next(((n, r) for n, rows in inventory().items() for r in rows if same(r, row)), None)
                    say(udid, "look", "lookDup" if old else "look", shown, old[0] if old else "")
                    continue
                try:
                    first = add(row, task)
                except PermissionError:
                    say(udid, "busy", "busy", shown)
                    continue
                if first:
                    text = "fixed" if first[2] else "dup"
                    say(udid, "dup", text, {**shown, "录入时间": first[1], "任务": first[0], "原颜色": first[2]})
                else:
                    say(udid, "done", "done", shown)
            last = live[udid]
        except NeedTrust:
            say(udid, "trust", "trust")
        except Denied:
            say(udid, "denied", "denied")
        except Exception as e:  # 一台出错不能让整个程序停下
            if live[udid]["state"] != "error":
                print(repr(e))
            say(udid, "error", "error")


def scan_forever():
    global problem
    names = model_names()
    while True:
        try:
            scan_once(names)
            problem = ""
        except Exception as e:
            if not problem:
                print(repr(e), flush=True)
            problem = "driver" if WIN else "usb"
        time.sleep(1.5)


# ---------- 界面 ----------
def state(lang="zh"):
    phones, error = sorted(live.copy().values(), key=lambda p: -p["t"]), problem
    try:
        tasks = inventory()
    except Exception as e:
        tasks, error = _cache[1], "unreadable"
        print(repr(e), flush=True)
    rows = sorted(({**r, "任务": n} for n, rs in tasks.items() for r in rs), key=order)
    names = sorted(tasks, key=lambda n: max(r.get("录入时间", "") for r in tasks[n]) if tasks[n] else "", reverse=True)
    day = datetime.now().strftime("%m-%d")
    fresh = next(n for n in ((f"{day} Batch {i}" if lang == "en" else f"{day} 第{i}批") for i in range(1, 9999)) if n not in tasks)
    return {"app": "phonescan", "version": VERSION, "lang": saved_lang(), "guided": os.path.exists(os.path.join(CONF, "guided")), "win": WIN, "phones": phones, "last": last, "rows": rows, "problem": error, "task": task, "tasks": names, "suggest": fresh, "book": BOOK if os.path.exists(BOOK) else "", "files": {n: export_path(n) for n in tasks},
            "server": bool(SERVER), "sync": cloud.show() if cloud else {}}


def saved_lang():
    """界面里选过的优先，其次是安装时选的；都没有就由界面看系统语言。"""
    for f in (os.path.join(CONF, "lang"), os.path.join(os.path.dirname(sys.executable), "lang")):
        try:
            with open(f, encoding="ascii") as fh:
                if (v := fh.read().strip()) in ("zh", "en"):
                    return v
        except (OSError, ValueError):
            pass
    return ""


def begin(name, create):
    global task, last
    name = re.sub(r"[\[\]:*?/\\\x00-\x1f]", " ", str(name)).strip(" '")[:31].strip()
    with lock:
        old = inventory()
        if create and not name:
            raise Oops("needName")
        if create and name.lower() in [n.lower() for n in [*_cache[2], TOTAL]]:
            raise Oops("sameName")
        if not create and name not in old:
            raise Oops("noTask")
        task, last = name, {}


def act(path, d):
    """界面上的操作。"""
    global task, last
    if path == "/lang":
        if d["lang"] not in ("zh", "en"):
            raise Oops("other")
        os.makedirs(CONF, exist_ok=True)
        with open(os.path.join(CONF, "lang"), "w", encoding="ascii") as f:
            f.write(d["lang"])
    elif path == "/guided":  # 看过引导了，下次打开不再自动出来
        os.makedirs(CONF, exist_ok=True)
        open(os.path.join(CONF, "guided"), "w").close()
    elif path == "/front":  # 又双击了一次图标：把已经开着的窗口拿到前面
        if window:
            window.restore()
            window.show()
    elif path == "/driver":  # 只有 Windows 用得到；会弹一次系统的“是否允许”
        import ctypes
        script = os.path.join(HERE, "driver.ps1")
        if ctypes.windll.shell32.ShellExecuteW(None, "runas", "powershell.exe", f'-NoProfile -ExecutionPolicy Bypass -File "{script}" -Show', None, 1) <= 32:
            raise Oops("driverNo")
    elif path in ("/open", "/show"):
        if not os.path.exists(BOOK):
            raise Oops("noBook")
        book = export(d["task"]) if d.get("task") else BOOK
        if path == "/show":  # 打开所在文件夹，并选中表格
            subprocess.Popen(f'explorer /select,"{book}"') if WIN else subprocess.run(["open", "-R", book])
        else:
            os.startfile(book) if WIN else subprocess.run(["open", book])
    elif path == "/begin":
        begin(d["name"], d["create"])
    elif path == "/finish":
        with lock:  # 等正在写的那台写完
            done, task = task, None
            if done in inventory():
                try:
                    export(done)
                except PermissionError:
                    pass  # 同名表格正开着；点“看表格文件”时会再出一次，并提醒先关掉
    elif path == "/delete":
        delete(d["task"], d)
        if cloud:
            cloud.deleted(d)
        for p in live.values():  # 还插着的不能马上又录回去
            if p["row"] and same(p["row"], d):
                p.update(state="removed", text="removed", t=time.time())
        if last and same(last["row"], d):
            last = {}
    elif path == "/login":
        if error := cloud.login(d["name"], d["password"]) if cloud else "noServer":
            raise Oops(error)
    elif path in ("/logout", "/upload"):
        if cloud:
            cloud.logout() if path == "/logout" else cloud.upload_old()
    elif path == "/undo":
        back = undo()
        for p in live.values():
            if p["row"] and same(p["row"], back):
                p.update(state="done", text="restored", t=time.time())


class Server(ThreadingHTTPServer):
    allow_reuse_address = not WIN  # Windows 上开着它，程序能重复启动，两个会抢着写表


class Web(BaseHTTPRequestHandler):
    def reply(self, body, kind="application/json", code=200, keep="no-store"):
        self.send_response(code)
        self.send_header("Content-Type", kind + ("" if kind.startswith(("image", "font")) else "; charset=utf-8"))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", keep)
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):  # 只认本机地址，防止别的网页偷看库存
        ok = self.headers.get("Host") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")
        if not ok:
            self.reply(b"{}", code=403)
        return ok

    def do_GET(self):
        if not self.allowed():
            return
        path, _, query = self.path.partition("?")
        kind = KINDS.get(os.path.splitext(path)[1])
        if path == "/":
            with open(os.path.join(SITE, "index.html"), "rb") as f:
                self.reply(f.read().replace(b"<html ", b"<html data-app ", 1), "text/html")
        elif kind and re.fullmatch(r"(/p)?/[\w.-]+", path) and os.path.isfile(SITE + path):
            with open(SITE + path, "rb") as f:
                self.reply(f.read(), kind, keep="max-age=3600" if kind.startswith(("image", "font")) else "no-store")
        elif path == "/state":
            self.reply(json.dumps(state("en" if query == "lang=en" else "zh"), ensure_ascii=False).encode())
        else:
            self.reply(b"{}", code=404)

    def do_POST(self):
        if not self.allowed():
            return
        # 自定义请求头：别的网站发不出来
        if self.path not in ("/open", "/show", "/begin", "/finish", "/delete", "/undo", "/lang", "/guided", "/front", "/driver", "/login", "/logout", "/upload") or not self.headers.get("X-App"):
            self.reply(b"{}", code=404)
            return
        error = ""
        try:
            act(self.path, json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}"))
        except PermissionError:
            error = "locked"
        except LookupError:
            error = "gone"
        except Oops as e:
            error = str(e)
        except Exception as e:
            print(repr(e), flush=True)
            error = "other"
        self.reply(json.dumps({"error": error}, ensure_ascii=False).encode())

    def log_message(self, *a):
        pass


window = cloud = None


def post(port, path):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", b"{}", {"X-App": "1"})
    urllib.request.urlopen(req, timeout=3).close()


def running():
    """已经开着一个识机了吗？"""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/state", timeout=3) as r:
            return json.load(r).get("app") == "phonescan"
    except (OSError, ValueError):
        return False


def room():
    """屏幕上放得下多大的窗口（扣掉任务栏）。小屏笔记本放不下，就直接最大化。"""
    if not WIN:
        return 1240, 860  # Mac 系统自己会收
    import ctypes
    from ctypes import wintypes
    r, user = wintypes.RECT(), ctypes.windll.user32
    user.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)
    k = (user.GetDpiForSystem() or 96) / 96  # 系统放大 125%、150% 时，能放的更小
    return int((r.right - r.left) / k), int((r.bottom - r.top) / k)


def main():
    global PORT, window, cloud
    if getattr(sys, "frozen", False):  # 没有黑框，出错信息写进文件，方便查
        os.makedirs(CONF, exist_ok=True)
        sys.stdout = sys.stderr = open(os.path.join(CONF, "log.txt"), "w", encoding="utf-8")
    try:
        server = Server(("127.0.0.1", PORT), Web)
    except OSError:
        if running():
            post(PORT, "/front")
            return
        server = Server(("127.0.0.1", 0), Web)  # 这个号被别的软件占了，换一个
        PORT = server.server_address[1]
    url = f"http://127.0.0.1:{PORT}"
    if SERVER:
        from sync import Sync
        cloud = Sync(SERVER, CONF, inventory, COLS, VERSION)
        threading.Thread(target=cloud.forever, daemon=True).start()
    threading.Thread(target=scan_forever, daemon=True).start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(APP, VERSION, url, flush=True)
    if "--no-window" not in sys.argv:
        try:
            import webview
            if WIN:  # 任务栏上用自己的图标，不和别的程序叠在一起
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PhoneScan.App")
            w, h = room()
            window = webview.create_window(APP, url, width=min(1240, w), height=min(860, h), maximized=w < 1240 or h < 860, min_size=(820, 600), text_select=True)
            menu = {} if saved_lang() == "en" else {
                "cocoa.menu.about": "关于", "cocoa.menu.services": "服务", "cocoa.menu.view": "显示", "cocoa.menu.edit": "编辑", "cocoa.menu.hide": "隐藏",
                "cocoa.menu.hideOthers": "隐藏其他", "cocoa.menu.showAll": "全部显示", "cocoa.menu.quit": "退出", "cocoa.menu.fullscreen": "进入全屏幕",
                "cocoa.menu.cut": "剪切", "cocoa.menu.copy": "拷贝", "cocoa.menu.paste": "粘贴", "cocoa.menu.selectAll": "全选"}
            webview.start(gui="edgechromium" if WIN else None, localization=menu)
            return
        except Exception as e:  # 电脑缺窗口组件时也要能用
            print("窗口打不开，改用浏览器", repr(e), flush=True)
            webbrowser.open(url)
    threading.Event().wait()


def test():
    names = model_names()
    for product, model in {"iPhone14,3": "iPhone 13 Pro Max", "iPhone12,8": "iPhone SE 2", "iPhone19,4": "iPhone Duo"}.items():
        assert names[product] == model, names[product]
    # 系统认识的每个“机型+颜色代号”，都要能翻译出来
    assert color_name("iPhone 13 Pro Max", "1") == "石墨色" and color_name("iPhone 12 mini", "17") == "紫色"
    assert "待确认" in color_name("iPhone 99", "5") and "待确认" in color_name("iPhone 17 Pro", "#abc")
    base = {"ProductType": "iPhone14,3", "SerialNumber": "S", "RegionInfo": "LL/A", "DeviceColor": "1"}   # 真机读数：金色 13 Pro Max
    assert to_row(({**base, "DeviceEnclosureColor": "3"}, 256e9), names)["颜色"] == "金色"
    assert to_row(({**base, "DeviceEnclosureColor": None, "DeviceHousingColor": "3"}, 256e9), names)["颜色"] == "金色"
    assert "待确认" in to_row((base, 256e9), names)["颜色"], "读不到机身颜色时不能拿正面颜色顶替"
    assert "待确认" in color_name("iPhone 16 Pro Max", "4") and "待确认" in color_name("iPhone 16 Pro", "5")
    assert not set(HKMO) - set(names.values()), set(HKMO) - set(names.values())
    for m, r, a, want in [("iPhone 14", "ZP/A", "A2884", "港澳版"), ("iPhone 14", "ZP/A", "A2882", "非港澳版(ZP)"), ("iPhone 14", "ZP/A", None, "待确认"),
                          ("iPhone 17", "ZP/A", "A1", "待确认"), ("iPhone XR", "ZA/A", "A1", "待确认"), ("iPhone 14", "CH/A", "A2884", "国行"), ("iPhone 14", "QQ/A", "", "未收录")]:
        assert region_name(m, r, a).startswith(want), (m, r, a)
    assert [capacity(x) for x in (63.9e9, 128e9, 1024e9, None)] == ["64GB", "128GB", "1TB", "未知"]
    shown = [n for t in C.values() for n in t.values()] + list(REGION.values())
    assert not [n for n in shown if n not in EN], "有名称缺英文"
    with open(os.path.join(SITE, "words.js"), encoding="utf-8") as f:  # 程序会给出的每个代号，界面都要有中英文
        ui = f.read()
    codes = """reading skip look lookDup busy fixed dup done trust denied error removed restored driver usb unreadable
        emptyTask noBook needName sameName noTask locked gone other driverNo
        wrong off tooMany noServer fresh login full""".split()
    assert not [c for c in codes if not re.search(rf'^  {c}: \["[^"]+', ui, re.M)], "有提示缺说法"
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "iPhone库存.xlsx")
        mk = lambda sn, m, g, imei="": {"型号": m, "容量": g, "颜色": "石墨色", "国家版本": "美版", "IMEI1": imei or "0" + sn, "IMEI2": "", "序列号": sn, "录入时间": "t1"}
        serials = lambda ws: [c.value for c in ws["G"]][1:]
        assert add(mk("A", "iPhone 13", "1TB"), "一", p) is None and add(mk("B", "iPhone 13", "256GB"), "一", p) is None
        wb = load_workbook(p); ws = wb["一"]
        ws["I1"], ws["I3"] = "售价", "=J3*2"
        ws["A20"], ws["G20"] = "iPhone 8", "D"                       # 误写在统计区下面的机器
        ws["A30"], ws["G30"] = "iPhone 13", "A"                      # 粘重的：合并
        ws["A31"], ws["G31"], ws["I31"] = "iPhone 13", "B", 5        # 第一行没填售价：补进第一行
        ws["A32"], ws["G32"], ws["I32"] = "iPhone 13", "B", 6        # 售价冲突：保留
        ws["A33"], ws["E33"] = "iPhone 15", "777"                    # 手填、只有 IMEI
        wb.create_sheet("我的页")["A1"] = "别动"; wb.save(p)
        assert add(mk("C", "iPhone 8", "64GB"), "二", p) is None
        assert add(mk("A", "iPhone 13", "1TB"), "二", p) == ("一", "t1", "")       # 跨任务查重
        assert add(mk("E", "iPhone 15", "128GB", "777"), "二", p) == ("一", "未知", "")
        gold = {**mk("H", "iPhone 13 Pro", "1TB"), "颜色": "金色", "旧颜色": "石墨色"}
        q = os.path.join(d, "q.xlsx")
        colors = lambda: [[c.value for c in load_workbook(q)[n]["C"]][1:3] for n in ("一", TOTAL)]
        add(mk("H", "iPhone 13 Pro", "1TB"), "一", q)
        assert add({**gold, "颜色": "待确认 Unconfirmed(-)"}, "二", q)[2] == "" and colors() == [["石墨色 Graphite", None]] * 2
        assert add(gold, "二", q)[2] == "石墨色 Graphite" and colors() == [["金色 Gold", None]] * 2 and list(inventory(q)) == ["一"]
        assert add(gold, "二", q)[2] == ""
        edit("一", lambda h, rows: rows[0].__setitem__(2, ("待确认 Unconfirmed", None, None)), q)
        assert add(gold, "二", q)[2] == "待确认 Unconfirmed" and colors()[0][0] == "金色 Gold"
        edit("一", lambda h, rows: rows[0].__setitem__(2, ("换壳红", None, None)), q)
        assert add(gold, "二", q)[2] == "" and colors()[0][0] == "换壳红"            # 手改过的不动
        assert add(mk("F", "iPhone 8", "64GB"), "一", p) is None
        ws = load_workbook(p, data_only=True)["一"]
        assert [ws.cell(y, 2).value for y in range(12, 16)] == [2, 3, 1, 6]      # 不用 Excel 算，数量也在
        wb = load_workbook(p); ws = wb["一"]
        assert ws["A2"].font.name == FONT and ws["E3"].number_format == "@"
        assert wb.sheetnames[:3] == [TOTAL, "二", "一"] and wb["我的页"]["A1"].value == "别动"
        assert [s.title for s in wb if s.sheet_view.tabSelected] == [TOTAL]
        assert serials(ws)[:8] == ["D", "F", None, "B", "B", "A", None, None], serials(ws)
        assert [(ws.cell(y, 9).value) for y in (5, 6, 7)] == [6, 5, "=J7*2"]  # 没填容量的那行排前面
        assert [c.value for c in ws["A"]][10:] == [STATS, "iPhone 8", "iPhone 13", "iPhone 15", "合计 Total"]
        assert ws["B12"].value == '=COUNTIF($A$2:$A$9,"iPhone 8")' and ws["B15"].value == "=SUM(B12:B14)"
        assert ws["A1"].value == "型号 Model" and ws["C3"].value == "石墨色 Graphite" and ws["E3"].value == "0F"
        assert sorted(x for x in serials(wb[TOTAL]) if x) == ["A", "B", "B", "C", "D", "F"]
        out = export("一", p)                                         # 单独导出：同名、只有这一批、总库存不动
        one = load_workbook(out, data_only=True)
        assert os.path.basename(out) == "一.xlsx" and one.sheetnames == ["一"] and serials(one["一"]) == serials(ws) and one["一"]["B15"].value == 6
        assert load_workbook(p).sheetnames[:3] == [TOTAL, "二", "一"] and os.path.basename(export_path('a/b:"c".', p)) == "a_b__c_.xlsx"
        os.utime(out, (1, 1)); export("一", p)
        assert len(os.listdir(os.path.dirname(out))) == 1               # 没改过的直接更新
        one = load_workbook(out); one.properties.lastModifiedBy = "我"; one.save(out); os.utime(out, (1, 1)); export("一", p)
        assert len(os.listdir(os.path.dirname(out))) == 2               # 你改过的留着旧版
        delete("一", {"序列号": "A"}, p)
        assert "A" not in serials(load_workbook(p)["一"]) + serials(load_workbook(p)[TOTAL])
        undo(p)
        ws = load_workbook(p)["一"]
        assert serials(ws)[5] == "A" and ws["I7"].value == "=J7*2"
        delete("二", {"序列号": "C"}, p)                              # 删空的任务，整页去掉，还能撤销
        assert "二" not in load_workbook(p).sheetnames
        assert undo(p)["序列号"] == "C" and serials(load_workbook(p)["二"])[0] == "C"
        open(os.path.join(d, "~$iPhone库存.xlsx"), "w").close()
        try:
            add(mk("Z", "iPhone 8", "64GB"), "一", p)
        except PermissionError:
            pass
        else:
            assert False, "表格开着时不能写"
    print("自检通过")


if __name__ == "__main__":
    try:
        test() if "--test" in sys.argv else main()
    except KeyboardInterrupt:
        print("\n已停止")
