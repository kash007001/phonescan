"""走一遍完整流程：python packaging/walk.py 程序端口 假手机端口 表格目录。程序和假手机要先开着。"""
import json, os, socket, sys, time, urllib.request
from openpyxl import load_workbook

app, fake, home = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]


def state(q=""):
    return json.load(urllib.request.urlopen(f"http://127.0.0.1:{app}/state{q}", timeout=20))


def post(path, **d):
    r = urllib.request.Request(f"http://127.0.0.1:{app}{path}", json.dumps(d).encode(), {"X-App": "1"})
    return json.load(urllib.request.urlopen(r, timeout=20))["error"]


def tell(cmd):
    with socket.create_connection(("127.0.0.1", fake), 5) as s:
        s.sendall(cmd.encode() + b"\n"); assert s.recv(9) == b"ok"


def until(code):
    end = time.time() + 12
    while time.time() < end:
        p = state()["phones"]
        if (p[0]["text"] if p else "") == code:
            return p[0] if p else None
        time.sleep(.3)
    raise SystemExit(f"等不到 {code}，现在是 {state()['phones']} {state()['problem']}")


assert state()["app"] == "phonescan" and state()["problem"] == ""
assert "Batch 1" in state("?lang=en")["suggest"] and "第1批" in state()["suggest"]
tell("plug 0"); until("trust"); tell("deny"); until("denied"); print("点了不信任：有提示")
tell("unplug"); until(""); tell("plug 0"); until("trust"); tell("trust")
assert until("look")["row"]["颜色"] == "金色 Gold"; print("点信任后读出：只看不录")
assert post("/begin", name="", create=True) == "needName"
assert post("/begin", name="测试 A", create=True) == ""
row = until("done")["row"]; print("录入", {k: row[k] for k in ("型号", "容量", "颜色", "国家版本")})
assert (row["型号"], row["容量"], row["国家版本"]) == ("iPhone 13 Pro Max", "256GB", "美版 USA")
tell("unplug"); until(""); tell("plug 0"); until("dup"); print("重插：不重复录，也不用再点信任")
for i in (1, 2):
    tell("unplug"); until(""); tell(f"plug {i}"); until("trust"); tell("trust"); until("done")
assert post("/begin", name="测试 a", create=True) == "sameName"
assert post("/delete", task="测试 A", 序列号="FAKESERIAL2") == "" and len(state()["rows"]) == 2
assert post("/undo") == "" and len(state()["rows"]) == 3; print("删除、撤销正常")
assert post("/finish") == ""
for f in ("iPhone库存.xlsx", os.path.join("导出的表格", "测试 A.xlsx")):
    wb = load_workbook(os.path.join(home, f), data_only=True)
    ws = wb["测试 A"]
    serials = [c.value for c in ws["G"]][1:]
    assert sorted(x for x in serials if x) == [f"FAKESERIAL{i}" for i in range(3)], serials
    assert [r[1].value for r in ws if r[0].value == "合计 Total"] == [3]
print("表格和同名导出都对，合计 3 台")
assert post("/lang", lang="en") == "" and state()["lang"] == "en" and post("/lang", lang="zh") == ""
assert not state()["guided"] and post("/guided") == "" and state()["guided"]

# 界面文件都在、类型对（类型错了窗口会一片白）
for f, kind in {"/": "text/html", "/app.js": "text/javascript", "/words.js": "text/javascript", "/phones.js": "text/javascript", "/style.css": "text/css", "/hanken.woff2": "font/woff2", "/logo.png": "image/png", "/p/tri-e0bf92.webp": "image/webp"}.items():
    with urllib.request.urlopen(f"http://127.0.0.1:{app}{f}", timeout=20) as r:
        body = r.read()
        assert r.headers["Content-Type"].startswith(kind) and len(body) > 500, (f, r.headers["Content-Type"], len(body))
        assert f != "/" or b"<html data-app " in body
print("新界面齐全")

if len(sys.argv) > 4:  # 登录和同步：真的传到一个网页服务器
    def web(path, token="", body=None):
        h = {"X-App": "1", **({"Authorization": "Bearer " + token} if token else {})}
        return json.load(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{sys.argv[4]}{path}", None if body is None else json.dumps(body).encode(), h), timeout=20))
    first, pw = open(sys.argv[5]).read().strip(), "walk-Pass-1"
    assert post("/login", name="tester", password=first) == "fresh" and post("/login", name="tester", password="no") == "wrong"
    web("/api/password", web("/api/login", body={"name": "tester", "password": first, "app": True})["token"], {"old": first, "new": pw})
    assert state()["server"] and post("/login", name="tester", password=pw) == "" and state()["sync"]["old"] == 3
    token = web("/api/login", body={"name": "tester", "password": pw, "app": True})["token"]

    def wait(n):
        end = time.time() + 12
        while len(web("/api/state", token)["rows"]) != n:
            assert time.time() < end, (n, state()["sync"]); time.sleep(.3)
    time.sleep(3); wait(0); print("登录前的不会自己传")
    assert post("/upload") == ""; wait(3)
    assert post("/delete", task="测试 A", 序列号="FAKESERIAL2") == ""; wait(2)
    assert post("/undo") == ""; wait(3)
    assert post("/logout") == "" and state()["sync"]["user"] == ""; print("登录、上传、删除、撤销都同步到网页")
print("全部通过")
