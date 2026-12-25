"""识机网页版的服务器：账户 + 每人一份库存。手机由浏览器读，这里只翻译、去重、存、导出。
自检：python web/server.py --test   开管理员：python web/server.py --admin 名字 存初始密码的文件"""
import hashlib, hmac, io, json, math, mimetypes, os, re, secrets, sqlite3, sys, tempfile, threading, time, unicodedata
from collections import deque
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import iphone_scan as ps
from openpyxl import Workbook

HOME = os.environ.get("PHONESCAN_DATA") or os.path.join(HERE, "data")
ORIGIN = os.environ.get("PHONESCAN_ORIGIN") or "http://localhost:8810"
PORT = int(os.environ.get("PHONESCAN_PORT") or 8810)
DAY, COOKIE = 86400, "__Host-phonescan"
FIELDS = list(ps.COLS)
NAMES = ps.model_names()
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; manifest-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "Permissions-Policy": "usb=(self), camera=(), microphone=(), geolocation=()",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cross-Origin-Opener-Policy": "same-origin",
}
lock, db = threading.RLock(), None
hashing, exporting = threading.Semaphore(2), threading.Semaphore(1)  # 服务器只有 1 核、内存小，重活排队


class Bad(Exception):
    """给界面的提示代号；说法在网页里。"""
    def __init__(self, code, status=400):
        super().__init__(code)
        self.status = status


# ---------- 存 ----------
def open_db(home):
    global db
    os.makedirs(os.path.join(home, "backups"), mode=0o700, exist_ok=True)
    path = os.path.join(home, "phonescan.db")
    os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))
    db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.executescript("""
        PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON; PRAGMA busy_timeout=5000;
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT NOT NULL, key TEXT NOT NULL UNIQUE, pw TEXT NOT NULL,
            admin INTEGER NOT NULL DEFAULT 0, off INTEGER NOT NULL DEFAULT 0, fresh INTEGER NOT NULL DEFAULT 1, ver INTEGER NOT NULL DEFAULT 0, made REAL NOT NULL, last REAL);
        CREATE TABLE IF NOT EXISTS sessions(hash TEXT PRIMARY KEY, uid INTEGER NOT NULL REFERENCES users(id), made REAL NOT NULL, seen REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS phones(id INTEGER PRIMARY KEY, uid INTEGER NOT NULL REFERENCES users(id), task TEXT NOT NULL,
            serial TEXT NOT NULL, imei TEXT NOT NULL, data TEXT NOT NULL, gone REAL);
        CREATE INDEX IF NOT EXISTS by_serial ON phones(uid, serial); CREATE INDEX IF NOT EXISTS by_imei ON phones(uid, imei);""")


class change:
    """一次改动：要么全成，要么全不改。"""
    def __enter__(self):
        lock.acquire()
        try:
            db.execute("BEGIN IMMEDIATE")
        except BaseException:
            lock.release()
            raise

    def __exit__(self, kind, *_):
        try:
            db.execute("ROLLBACK" if kind else "COMMIT")
        finally:
            lock.release()


def one(sql, *a):
    with lock:
        return db.execute(sql, a).fetchone()


def every(sql, *a):
    with lock:
        return db.execute(sql, a).fetchall()


def backup(home, now=None):
    """每天一份，留 14 份；删掉超过 30 天的机器这时才真正清除。"""
    folder = os.path.join(home, "backups")
    out = os.path.join(folder, f"{now or datetime.now():%Y-%m-%d}.db")
    if os.path.exists(out):
        return
    tmp = out + ".tmp"
    os.close(os.open(tmp, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600))
    copy = sqlite3.connect(tmp)
    try:
        with lock:
            db.backup(copy)
    finally:
        copy.close()
    os.replace(tmp, out)
    for old in sorted(f for f in os.listdir(folder) if re.fullmatch(r"\d{4}-\d\d-\d\d\.db", f))[:-14]:
        os.remove(os.path.join(folder, old))
    with change():
        db.execute("DELETE FROM phones WHERE gone < ?", (time.time() - 30 * DAY,))
        db.execute("DELETE FROM sessions WHERE seen < ? OR made < ?", (time.time() - 30 * DAY, time.time() - 180 * DAY))


def backup_forever():
    while True:
        try:
            backup(HOME)
        except Exception as e:
            print("备份失败", repr(e), flush=True)
        time.sleep(1800)


