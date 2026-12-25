"""各款 iPhone 的外形和颜色。生成界面用的图和 web/site/phones.js：python3 packaging/phones/phones.py [出图目录]（要装 Blender、cwebp）
色值是照着官方图调的示意色，不是苹果公布的数值。"""
import json, math, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
SITE = HERE + "/../../web/site"
# 型号（去掉 iPhone 和 Max/Plus/mini）: 外形, {颜色: 背板 或 背板/边框}
LOOK = {
    "7": ("one", {"黑色": "2b2b2d", "银色": "dcdee0", "金色": "ecd3b4", "玫瑰金色": "e6bdb4", "亮黑色": "0b0b0d", "红色": "b51f2e"}),
    "7 Plus": ("wide", "7"), "8": ("one", {"深空灰色": "3a3b3e", "银色": "ecebe8", "金色": "efd3bd", "红色": "a8182a"}), "8 Plus": ("wide", "8"),
    "X": ("slim", {"深空灰色": "313236/55565a", "银色": "e9e9e7"}), "XS": ("slim", {"深空灰色": "313236/55565a", "银色": "e9e9e7", "金色": "f0ccae/dba783"}),
    "XR": ("one", {"黑色": "1d1e21", "白色": "f3f3f1/d8d8d8", "红色": "b31b2c", "黄色": "f5d34c", "珊瑚色": "ff7a62", "蓝色": "4aa3d8"}),
    "11": ("two", {"黑色": "1f2022", "白色": "f5f5f2/dcdcda", "红色": "ba1f2f", "黄色": "ffe27a", "紫色": "d3cbe2", "绿色": "aee1cd"}),
    "11 Pro": ("tri", {"深空灰色": "52514f", "银色": "ebebe5", "金色": "f0cdae/dba783", "暗夜绿色": "4e5851"}),
    "SE 2": ("one", {"黑色": "1d1e21", "白色": "f3f3f1/d8d8d8", "红色": "b31b2c"}), "SE 3": ("one", {"午夜色": "22272f", "星光色": "f6efe4", "红色": "b31b2c"}),
    "12": ("two", {"黑色": "24262b", "白色": "f5f5f2/dcdcda", "红色": "d7263a", "蓝色": "10446a", "紫色": "b9afe0", "绿色": "cbe8c8"}),
    "12 Pro": ("tri", {"石墨色": "53514c", "银色": "ebebe5", "金色": "efd6b0/dcb47c", "海蓝色": "2f4a5d"}),
    "13": ("duo", {"午夜色": "232a32", "星光色": "faf3ea/e8dfd2", "粉色": "f6d3cd", "红色": "c01b30", "蓝色": "2a6e92", "绿色": "394c38"}),
    "13 Pro": ("tri", {"石墨色": "53514c", "银色": "ebebe5", "金色": "e0bf92/dcb47c", "远峰蓝色": "9dbbd6", "苍岭绿色": "576856"}),
    "14": ("duo", {"午夜色": "232a32", "星光色": "faf3ea/e8dfd2", "红色": "dc1f34", "黄色": "f9e479", "蓝色": "a3b6cb", "紫色": "d9cde6"}),
    "14 Pro": ("tri", {"深空黑色": "3f3d3d/2c2b2a", "银色": "ebebe5", "金色": "ecd6ac/dcb47c", "暗紫色": "594f63"}),
    "15": ("duo", {"黑色": "35373a", "粉色": "f0cfd0", "黄色": "eee1a8", "蓝色": "c6d6e2", "绿色": "cbdabf"}),
    "15 Pro": ("tri", {"黑色钛金属": "3f4042", "白色钛金属": "f0eeea/cfccc6", "原色钛金属": "b8b1a6/9c958a", "蓝色钛金属": "2f4254"}),
    "16": ("pill", {"黑色": "343639", "白色": "f5f5f2/dcdcda", "粉色": "f2a8cf", "群青色": "8c9cec", "深青色": "9accc8"}),
    "16 Pro": ("tri", {"黑色钛金属": "3f4042", "白色钛金属": "f0eeea/cfccc6", "原色钛金属": "b8b1a6/9c958a", "沙漠色钛金属": "d3b899/b99572"}),
    "16e": ("one", {"黑色": "343639", "白色": "f3f3f1/d8d8d8"}),
    "17": ("pill", {"黑色": "343639", "白色": "f5f5f2/dcdcda", "青雾蓝色": "96aed1", "薰衣草紫色": "d8c4e8", "鼠尾草绿色": "a9b689"}),
    "17e": ("one", {"黑色": "343639", "白色": "f3f3f1/d8d8d8", "浅粉色": "f0d2d3"}),
    "Air": ("bar", {"深空黑色": "1b1b1d", "云白色": "f7f7f5/dcdcda", "浅金色": "f1e4c8/dcc596", "天蓝色": "d2e4f1"}),
    "17 Pro": ("pro", {"银色": "e2e2e0", "星宇橙色": "ee7430", "深蓝色": "32395a"}),
    "18 Pro": ("pro", {"黑色": "2a2a2c", "银色": "e2e2e0", "勃艮第酒红色": "5f2233", "冰川蓝色": "b9d0df"}),
    "Duo": ("fold", {"星光白色": "f1ece2/d5d0c6", "夜空色": "28324a"}),
}
# 颜色还没确认、或更老的机型：用不带颜色倾向的灰
PLAIN = "8e9095"


