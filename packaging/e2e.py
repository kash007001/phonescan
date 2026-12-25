"""端到端测试：python packaging/e2e.py 程序...（最后可加 --shot 图片，保留窗口并在 Windows 上截图）。表格写在临时目录，不碰真数据。"""
import os, subprocess, sys, tempfile, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
cmd, shot = sys.argv[1:], None
if "--shot" in cmd:
    shot = cmd[-1]
    cmd = cmd[:-2]
with tempfile.TemporaryDirectory() as home:
    web, first = os.path.join(HERE, "..", "web", "server.py"), os.path.join(home, "first")
    cloud = {**os.environ, "PHONESCAN_DATA": os.path.join(home, "web"), "PHONESCAN_PORT": "8811", "PYTHONUTF8": "1"}  # 本机开一个网页服务器，测登录和同步
    subprocess.run([sys.executable, web, "--admin", "tester", first], env=cloud, check=True)
    site = subprocess.Popen([sys.executable, web], env=cloud)
    fake = subprocess.Popen([sys.executable, os.path.join(HERE, "fake_phone.py"), "27099"])
    app = subprocess.Popen(cmd, env={**os.environ, "PHONESCAN_HOME": home, "PHONESCAN_FAKE": "27099", "PHONESCAN_SERVER": "http://127.0.0.1:8811"})
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen("http://127.0.0.1:8317/state", timeout=5).close()
                break
            except OSError:
                time.sleep(1)
        time.sleep(3)
        code = subprocess.run([sys.executable, os.path.join(HERE, "walk.py"), "8317", "27099", home, "8811", first]).returncode
        if shot:
            time.sleep(5)
            from PIL import ImageGrab
            ImageGrab.grab().save(shot)
        assert app.poll() is None, "程序中途退出了"
    finally:
        [p.kill() for p in (app, fake, site)]; [p.wait() for p in (app, fake, site)]
        log = os.path.join(home, "log.txt")
        if os.path.exists(log):
            print("--- log\n" + open(log, encoding="utf-8").read())
sys.exit(code)