# ---------- 账户 ----------
def scrypt(pw, salt):
    with hashing:
        return hashlib.scrypt(pw.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=2**26, dklen=32)


def seal(pw):
    salt = secrets.token_bytes(16)
    return salt.hex() + "$" + scrypt(pw, salt).hex()


def fits(pw, sealed):
    salt, want = sealed.split("$")
    return hmac.compare_digest(scrypt(pw, bytes.fromhex(salt)).hex(), want)


NOBODY = seal(secrets.token_hex(16))  # 用户不存在也照样算一次，别人猜不出有没有这个人
misses = {}  # 连错记录：钥匙 -> 时间们
LIMITS = ("both", 5), ("ip", 30), ("name", 100)
WINDOW = 900


def text(v, limit=64):
    if v is None:
        return ""
    if not isinstance(v, (str, int, float)) or isinstance(v, bool):
        raise Bad("other")
    v = "".join(c for c in unicodedata.normalize("NFKC", str(v)[:limit * 4]) if unicodedata.category(c)[0] != "C")
    return v.replace('"', "").strip().lstrip("=+-@ ").strip()[:limit]  # 表格里以这些开头会被当成公式


def secret(v):
    if not isinstance(v, str) or not 0 < len(v) <= 128:
        raise Bad("wrong", 403)
    try:
        v.encode()
    except UnicodeError:
        raise Bad("wrong", 403)
    return v


def try_password(key, ip, pw, sealed):
    """连错 5 次锁 15 分钟。先记一次再算，并发猜也绕不过去；对了再销掉。"""
    now, keys = time.time(), {"both": ("both", key, ip), "ip": ("ip", ip), "name": ("name", key)}
    with lock:
        if len(misses) > 20000:
            for k in [k for k, q in misses.items() if not q or q[-1] < now - WINDOW]:
                del misses[k]
        for kind, most in LIMITS:
            q = misses.setdefault(keys[kind], deque())
            while q and q[0] < now - WINDOW:
                q.popleft()
            if len(q) >= most:
                raise Bad("tooMany", 429)
        for k in keys.values():
            misses[k].append(now)
    if not fits(pw, sealed or NOBODY) or not sealed:
        raise Bad("wrong", 403)
    with lock:
        misses.pop(keys["both"], None)
        for k in (keys["ip"], keys["name"]):
            if now in misses.get(k, ()):
                misses[k].remove(now)
            if not misses.get(k):
                misses.pop(k, None)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def new_session(uid):
    token, now = secrets.token_urlsafe(32), time.time()
    db.execute("INSERT INTO sessions VALUES(?,?,?,?)", (digest(token), uid, now, now))
    return token


def login(d, ip):
    key, pw = text(d.get("name"), 32).casefold(), secret(d.get("password"))
    u = one("SELECT * FROM users WHERE key=?", key)
    try_password(key, ip, pw, u and u["pw"])
    with change():
        now = one("SELECT * FROM users WHERE id=?", u["id"])
        if now["off"]:
            raise Bad("off", 403)
        if now["pw"] != u["pw"]:
            raise Bad("wrong", 403)
        db.execute("UPDATE users SET last=? WHERE id=?", (time.time(), u["id"]))
        return now, new_session(u["id"])


def who(token):
    if not token:
        return None
    h, now = digest(token), time.time()
    u = one("""SELECT u.*, s.seen, s.hash FROM sessions s JOIN users u ON u.id=s.uid
               WHERE s.hash=? AND u.off=0 AND s.seen>? AND s.made>?""", h, now - 30 * DAY, now - 180 * DAY)
    if u and u["seen"] < now - 3600:
        with change():
            db.execute("UPDATE sessions SET seen=? WHERE hash=?", (now, h))
            db.execute("UPDATE users SET last=? WHERE id=?", (now, u["id"]))
    return u