def looks():
    return {k: (s, LOOK[c][1] if isinstance(c, str) else c) for k, (s, c) in LOOK.items()}


def jobs():
    """外形 -> 要出的颜色"""
    r = {}
    for shape, colors in looks().values():
        r.setdefault(shape, {PLAIN: PLAIN + "/" + PLAIN}).update({c[:6]: c if "/" in c else c + "/" + c for c in colors.values()})
    return r


def oklch(h):
    r, g, b = ((c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4) for c in (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)))
    l, m, s = ((x) ** (1 / 3) for x in (.4122214708 * r + .5363325363 * g + .0514459929 * b, .2119034982 * r + .6806995451 * g + .1073969566 * b, .0883024619 * r + .2817188376 * g + .6299787005 * b))
    L, a, b = .2104542553 * l + .793617785 * m - .0040720468 * s, 1.9779984951 * l - 2.428592205 * m + .4505937099 * s, .0259040371 * l + .7827717662 * m - .808675766 * s

    return L, math.hypot(a, b), math.atan2(b, a)


def rgb(L, C, H):

    while True:  # 超出屏幕能显示的范围就降一点鲜艳度
        a, b = C * math.cos(H), C * math.sin(H)
        l, m, s = (x ** 3 for x in (L + .3963377774 * a + .2158037573 * b, L - .1055613458 * a - .0638541728 * b, L - .0894841775 * a - 1.291485548 * b))
        v = (4.0767416621 * l - 3.3077115913 * m + .2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - .3413193965 * s, -.0041960863 * l - .7034186147 * m + 1.707614701 * s)
        if all(-.0005 <= x <= 1.0005 for x in v) or C < .001:
            return "".join(f"{round(255 * (12.92 * x if x <= .0031308 else 1.055 * x ** (1 / 2.4) - .055)):02x}" for x in (min(1, max(0, x)) for x in v))
        C -= .002


def shine(h):
    r, g, b = ((c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4) for c in (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)))
    return .2126 * r + .7152 * g + .0722 * b


def contrast(a, b):
    a, b = sorted((shine(a), shine(b)))
    return (b + .05) / (a + .05)


