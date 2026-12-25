"""软件登录后，把录入的机器传到网页账户。只往上传，不往下拿；断网就等着补传。没登录时什么都不做。"""
import hashlib, json, os, ssl, threading, time, urllib.error, urllib.request

BATCH = 200


def key(r):
    """同一台机器的记号；两样都没有的不传。"""
    return r.get("序列号") or (r.get("IMEI1") and "IMEI" + r["IMEI1"]) or ""


class Offline(Exception):
    pass


class Sync:
    def __init__(self, server, conf, inventory, fields, version):
        self.server, self.file, self.inventory, self.fields, self.version = server, os.path.join(conf, "sync.json"), inventory, fields, version
        self.lock, self.wake = threading.RLock(), threading.Event()
        self.state, self.waiting, self.bad, self.size, self.ctx = "ok", 0, set(), BATCH, None
        try:
            with open(self.file, encoding="utf-8") as f:
                self.me = json.load(f)
            if self.me["server"] != server or not all(k in self.me for k in ("user", "token", "sent", "old", "drop")):
                self.me = None
        except (OSError, ValueError, KeyError, TypeError):
            self.me = None

    def save(self):
        with self.lock:
            if not self.me:
                if os.path.exists(self.file):
                    os.remove(self.file)
                return
            os.makedirs(os.path.dirname(self.file), exist_ok=True)
            tmp = self.file + ".tmp"
            with os.fdopen(os.open(tmp, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:  # 里面有登录凭证，只让自己读
                json.dump(self.me, f, ensure_ascii=False)
            os.replace(tmp, self.file)

    def call(self, path, body, token=""):
        """(状态码, 内容)；连不上抛 Offline。"""
        if self.ctx is None:
            self.ctx = ssl.create_default_context()
            try:
                import certifi  # 打包后找不到系统证书、或新装的 Windows 证书不全时要靠它
                self.ctx.load_verify_locations(certifi.where())
            except ImportError:
                pass
        head = {"X-App": "1", "Content-Type": "application/json", "User-Agent": "PhoneScan/" + self.version, **({"Authorization": "Bearer " + token} if token else {})}
        req = urllib.request.Request(self.server + path, json.dumps(body, ensure_ascii=False).encode(), head)
        try:
            with urllib.request.urlopen(req, timeout=20, context=self.ctx) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            try:
                d = json.load(e)
            except (OSError, ValueError):
                d = None
            if e.code >= 500 or not isinstance(d, dict) or "error" not in d:  # 不是识机服务器自己的回答
                raise Offline
            return e.code, d
        except (OSError, ValueError) as e:
            raise Offline from e

    def login(self, name, password):
        """成功返回空，失败返回提示代号。"""
        try:
            code, d = self.call("/api/login", {"name": name, "password": password, "app": True})
            if code != 200:
                return d["error"]
            if d.get("fresh"):  # 还是管理员给的初始密码，先去网页改
                self.call("/api/logout", {}, d["token"])
                return "fresh"
        except Offline:
            return "noServer"
        with self.lock:
            if not self.me or self.me["user"] != d["name"]:
                old = {key(r): r.get("录入时间", "") for r in self.rows()}  # 登录前就有的，用户点了才传
                self.me = {"server": self.server, "user": d["name"], "sent": {}, "old": old, "drop": []}
            self.me["token"], self.state = d["token"], "ok"
            self.bad.clear()
            self.save()
        self.wake.set()
        return ""

    def logout(self):
        with self.lock:
            me, self.me, self.state, self.waiting = self.me, None, "ok", 0
            self.save()
        if me:
            threading.Thread(target=self.bye, args=(me["token"],), daemon=True).start()

    def bye(self, token):
        try:
            self.call("/api/logout", {}, token)
        except Offline:
            pass

    def upload_old(self):
        with self.lock:
            if self.me:
                self.me["old"] = {}
                self.save()
        self.wake.set()

    def deleted(self, r):
        """在软件里点了删除的，网页上也删。表格里直接删掉的行不算。"""
        with self.lock:
            if self.me and key(r) and key(r) not in self.me["old"]:
                self.me["drop"].append({k: r.get(k, "") for k in ("序列号", "IMEI1")})
                self.save()
        self.wake.set()

    def rows(self):
        out = {}
        for task, rows in self.inventory().items():
            for r in rows:
                if key(r):
                    out.setdefault(key(r), {**{k: r.get(k, "") for k in self.fields}, "任务": task})
        return list(out.values())

    def pending(self):
        """(要传的 [(记号, 指纹, 内容)], 要删的)"""
        rows = {key(r): r for r in self.rows()}
        with self.lock:
            me = self.me
            if [d for d in me["drop"] if key(d) in rows]:  # 删了又撤销的，不用删了
                me["drop"] = [d for d in me["drop"] if key(d) not in rows]
            put = []
            for k, r in rows.items():
                h = hashlib.sha256(json.dumps(r, sort_keys=True).encode()).hexdigest()[:16]
                if me["sent"].get(k) != h and me["old"].get(k) != r["录入时间"] and (k, h) not in self.bad:
                    put.append((k, h, r))
            return put, list(me["drop"])

    def step(self):
        """传一批。返回还要不要马上接着传。"""
        with self.lock:
            me = self.me
        if not me or self.state == "login":
            return False
        put, drop = self.pending()
        self.waiting = len(put) + len(drop)
        if not self.waiting:
            self.state = "ok"
            return False
        now_drop = drop[:self.size]
        now_put = put[:self.size - len(now_drop)]
        try:
            code, d = self.call("/api/sync", {"put": [r for _, _, r in now_put], "drop": now_drop}, me["token"])
        except Offline:
            self.state = "offline"
            return False
        with self.lock:
            if self.me is not me:  # 传的时候退出或换了账户
                return True
            if code == 200:
                for x in now_drop:
                    me["drop"].remove(x)
                    me["sent"].pop(key(x), None)
                me["sent"].update({k: h for k, h, _ in now_put})
                self.state, self.size, self.waiting = "ok", BATCH, self.waiting - len(now_drop) - len(now_put)
                self.save()
                return self.waiting > 0
            if code in (401, 403):
                self.state = "login"
                return False
            if d["error"] == "full":
                self.state = "full"
                return False
            if self.size > 1:  # 有一台服务器不收：改成一台一台传，别让它挡住别的
                self.size = 1
                return True
            if now_drop:
                me["drop"].remove(now_drop[0])
                self.save()
            self.bad.update((k, h) for k, h, _ in now_put)
            return True

    def forever(self):
        while True:
            wait = 2
            try:
                while self.step():
                    pass
                if self.state in ("offline", "full"):
                    wait = 15
            except Exception as e:  # 表格一时读不出来之类，下次再试
                print("同步", type(e).__name__, flush=True)
                wait = 15
            self.wake.wait(wait)
            self.wake.clear()

    def show(self):
        me = self.me
        return {"user": me["user"], "waiting": self.waiting, "state": self.state, "old": len(me["old"])} if me else {"user": "", "waiting": 0, "state": "off", "old": 0}