def set_password(u, d, ip):
    old, new = secret(d.get("old")), d.get("new")
    try_password(u["key"], ip, old, u["pw"])
    if not isinstance(new, str) or not 8 <= len(new) <= 128:
        raise Bad("short")
    if new == old or new.casefold() == u["key"] or len(set(new)) < 4 or new.casefold() in ("12345678", "123456789", "1234567890", "87654321", "password", "qwertyuiop", "11223344", "88888888"):
        raise Bad("weak")
    try:
        sealed = seal(new)
    except UnicodeError:
        raise Bad("weak")
    with change():
        if db.execute("UPDATE users SET pw=?, fresh=0 WHERE id=? AND pw=? AND off=0", (sealed, u["id"], u["pw"])).rowcount != 1:
            raise Bad("wrong", 403)
        db.execute("DELETE FROM sessions WHERE uid=?", (u["id"],))  # 别处登录的全部退出
        return new_session(u["id"])


def first_password():
    return "-".join("".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(4)) for _ in range(3))


def new_user(name, admin=0):
    name, pw = text(name, 32), first_password()
    if not re.fullmatch(r"[\w.\-]{2,32}", name):
        raise Bad("badName")
    sealed = seal(pw)
    try:
        with change():
            uid = db.execute("INSERT INTO users(name,key,pw,admin,made) VALUES(?,?,?,?,?)", (name, name.casefold(), sealed, admin, time.time())).lastrowid
    except sqlite3.IntegrityError:
        raise Bad("sameUser")
    return {"id": uid, "name": name, "password": pw}


def manage(me, path, d):
    """管理员对别人做的事。"""
    if path == "/api/users/new":
        return new_user(d.get("name"))
    uid = number(d.get("id"))
    if uid == me["id"]:
        raise Bad("self")
    if not (u := one("SELECT * FROM users WHERE id=?", uid)):
        raise Bad("gone", 404)
    if path == "/api/users/reset":
        pw = first_password()
        sealed = seal(pw)
        with change():
            db.execute("UPDATE users SET pw=?, fresh=1 WHERE id=?", (sealed, uid))
            db.execute("DELETE FROM sessions WHERE uid=?", (uid,))
        with lock:
            for k in [k for k in misses if k[0] != "ip" and k[1] == u["key"]]:
                del misses[k]
        return {"id": uid, "name": u["name"], "password": pw}
    with change():
        db.execute("UPDATE users SET off=? WHERE id=?", (1 if d.get("off") else 0, uid))
        db.execute("DELETE FROM sessions WHERE uid=?", (uid,))
    return {}


# ---------- 库存 ----------
def number(v):
    if not isinstance(v, int) or isinstance(v, bool) or not 0 < v < 2**53:
        raise Bad("other")
    return v


def task_name(v):
    return re.sub(r"[\[\]:*?/\\]", " ", text(v)).strip(" '")[:31].strip()


def bump(uid):
    db.execute("UPDATE users SET ver=ver+1 WHERE id=?", (uid,))


def find(uid, row, gone=False):
    """同一台：两边都有序列号就比序列号，否则比 IMEI1。"""
    sn, imei = row["序列号"], row["IMEI1"]
    return db.execute(f"""SELECT * FROM phones WHERE uid=? AND gone IS {'NOT ' if gone else ''}NULL AND
        ((?<>'' AND serial=?) OR (?<>'' AND imei=? AND (?='' OR serial=''))) ORDER BY id DESC LIMIT 1""", (uid, sn, sn, imei, imei, sn)).fetchone()


def store(uid, task, row):
    if db.execute("SELECT count(*) FROM phones WHERE uid=?", (uid,)).fetchone()[0] >= 50000:
        raise Bad("full")
    same = db.execute("SELECT task FROM phones WHERE uid=? AND gone IS NULL AND lower(task)=lower(?) LIMIT 1", (uid, task)).fetchone()
    return db.execute("INSERT INTO phones(uid,task,serial,imei,data) VALUES(?,?,?,?,?)",
                      (uid, same["task"] if same else task, row["序列号"], row["IMEI1"], json.dumps(row, ensure_ascii=False))).lastrowid