def stage(h):
    """机身色 -> 舞台的亮处、中间、暗处、主文字、次要文字、按钮上的字。文字都过 4.5 的对比度。"""
    L, C, H = oklch(h)
    dark = L < .60
    if C < .012: C, H = min(C, .006), 4.6 if dark else H      # 黑白灰别带杂色
    if dark: L = min(max(L * .92, .24), .42); C *= 1.12       # 深色机身：底更沉，手机边缘靠打光分出来
    else: L = min(max(L - .05, .745), .845); C = min(C * 1.35 + .004, .15) if C > .012 else C
    tone = [rgb(L + d, C * k, H) for d, k in (((.10, .95), (.03, 1), (-.045, 1)) if dark else ((.075, .8), (0, 1), (-.055, 1.08)))]
    ink, on = (rgb(.965, min(C, .02), H), rgb(.24, min(C, .05), H)) if dark else (rgb(.235, min(C * .55, .055), H), rgb(.97, min(C, .02), H))
    for step in range(60):
        dim = rgb(.80 + step * .003, min(C, .04), H) if dark else rgb(.42 - step * .004, min(C * .8, .07), H)
        if min(contrast(dim, t) for t in tone) >= 4.5: break
    assert min(contrast(ink, t) for t in tone) >= 4.5 and min(contrast(dim, t) for t in tone) >= 4.5, (h, tone, ink, dim)
    return tone + [ink, dim, on]


def tune(png, body):
    """打光会让颜色发灰。量一下机身中间，按上面的色值把红绿蓝各自拉回去；纯黑纯白不动，立体感还在。"""
    got = subprocess.run(["ffmpeg", "-v", "error", "-i", png, "-vf", "crop=120:200:500:700,format=rgb24,scale=1:1:flags=area", "-f", "rawvideo", "-"], check=True, capture_output=True).stdout
    power = []
    for i, c in enumerate("rgb"):
        have, want = got[i] / 255, min(.945, max(.05, int(body[i * 2:i * 2 + 2], 16) / 255))
        g, v = math.log(have + (want - have) * .85) / math.log(have), "val/255"
        keep = f"clip(({v}-.25)/.35\\,0\\,1)" if g < 1 else "1"  # 要提亮的，镜头这些深色地方不跟着提
        power.append(f"{c}=255*({v}+(pow({v}\\,{g:.3f})-{v})*{keep})")
    return "format=rgba,lutrgb=" + ":".join(power)


def webp(out, view, shape, h):
    name, hero = f"{shape}-{h}", view == "hero"
    tuned = f"{out}/tuned-{view}-{name}.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f"{out}/{view}-{name}.png", "-vf", tune(f"{out}/hero-{name}.png", h), "-pix_fmt", "rgba", tuned], check=True)
    done = f"{SITE}/p/{'' if hero else 's-'}{name}.webp"
    subprocess.run(["cwebp", "-quiet", "-q", "86", "-alpha_q", "90", *(["-crop", "93", "82", "836", "1254"] if hero else ["-resize", "96", "0"]), tuned, "-o", done], check=True)
    assert os.path.getsize(done) > (4000 if hero else 400), "空图 " + done


def write_js():
    known = {h for c in jobs().values() for h in c}
    data = {"looks": {k: [s, {n: v[:6] for n, v in c.items()}] for k, (s, c) in looks().items()}, "plain": PLAIN, "stage": {h: stage(h) for h in sorted(known)}}
    with open(SITE + "/phones.js", "w", encoding="utf-8") as f:
        f.write("// 由 packaging/phones/phones.py 生成，别手改\nexport default " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")
    print("颜色", len(known), "图", sum(map(len, jobs().values())))


if __name__ == "__main__":
    write_js()
    if len(sys.argv) > 1:
        out, only = sys.argv[1], sys.argv[2:]
        os.makedirs(out, exist_ok=True); os.makedirs(SITE + "/p", exist_ok=True)
        for shape, colors in jobs().items():
            if only and shape not in only: continue
            for view, width, spp in (("hero", 1100, 48), ("flat", 200, 48)):
                todo = [f"{shape}-{h}={c}" for h, c in colors.items() if not os.path.exists(f"{out}/{view}-{shape}-{h}.png")]
                if todo: subprocess.run(["/Applications/Blender.app/Contents/MacOS/Blender", "-b", "-P", HERE + "/model.py", "--", view, str(width), str(spp), out, shape, *todo], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                with ThreadPoolExecutor(4) as pool: list(pool.map(lambda h: webp(out, view, shape, h), colors))
            print(shape, "好了", flush=True)
