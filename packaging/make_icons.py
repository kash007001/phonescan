"""画图标：python packaging/make_icons.py（只在改 logo 时用，需要 Pillow；.icns 要在 Mac 上出）"""
import math, os, subprocess, sys, tempfile
from PIL import Image, ImageDraw, ImageFilter

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")
S = 4  # 先画大再缩小，边缘才平滑


def squircle(n, r):
    m = Image.new("L", (n, n))
    ImageDraw.Draw(m).rounded_rectangle((0, 0, n - 1, n - 1), r, fill=255)
    return m


def tile(px, small=False):
    """一块圆角底 + 扫描框 + 手机。所有坐标按 160 格算。"""
    n = px * S
    u = n / 160
    # 底色：同一个珊瑚红，上亮下深一点点
    g = Image.linear_gradient("L").resize((n, n))
    img = Image.composite(Image.new("RGB", (n, n), "#E8432C"), Image.new("RGB", (n, n), "#FA6A4E"), g).convert("RGBA")
    d = ImageDraw.Draw(img)
    tiny = px <= 24  # 16 像素里只放得下：扫描框 + 手机
    a, w, arm, rad = (23, 17, 25, 12) if tiny else (24, 13, 27, 14) if small else (27, 8.5, 26, 16)
    # 四个角：沿着路线盖一串圆点，线头和转弯都是正圆
    ring = Image.new("L", (n, n))
    e = ImageDraw.Draw(ring)
    path = [(a, a + arm - i * (arm - rad) / 200) for i in range(201)]
    path += [(a + rad - rad * math.cos(t * math.pi / 800), a + rad - rad * math.sin(t * math.pi / 800)) for t in range(401)]
    path += [(a + rad + i * (arm - rad) / 200, a) for i in range(201)]
    for x, y in path:
        for cx in (x, 160 - x):
            for cy in (y, 160 - y):
                e.ellipse([v * u for v in (cx - w / 2, cy - w / 2, cx + w / 2, cy + w / 2)], fill=255)
    img.paste(Image.new("RGBA", (n, n), "#FFFFFF"), (0, 0), ring)
    # 手机
    ph = (58, 36, 102, 124) if small else (57, 36, 103, 124)
    if not small:
        sh = Image.new("L", (n, n))
        ImageDraw.Draw(sh).rounded_rectangle([v * u for v in (57, 40, 103, 128)], 11 * u, fill=80)
        img.paste(Image.new("RGBA", (n, n), "#7A1408"), (0, 0), sh.filter(ImageFilter.GaussianBlur(4 * u)))
    d.rounded_rectangle([v * u for v in ph], 11 * u, fill="#FFFFFF")
    if not small:
        d.rounded_rectangle([v * u for v in (74, 114, 86, 116.6)], 1.3 * u, fill="#E9D5D0")
    # 扫描线
    h = 7 if small else 4.6
    if not tiny:
        d.rounded_rectangle([v * u for v in (34, 80 - h, 126, 80 + h)], h * u, fill="#2B1230")
    img.putalpha(squircle(n, 36 * u))
    return img.resize((px, px), Image.LANCZOS)


def mac(px):
    """苹果的图标四周要留边，不留会比别的图标大一圈。"""
    if px <= 32:
        body, pad = tile(px - 2 * (px // 16), True), px // 16
    else:
        body, pad = tile(round(px * 0.805), px <= 64), round(px * 0.0975)
    img = Image.new("RGBA", (px, px))
    if px > 64:
        m = Image.new("L", (px, px))
        m.paste(body.getchannel("A").point(lambda v: v * 70 // 255), (pad, pad + round(px * 0.012)))
        img.paste(Image.new("RGBA", (px, px), "#000000"), (0, 0), m.filter(ImageFilter.GaussianBlur(px * 0.012)))
    img.alpha_composite(body, (pad, pad))
    return img


os.makedirs(OUT, exist_ok=True)
tile(1024).save(os.path.join(OUT, "logo.png"))
side = Image.new("RGB", (328, 628), "#FBEAE5")  # Windows 安装画面左边那张
logo = tile(168)
side.paste(logo, (80, 230), logo)
side.save(os.path.join(OUT, "setup.bmp"))
sizes = (16, 20, 24, 32, 40, 48, 64, 128, 256)
pics = [tile(s, s <= 48) for s in sizes]
pics[-1].save(os.path.join(OUT, "app.ico"), sizes=[(s, s) for s in sizes], append_images=pics[:-1])
if sys.platform == "darwin":
    with tempfile.TemporaryDirectory() as t:
        d = os.path.join(t, "a.iconset")
        os.mkdir(d)
        for s in (16, 32, 128, 256, 512):
            mac(s).save(f"{d}/icon_{s}x{s}.png")
            mac(s * 2).save(f"{d}/icon_{s}x{s}@2x.png")
        subprocess.run(["iconutil", "-c", "icns", d, "-o", os.path.join(OUT, "app.icns")], check=True)
if "--sheet" in sys.argv:  # 自查用：大图 + 各尺寸，深浅两种底
    sheet = Image.new("RGB", (1500, 760), "#F6F4F1")
    ImageDraw.Draw(sheet).rectangle((750, 0, 1500, 760), fill="#1E1C20")
    for x0 in (0, 750):
        b = mac(520); sheet.paste(b, (x0 + 115, 20), b)
        x = x0 + 60
        for s in (128, 64, 48, 32, 24, 16):
            i = tile(s, s <= 48); sheet.paste(i, (x, 660 - s // 2), i); x += s + 40
    sheet.save(sys.argv[-1])