def scan(u, d):
    """浏览器读到的原始值 -> 一行。没选任务就只看不录。"""
    raw, size, tz = d.get("info"), d.get("size"), d.get("tz")
    if not isinstance(raw, dict):
        raise Bad("other")
    info = {k: text(raw.get(k)) for k in ("DeviceClass", "ProductType", "SerialNumber", "RegionInfo", "RegulatoryModelNumber", "DeviceColor", "DeviceEnclosureColor",
                                          "DeviceHousingColor", "InternationalMobileEquipmentIdentity", "InternationalMobileEquipmentIdentity2")}
    if info["DeviceClass"] != "iPhone":
        raise Bad("skip")
    if not info["SerialNumber"] or not info["ProductType"]:
        raise Bad("unread")
    if not isinstance(size, (int, float)) or isinstance(size, bool) or not math.isfinite(size) or size <= 0:
        size = None
    tz = tz if isinstance(tz, int) and abs(tz) <= 840 else -480
    row = ps.to_row((info, size), NAMES)
    row = {k: ps.bi(row[k], ps.EN) for k in FIELDS}
    row["录入时间"] = (datetime.now(timezone.utc) - timedelta(minutes=tz)).strftime("%Y-%m-%d %H:%M")  # 用户那边的时间
    task = task_name(d.get("task"))
    with change():
        old = find(u["id"], row)
        if old:
            was = json.loads(old["data"])
            if was["颜色"].startswith("待确认") and not row["颜色"].startswith("待确认"):
                db.execute("UPDATE phones SET data=? WHERE id=?", (json.dumps({**was, "颜色": row["颜色"]}, ensure_ascii=False), old["id"]))
                bump(u["id"])
                return {"result": "fixed", "row": {**was, "颜色": row["颜色"]}, "was": was["颜色"], "id": old["id"], "task": old["task"]}
            return {"result": "dup" if task else "lookDup", "row": {**row, "录入时间": was["录入时间"]}, "id": old["id"], "task": old["task"]}
        if not task:
            return {"result": "look", "row": row}
        i = store(u["id"], task, row)
        bump(u["id"])
    return {"result": "done", "row": row, "id": i, "task": task}


def sync(u, d):
    """软件传上来的：新的加上，改过的更新，软件里点了删除的删掉。"""
    puts, drops = d.get("put") or [], d.get("drop") or []
    if not isinstance(puts, list) or not isinstance(drops, list) or len(puts) + len(drops) > 500:
        raise Bad("other")
    clean = lambda r: {k: text(r.get(k), 80) for k in FIELDS} if isinstance(r, dict) else {}
    puts = [(task_name(r.get("任务") if isinstance(r, dict) else ""), clean(r)) for r in puts]
    drops = [clean(r) for r in drops]
    if any(not r or not r["序列号"] and not r["IMEI1"] for r in [*drops, *(r for _, r in puts)]) or any(not t for t, _ in puts):
        raise Bad("other")
    with change():
        for r in drops:
            if old := find(u["id"], r):
                db.execute("UPDATE phones SET gone=? WHERE id=?", (time.time(), old["id"]))
        for task, r in puts:
            if old := find(u["id"], r):
                db.execute("UPDATE phones SET task=?, serial=?, imei=?, data=? WHERE id=?", (task, r["序列号"], r["IMEI1"], json.dumps(r, ensure_ascii=False), old["id"]))
            else:
                store(u["id"], task, r)
        if puts or drops:
            bump(u["id"])
    return {"saved": len(puts), "dropped": len(drops)}


def remove(u, d, back=False):
    i = number(d.get("id"))
    with change():
        r = db.execute("SELECT * FROM phones WHERE id=? AND uid=?", (i, u["id"])).fetchone()
        if not r or (r["gone"] is None) == back:
            raise Bad("gone", 404)
        if back and find(u["id"], json.loads(r["data"])):
            raise Bad("again")  # 删掉之后又录过一次了
        db.execute("UPDATE phones SET gone=? WHERE id=?", (None if back else time.time(), i))
        bump(u["id"])
    return {}


def owner(u, q):
    """看谁的：默认自己；管理员可以看别人或全部。"""
    want = q.get("user", "")
    if want in ("", str(u["id"])):
        return [u["id"]]
    if not u["admin"]:
        raise Bad("denied", 403)
    if want == "all":
        return [r["id"] for r in every("SELECT id FROM users")]
    if not want.isascii() or not want.isdigit() or not one("SELECT 1 FROM users WHERE id=?", int(want[:15])):
        raise Bad("gone", 404)
    return [int(want[:15])]


def rows_of(ids):
    mark = ",".join("?" * len(ids))
    got = every(f"SELECT p.*, u.name FROM phones p JOIN users u ON u.id=p.uid WHERE p.gone IS NULL AND p.uid IN ({mark}) ORDER BY p.id", *ids)
    return [{"id": r["id"], "用户": r["name"], "uid": r["uid"], "任务": r["task"], **json.loads(r["data"])} for r in got]


