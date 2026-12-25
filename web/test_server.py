"""server.py 的自检：真的开一个服务，用网络请求走一遍。"""
import http.client, io, json, os, re, sqlite3, sys, tempfile, threading
from datetime import datetime
from openpyxl import load_workbook
s = sys.modules["__main__"]


def run():
    with tempfile.TemporaryDirectory() as home:
        s.open_db(home)
        server = s.ThreadingHTTPServer(("127.0.0.1", 0), s.Web)
        threading.Thread(target=server.serve_forever, daemon=True).start()

        def call(path, body=None, jar=None, ip="1.1.1.1", raw=False, **head):
            c = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=30)
            h = {"X-Real-IP": ip, **({"X-App": "1", "Origin": s.ORIGIN} if body is not None else {}), **{k.replace("_", "-"): v for k, v in head.items()}}
            if jar and jar.get("c"):
                h["Cookie"] = jar["c"]
            c.request("GET" if body is None else "POST", path, None if body is None else body if isinstance(body, bytes) else json.dumps(body), {k: v for k, v in h.items() if v is not None})
            r = c.getresponse()
            data = r.read()
            if jar is not None and r.getheader("Set-Cookie"):
                assert all(x in r.getheader("Set-Cookie") for x in ("HttpOnly", "Secure", "SameSite=Strict", "Path=/"))
                jar["c"] = r.getheader("Set-Cookie").split(";")[0]
            return r.status, (data, r) if raw else json.loads(data)

        def enter(name, pw, new=None, ip="1.1.1.1"):
            jar = {}
            code, d = call("/api/login", {"name": name, "password": pw}, jar, ip)
            assert code == 200, d
            if new:
                assert d["fresh"] and call("/api/state", jar=jar) == (403, {"error": "fresh"}), "没改初始密码前什么都看不到"
                assert call("/api/password", {"old": pw, "new": new}, jar)[0] == 200
            return jar

        phone = lambda sn, color="3", **k: {"info": {"DeviceClass": "iPhone", "ProductType": "iPhone14,3", "SerialNumber": sn, "RegionInfo": "LL/A", "DeviceEnclosureColor": color,
                                                     "InternationalMobileEquipmentIdentity": "35" + sn, **k}, "size": 1e12, "task": "第1批", "tz": -480}
        rows = lambda jar, q="": call("/api/state" + q, jar=jar)[1]["rows"]

        boss = enter("BOSS01", s.new_user("boss01", 1)["password"], "boss-Pass-1")
        # 每个网页文件地址都带同一个版本号，更新后浏览器不会还用旧的
        seen, todo = set(), ["/"]
        while todo:
            code, (body, r) = call(todo.pop(), raw=True)
            assert code == 200 and (r.getheader("Cache-Control") == "no-cache" or "immutable" in r.getheader("Cache-Control"))
            links = re.findall(rb"""["'(]\.?(/[\w.-]+\.(?:js|css|woff2|png)[^"')]*)["')]""", body) if b"\0" not in body else []
            todo += [u for u in {x.decode() for x in links} - seen]
            seen |= {x.decode() for x in links}
        assert {u.split("?")[0] for u in seen} >= {"/app.js", "/web.js", "/reader.js", "/words.js", "/phones.js", "/style.css"}, seen
        assert len({u.partition("?v=")[2] for u in seen}) == 1 and all("?v=" in u for u in seen), seen
        # ① 管理员开用户，对方能登录
        a, b = (call("/api/users/new", {"name": n}, boss)[1] for n in ("alice", "小明"))
        assert call("/api/users/new", {"name": "ALICE"}, boss)[1] == {"error": "sameUser"} and call("/api/users/new", {"name": "a b"}, boss)[1] == {"error": "badName"}
        ja, jb = enter("Alice", a["password"], "alice-Pass-1"), enter("小明", b["password"], "ming-Pass-1")
        assert call("/api/login", {"name": "alice", "password": a["password"]}, ip="7.7.7.7")[0] == 403, "旧密码作废"
        for bad in ("short", "alice-Pass-1", "88888888", "aaaaaaaaaa"):
            assert call("/api/password", {"old": "alice-Pass-1", "new": bad}, ja)[0] == 400
        # ② 录一台马上看到；重复不再录；没任务只看不录
        r = call("/api/scan", phone("S1"), ja)[1]
        assert r["result"] == "done" and (r["row"]["型号"], r["row"]["容量"], r["row"]["颜色"], r["row"]["国家版本"]) == ("iPhone 13 Pro Max", "1TB", "金色 Gold", "美版 USA"), r
        v = call("/api/state", jar=ja)[1]
        assert len(v["rows"]) == 1 and v["rows"][0]["任务"] == "第1批" and call("/api/state?v=" + v["v"], jar=ja)[1]["same"]
        assert call("/api/scan", phone("S1"), ja)[1]["result"] == "dup" and call("/api/scan", {**phone("S1"), "task": ""}, ja)[1]["result"] == "lookDup"
        assert call("/api/scan", {**phone("S2"), "task": ""}, ja)[1]["result"] == "look" and len(rows(ja)) == 1
        call("/api/scan", phone("S3", "99"), ja)
        assert call("/api/scan", phone("S3", "9"), ja)[1]["result"] == "fixed" and [r["颜色"] for r in rows(ja) if r["序列号"] == "S3"] == ["远峰蓝色 Sierra Blue"]
        assert call("/api/scan", phone("I1", DeviceClass="iPad"), ja)[1] == {"error": "skip"}
        # ③ 互相看不到；普通用户碰不了管理
        assert rows(jb) == [] and call("/api/scan", phone("S1"), jb)[1]["result"] == "done"
        mine = rows(ja)[0]["id"]
        assert call("/api/delete", {"id": mine}, jb)[0] == 404 and len(rows(ja)) == 2
        for q in ("?user=%d" % a["id"], "?user=all", "?user=1"):
            assert call("/api/state" + q, jar=jb)[0] == call("/api/export" + q, jar=jb)[0] == 403
        assert call("/api/users", jar=jb)[0] == 403
        # 退出以后，管理员仍看得到上次登录时间；没登录过的才写没登录过
        s.new_user("newbie"); call("/api/logout", {}, enter("alice", "alice-Pass-1"))
        assert {u["name"]: bool(u["seen"]) for u in call("/api/users", jar=boss)[1]["users"]} == {"boss01": True, "alice": True, "小明": True, "newbie": False}
        for p in ("new", "reset", "off"):
            assert call("/api/users/" + p, {"name": "xx", "id": a["id"], "off": True}, jb)[0] == 403
        for p in ("/api/state", "/api/users", "/api/export", "/api/me"):
            assert call(p)[0] == 401
        assert len(rows(boss, "?user=all")) == 3 and len(rows(boss, "?user=%d" % a["id"])) == 2 and rows(boss) == []
        # 删除、撤销
        assert call("/api/delete", {"id": mine}, ja)[0] == 200 and len(rows(ja)) == 1 and call("/api/undo", {"id": mine}, jb)[0] == 404
        assert call("/api/undo", {"id": mine}, ja)[0] == 200 and len(rows(ja)) == 2 and call("/api/undo", {"id": mine}, ja)[0] == 404
        # 软件同步
        code, app = call("/api/login", {"name": "alice", "password": "alice-Pass-1", "app": True})
        auth = {"Authorization": "Bearer " + app["token"], "Origin": None}
        put = lambda sn, **k: {**dict.fromkeys(s.FIELDS, ""), "型号": "iPhone 8", "容量": "64GB", "序列号": sn, "录入时间": "2026-01-01 10:00", "任务": "软件", **k}
        assert call("/api/sync", {"put": [put("X1"), put("X2"), put("", IMEI1="777")]}, **auth)[1]["saved"] == 3
        call("/api/sync", {"put": [put("X1", 颜色="换壳红"), put("X9", IMEI1="777")], "drop": [put("X2")]}, **auth)
        got = {r["序列号"]: r for r in rows(ja)}
        assert set(got) == {"S1", "S3", "X1", "X9"} and got["X1"]["颜色"] == "换壳红", got.keys()
        assert call("/api/sync", {"put": [put("")]}, **auth)[0] == 400 and call("/api/sync", {"put": ["x"]}, **auth)[0] == 400
        # 表格：公式进不去、数字对、文件名对
        call("/api/sync", {"put": [put("X3", 型号='=HYPERLINK("http://x")', 任务="=1+1")]}, **auth)
        code, (data, r) = call("/api/export", jar=ja, raw=True)
        wb = load_workbook(io.BytesIO(data), data_only=True)
        assert code == 200 and wb.sheetnames[0] == s.ps.TOTAL and set(wb.sheetnames[1:]) == {"第1批", "软件", "1+1"}, wb.sheetnames
        ws = wb[s.ps.TOTAL]
        assert [r[1].value for r in ws.iter_rows() if r[0].value == "合计 Total"] == [5]
        assert not [c.value for w in load_workbook(io.BytesIO(data)) for r in w for c in r if str(c.value).startswith("=") and not str(c.value).startswith(("=COUNTIF(", "=SUM("))]
        code, (data, r) = call("/api/export?user=all", jar=boss, raw=True)
        assert "alice 第1批" in load_workbook(io.BytesIO(data)).sheetnames and "小明 第1批" in load_workbook(io.BytesIO(data)).sheetnames
        # 冒充：别的网站、缺头、乱内容、超大
        assert call("/api/scan", phone("Q"), ja, Origin="https://evil.example")[0] == 403 and call("/api/scan", phone("Q"), ja, X_App=None)[0] == 403
        for bad in (b"[1]", b"{", b"[" * 9000, b'{"info":5}', b'{"info":{"DeviceClass":"iPhone","SerialNumber":{},"ProductType":"x"}}'):
            assert call("/api/scan", bad, ja)[0] == 400, bad[:20]
        assert call("/api/scan", b"x" * 40000, ja)[0] == 413 and call("/../server.py")[0] == 404 and call("/api/delete", {"id": True}, ja)[0] == 400
        assert call("/api/scan", {**phone("Q", "²"), "size": 1e999}, ja)[0] in (200, 400)
        # ④ 停用后立刻进不去，软件也一样；恢复后要重新登录
        assert call("/api/users/off", {"id": a["id"], "off": True}, boss)[0] == 200
        assert call("/api/state", jar=ja)[0] == 401 and call("/api/sync", {}, **auth)[0] == 401
        assert call("/api/login", {"name": "alice", "password": "alice-Pass-1"})[1] == {"error": "off"}
        call("/api/users/off", {"id": a["id"], "off": False}, boss)
        assert call("/api/state", jar=ja)[0] == 401
        assert call("/api/users/off", {"id": 1, "off": True}, boss)[1] == {"error": "self"}
        # ⑤ 连错 5 次锁住：对的密码也不行；换个地方不受影响；管理员重置能解开
        guess = lambda pw, ip="9.9.9.9", n="alice": call("/api/login", {"name": n, "password": pw}, ip=ip)[0]
        assert [guess("nope-%d" % i) for i in range(6)] == [403] * 5 + [429] and guess("alice-Pass-1") == 429 and guess("alice-Pass-1", "8.8.8.8") == 200
        assert [guess("x", "6.6.6.6", "nobody") for _ in range(6)] == [403] * 5 + [429], "不存在的名字表现一样"
        many = []
        ts = [threading.Thread(target=lambda: many.append(guess("bad", "5.5.5.5"))) for _ in range(12)]
        [t.start() for t in ts]; [t.join() for t in ts]
        assert many.count(403) == 5 and many.count(429) == 7, many
        pw = call("/api/users/reset", {"id": a["id"]}, boss)[1]["password"]
        assert guess("alice-Pass-1", "8.8.8.8") == 403 and guess(pw) == 200
        s.misses.clear()
        # 软件里的同步：真的连一遍
        from sync import Sync
        book, R = {}, lambda sn, **k: {**dict.fromkeys(s.FIELDS, ""), "型号": "iPhone 13", "序列号": sn, "录入时间": "2026-01-01 10:00", **k}
        def drain(c):
            while c.step():
                pass
            return c.show()
        conf, url = os.path.join(home, "app"), f"http://127.0.0.1:{server.server_address[1]}"
        ming = lambda: {r["序列号"]: r for r in rows(enter("小明", "ming-Pass-1"))}
        before = set(ming())
        c = Sync(url, conf, lambda: book, s.FIELDS, "t")
        book["旧的"] = [R("OLD1"), R("OLD2")]
        assert drain(c)["state"] == "off" and c.login("小明", "bad") == "wrong" and Sync("http://127.0.0.1:9", conf, dict, [], "t").login("a", "b") == "noServer"
        assert c.login("小明", "ming-Pass-1") == "" and c.show()["old"] == 2 and drain(c)["waiting"] == 0 and set(ming()) == before, "登录前的，没点头不传"
        book["新的"] = [R("N1"), R("N2"), R("", IMEI1="888")]
        assert drain(c)["waiting"] == 0 and set(ming()) - before == {"N1", "N2", ""} and ming()["N1"]["任务"] == "新的"
        book["新的"][0] = R("N1", 颜色="换壳红"); c = Sync(url, conf, lambda: book, s.FIELDS, "t")   # 重开软件接着传
        drain(c); assert ming()["N1"]["颜色"] == "换壳红"
        gone = book["新的"].pop(1); drain(c); assert "N2" in ming(), "表格里直接少了的，网页不跟着删"
        c.deleted(gone); drain(c); assert "N2" not in ming()
        book["新的"].append(gone); drain(c); assert "N2" in ming(), "撤销后要传回去"
        c.deleted(book["旧的"][0]); assert not c.me["drop"]
        book["旧的"][0] = R("OLD1", 录入时间="2026-01-02 10:00"); drain(c); assert "OLD1" in ming() and "OLD2" not in ming(), "删掉重录的算新的"
        c.upload_old(); drain(c); assert "OLD2" in ming()
        c.server = "http://127.0.0.1:9"; book["新的"].append(R("N3")); assert drain(c)["state"] == "offline" and c.show()["waiting"] == 1
        c.server = url; assert drain(c)["state"] == "ok" and "N3" in ming()
        book["新的"] += [R("=", IMEI1=""), R("N4")]; drain(c); assert "N4" in ming() and c.show()["waiting"] == 0, "一台坏的不挡别的"
        assert os.stat(c.file).st_mode & 0o77 == 0 or os.name == "nt"
        t = c.me["token"]; c.logout(); assert not os.path.exists(c.file) and c.show()["state"] == "off"
        c.login("小明", "ming-Pass-1"); s.db.execute("DELETE FROM sessions"); book["新的"].append(R("N5"))
        assert drain(c)["state"] == "login" and c.login("小明", "ming-Pass-1") == "" and drain(c)["state"] == "ok" and "N5" in ming()
        boss.update(enter("boss01", "boss-Pass-1"))
        # 退出、改密码会踢掉别处
        j1, j2 = enter("小明", "ming-Pass-1"), enter("小明", "ming-Pass-1")
        old = dict(j1)
        assert call("/api/password", {"old": "ming-Pass-1", "new": "ming-Pass-2"}, j1)[0] == 200
        assert call("/api/me", jar=j2)[0] == call("/api/me", jar=old)[0] == 401 and call("/api/me", jar=j1)[0] == 200
        old = dict(j1); call("/api/logout", {}, j1)
        assert call("/api/me", jar=old)[0] == 401
        # 库里没有明文；备份能打开、只留 14 份；过期清除
        dump = "\n".join(s.db.iterdump())
        assert "Pass-" not in dump and app["token"] not in dump and pw not in dump
        s.db.execute("INSERT INTO phones(uid,task,serial,imei,data,gone) VALUES(1,'t','OLD','','{}',1)")
        for d in range(1, 21):
            s.backup(home, datetime(2026, 1, d))
        files = sorted(os.listdir(os.path.join(home, "backups")))
        assert len(files) == 14 and files[-1] == "2026-01-20.db"
        c = sqlite3.connect(os.path.join(home, "backups", files[-1]))
        assert c.execute("SELECT count(*) FROM users").fetchone()[0] == 4
        c.close()
        assert not s.one("SELECT 1 FROM phones WHERE serial='OLD'")
        assert os.stat(os.path.join(home, "phonescan.db")).st_mode & 0o77 == 0
        server.shutdown()
        s.db.close()
    print("服务器自检通过")