def state(u, q):
    ids = owner(u, q)
    with lock:
        ver = str(sum(r["ver"] for r in every("SELECT id, ver FROM users") if r["id"] in ids)) + f".{len(ids)}"
        if q.get("v") == ver:
            return {"v": ver, "same": True}
        rows = rows_of(ids)
    return {"v": ver, "rows": sorted(rows, key=ps.order)}


def me(u):
    return {"id": u["id"], "name": u["name"], "admin": bool(u["admin"]), "fresh": bool(u["fresh"])}


def people():
    return {"users": [{**me(r), "off": bool(r["off"]), "made": r["made"], "count": r["n"], "seen": r["last"]} for r in every("""
        SELECT u.*, (SELECT count(*) FROM phones WHERE uid=u.id AND gone IS NULL) n FROM users u ORDER BY u.id""")]}


def export(u, q):
    """现做一份和软件里一样的表格。"""
    rows, task = rows_of(owner(u, q)), q.get("task")
    many = q.get("user") == "all"
    tasks = {}
    for r in rows:
        if task is None or r["任务"] == task:
            tasks.setdefault((r["用户"], r["任务"]) if many else r["任务"], []).append(r)
    if not tasks:
        raise Bad("emptyTask", 404)
    with exporting:
        wb, used = Workbook(), {ps.TOTAL.casefold()}
        wb.remove(wb.active)
        def sheet(title, rs):
            ws = wb.create_sheet(title)
            ws.append([ps.bi(c, ps.COLS) for c in FIELDS])
            ps.write(ws, list(FIELDS), [[(r[c] or None, None, None) for c in FIELDS] for r in rs])
        if task is None:
            sheet(ps.TOTAL, [r for rs in tasks.values() for r in rs])
        for key, rs in tasks.items():
            base = title = task_name(" ".join(key) if many else key) or "_"
            n = 2
            while title.casefold() in used:
                title, n = f"{base[:26]} ({n})", n + 1
            used.add(title.casefold())
            sheet(title, rs)
        wb.properties.lastModifiedBy = ps.MARK
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "x.xlsx")
            wb.save(path)
            ps.finish(wb, path)
            with open(path, "rb") as f:
                return f.read(), re.sub(r'[<>:"/\\|?*]', "_", task or "iPhone库存") + ".xlsx"


# ---------- 网 ----------
def load_site(folder):
    out = {}
    for base, _, files in os.walk(folder):
        for f in files:
            if not f.startswith("."):
                path = os.path.join(base, f)
                with open(path, "rb") as fh:
                    body = fh.read()
                url = "/" + os.path.relpath(path, folder).replace(os.sep, "/")
                kind = mimetypes.guess_type(f)[0] or ("font/woff2" if f.endswith(".woff2") else "application/octet-stream")
                out["/" if url == "/index.html" else url] = body, kind + ("; charset=utf-8" if kind.startswith("text/") else ""), '"' + hashlib.sha256(body).hexdigest()[:16] + '"'
    # 每个文件地址都带版本号：浏览器和 Cloudflare 会把旧文件存几小时，地址变了才一定取新的
    v = hashlib.sha256("".join(out[u][2] for u in sorted(out)).encode()).hexdigest()[:12].encode()
    for url, (body, kind, _) in out.items():
        if url == "/" or url.endswith((".js", ".css")):
            body = re.sub(rb"""(["'(])(\.?/)([\w.-]+\.(?:js|css|woff2|png))(?=["')])""",
                          lambda m: m[0] + b"?v=" + v if "/" + m[3].decode() in out else m[0], body)
            out[url] = body, kind, '"' + hashlib.sha256(body).hexdigest()[:16] + '"'
    return out


SITE = load_site(os.path.join(HERE, "site"))


class Web(BaseHTTPRequestHandler):
    timeout = 20
    server_version, sys_version = "PhoneScan", ""

    def reply(self, body, status=200, kind="application/json; charset=utf-8", more=()):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        for k, v in {**HEADERS, "Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store", **dict(more)}.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def cookie(self, token):
        return {"Set-Cookie": f"{COOKIE}={token}; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age={30 * DAY if token else 0}"}

    def token(self):
        auth = self.headers.get("Authorization") or ""
        if auth.startswith("Bearer "):
            return auth[7:]
        try:
            c = SimpleCookie(self.headers.get("Cookie") or "").get(COOKIE)
        except Exception:
            c = None
        return c.value if c else ""

    def user(self, fresh_ok=False):
        u = who(self.token())
        if not u:
            raise Bad("login", 401)
        if u["fresh"] and not fresh_ok:
            raise Bad("fresh", 403)
        return u

    def handle_with(self, work):
        try:
            work()
        except Bad as e:
            self.reply({"error": str(e)}, e.status)
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except Exception as e:  # 只记错误种类和位置，不把序列号之类写进日志
            at = e.__traceback__
            while at.tb_next:
                at = at.tb_next
            print("出错", type(e).__name__, self.path.partition("?")[0][:80], os.path.basename(at.tb_frame.f_code.co_filename), at.tb_lineno, flush=True)
            self.reply({"error": "other"}, 500)

    def do_GET(self):
        self.handle_with(self.get)

    do_HEAD = do_GET

    def do_POST(self):
        self.handle_with(self.post)

    def get(self):
        url = urlsplit(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path in SITE:
            body, kind, tag = SITE[url.path]
            more = {"ETag": tag, "Cache-Control": "no-cache" if url.path == "/" or not q.get("v") else "public, max-age=31536000, immutable"}
            if self.headers.get("If-None-Match") == tag:
                return self.reply(b"", 304, kind, more)
            return self.reply(body, 200, kind, more)
        if url.path == "/api/me":
            return self.reply(me(self.user(True)))
        if url.path == "/api/state":
            return self.reply(state(self.user(), q))
        if url.path == "/api/users":
            if not self.user()["admin"]:
                raise Bad("denied", 403)
            return self.reply(people())
        if url.path == "/api/export":
            body, name = export(self.user(), q)
            return self.reply(body, 200, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", {"Content-Disposition": f"attachment; filename=\"iPhone.xlsx\"; filename*=UTF-8''{quote(name, safe='')}"})
        raise Bad("notFound", 404)

    def post(self):
        # 自定义请求头 + 来源：别的网站冒充不了
        if not self.headers.get("X-App") or self.headers.get("Origin") not in (None, ORIGIN):
            raise Bad("denied", 403)
        size = self.headers.get("Content-Length") or "0"
        if not size.isascii() or not size.isdigit() or int(size) > (1_000_000 if self.path == "/api/sync" else 32_000):
            raise Bad("tooBig", 413)
        try:
            d = json.loads(self.rfile.read(int(size)) or b"{}")
        except (ValueError, RecursionError):
            raise Bad("other")
        if not isinstance(d, dict):
            raise Bad("other")
        ip = self.headers.get("X-Real-IP") or self.client_address[0]  # 只听本机，这个头由 nginx 写
        if self.path == "/api/login":
            u, token = login(d, ip)
            return self.reply({**me(u), **({"token": token} if d.get("app") is True else {})}, more={} if d.get("app") is True else self.cookie(token))
        u = self.user(self.path in ("/api/logout", "/api/password"))
        if self.path == "/api/logout":
            with change():
                db.execute("DELETE FROM sessions WHERE hash=?", (u["hash"],))
            return self.reply({}, more=self.cookie(""))
        if self.path == "/api/password":
            return self.reply({}, more=self.cookie(set_password(u, d, ip)))
        if self.path in ("/api/users/new", "/api/users/reset", "/api/users/off"):
            if not u["admin"]:
                raise Bad("denied", 403)
            return self.reply(manage(u, self.path, d))
        do = {"/api/scan": scan, "/api/sync": sync, "/api/delete": remove, "/api/undo": lambda u, d: remove(u, d, True)}.get(self.path)
        if not do:
            raise Bad("notFound", 404)
        self.reply(do(u, d))

    def log_message(self, *a):
        pass


def main():
    os.umask(0o077)
    open_db(HOME)
    if "--admin" in sys.argv:
        name, path = sys.argv[sys.argv.index("--admin") + 1:][:2]
        with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
            f.write(new_user(name, 1)["password"] + "\n")
        return
    threading.Thread(target=backup_forever, daemon=True).start()
    print("识机网页版", PORT, flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Web).serve_forever()


if __name__ == "__main__":
    if "--test" in sys.argv:
        import test_server
        test_server.run()
    else:
        main()
