# 手机背面的三维模型，由 phones.py 调用
import bpy, math, sys
from mathutils import Vector
a = sys.argv[sys.argv.index("--")+1:]
view, W, spp, out, shape = a[0], int(a[1]), int(a[2]), a[3], a[4]
COL = dict(x.split("=") for x in a[5:])   # 名=背板hex/边框hex
bpy.ops.wm.read_factory_settings(use_empty=True)
S = bpy.context.scene
lin = lambda h: tuple((c/12.92 if c<=.04045 else ((c+.055)/1.055)**2.4) for c in (int(h[i:i+2],16)/255 for i in (0,2,4)))+(1,)
def mat(name, col, metal=0, rough=.4, coat=0, coatr=.05, bump=0):
    m = bpy.data.materials.new(name); m.use_nodes = True; n = m.node_tree.nodes; p = n["Principled BSDF"]
    p.inputs["Base Color"].default_value = col; p.inputs["Metallic"].default_value = metal; p.inputs["Roughness"].default_value = rough
    p.inputs["Coat Weight"].default_value = coat; p.inputs["Coat Roughness"].default_value = coatr
    if bump:
        t = n.new("ShaderNodeTexNoise"); t.inputs["Scale"].default_value = 900; b = n.new("ShaderNodeBump"); b.inputs["Strength"].default_value = bump; b.inputs["Distance"].default_value=.002
        m.node_tree.links.new(t.outputs[0], b.inputs["Height"]); m.node_tree.links.new(b.outputs[0], p.inputs["Normal"])
    return m
def slab(w, h, r, z0, z1, bev, m, at=(0,0), seg=6, k=2.35):
    pts = []
    for cx, cy, q in ((w/2-r,h/2-r,0),(-w/2+r,h/2-r,1),(-w/2+r,-h/2+r,2),(w/2-r,-h/2+r,3)):
        for i in range(33):
            t = math.pi/2*(q+i/32); c, s = math.cos(t), math.sin(t)
            pts.append((at[0]+cx+r*math.copysign(abs(c)**(2/k),c), at[1]+cy+r*math.copysign(abs(s)**(2/k),s)))
    n = len(pts); me = bpy.data.meshes.new("s")
    me.from_pydata([(x,y,z0) for x,y in pts]+[(x,y,z1) for x,y in pts], [], [list(range(n))[::-1], list(range(n,2*n))]+[(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)])
    o = bpy.data.objects.new("s", me); S.collection.objects.link(o); me.materials.append(m)
    for f in me.polygons: f.use_smooth = True
    b = o.modifiers.new("b","BEVEL"); b.width = bev; b.segments = seg; b.limit_method = "ANGLE"; b.angle_limit = .9; b.harden_normals = True
    return o
def disc(x, y, r, z0, z1, m, bev=.02):
    bpy.ops.mesh.primitive_cylinder_add(vertices=96, radius=r, depth=z1-z0, location=(x,y,(z0+z1)/2)); o = bpy.context.object
    o.data.materials.append(m); 
    for f in o.data.polygons: f.use_smooth = True
    b = o.modifiers.new("b","BEVEL"); b.width = bev; b.segments = 4; b.limit_method="ANGLE"; b.angle_limit=.9; b.harden_normals=True
    return o
pro, soft = shape in ("tri","pro"), shape in ("one","wide","slim")
gloss = shape in ("one","wide","slim","two","duo","fold")          # 亮面玻璃；其余是磨砂
back = mat("back",(1,1,1,1),0,.45,.32,.16) if gloss else mat("back",(1,1,1,1),.3,.46,.06,.35,.05)
back.node_tree.nodes["Principled BSDF"].inputs["Specular IOR Level"].default_value = .12
frame = mat("frame",(1,1,1,1),1,.16 if shape in ("tri","slim","fold","bar") else .34)
bump, ring = mat("bump",(1,1,1,1),.15,.45 if gloss else .14,.3 if gloss else 1,.2 if gloss else .03), mat("ring",(1,1,1,1),1,.16)
black, glass, iris = mat("black",(.004,.004,.005,1),0,.25,1,.02), mat("glass",(.006,.007,.011,1),0,.04,1,.0), mat("iris",(.02,.03,.09,1),.6,.12,1,.0)
flash = mat("flash",(.85,.8,.66,1),0,.25,1,.05); line = mat("line",(.25,.25,.25,1),0,.5)
bw, bh, br, deep = (8.41,11.78,1.25,.56) if shape=="fold" else (7.81,16.08,1.32,.6 if shape=="bar" else .765)
T, L = bh/2, -bw/2                                                 # 顶边、左边（从背面看，镜头在左上）
if shape=="fold": slab(bw,bh,br,-1.12,-.58,.10,frame)              # 合起来是两层
slab(bw,bh,br,-deep,0,.30 if soft or shape in ("two",) else .10,frame)
if shape=="pro":                                                  # 一体铝壳，下面嵌一块玻璃
    slab(5.9,8.6,.9,-.05,.012,.012,back,(0,-2.0)); shell = mat("shell",(1,1,1,1),.4,.46,.06,.3,.05); shell.node_tree.nodes["Principled BSDF"].inputs["Specular IOR Level"].default_value = .12
    slab(bw-.21,bh-.21,1.22,-.05,.004,.004,shell)
else:
    e = .5 if soft or shape=="two" else .21; slab(bw-e,bh-e,br-e/2+.02,-.05,.022,.03,back); shell = None
for y in () if soft or shape=="two" else (T-1.75,-T+1.75):                                          # 天线缝
    for x in (L+.005,-L-.005): bpy.ops.mesh.primitive_cube_add(size=1,location=(x,y,-deep/2)); o=bpy.context.object; o.scale=(.026,.11,deep*.92); o.data.materials.append(line)
z0, z1 = -deep*.68, -deep*.31; k = bh/16.08
slab(.07,1.9*k,.03,z0,z1,.02,frame,(-L+.025,2.6*k)); slab(.07,.95*k,.03,z0,z1,.02,frame,(L-.025,4.2*k)); slab(.07,.95*k,.03,z0,z1,.02,frame,(L-.025,3.0*k))
def lens(x, y, r, z=.1, up=.26):
    q = r/.80; disc(x,y,r,z,z+up+.04,ring,.035); disc(x,y,.715*q,z+up-.06,z+up+.048,black,.01); disc(x,y,.66*q,z+up,z+up+.058,glass,.02)
    disc(x,y,.40*q,z+up+.05,z+up+.0605,black,.004); disc(x,y,.27*q,z+up+.058,z+up+.0625,iris,.002); disc(x,y,.12*q,z+up+.06,z+up+.0635,glass,.001)
def lamp(x, y, z=.12, r=.25): disc(x,y,r,z,z+.045,flash,.02)
def dot(x, y, z=.12, r=.05): disc(x,y,r,z,z+.045,black,.004)
if shape in ("tri","two","duo"):
    w, h, m = (3.72,3.86,.28) if shape=="tri" else (3.05,3.15,.42)
    cx, cy = L+.1+m+w/2, T-.1-m-h/2; slab(w,h,.95 if shape=="tri" else .85,0,.16,.07,bump,(cx,cy))
    if shape=="tri":
        for dx, dy in ((-.80,.86),(-.80,-.86),(.80,0)): lens(cx+dx,cy+dy,.80)
        lamp(cx+.98,cy+1.18); disc(cx+.98,cy-1.18,.25,.12,.175,black,.01); dot(cx+.1,cy+1.55)
    elif shape=="two":
        for dy in (.70,-.70): lens(cx-.68,cy+dy,.62,.1,.2)
        lamp(cx+.76,cy+.45); dot(cx+.76,cy-.45)
    else:
        lens(cx-.62,cy+.66,.70,.1,.22); lens(cx+.62,cy-.66,.70,.1,.22); lamp(cx+.72,cy+.80); dot(cx-.72,cy-.80)
elif shape=="pill":
    cx, cy = L+1.42, T-2.33; slab(1.9,3.76,.95,0,.17,.07,bump,(cx,cy)); lens(cx,cy+.92,.78,.11,.2); lens(cx,cy-.92,.78,.11,.2); lamp(cx+1.62,cy+.5,.0); dot(cx,cy,.14)
elif shape=="slim":
    cx, cy = L+1.12, T-2.05; slab(1.36,3.0,.68,0,.13,.06,bump,(cx,cy)); lens(cx,cy+.86,.55,.08,.12); lens(cx,cy-.86,.55,.08,.12); lamp(cx,cy+.02,.10,.16); dot(cx,cy-.27,.10)
elif shape=="one":
    lens(L+1.35,T-1.38,.68,0,.18); lamp(L+2.55,T-1.38,.0,.22); dot(L+2.12,T-1.38,.0)
elif shape=="wide":
    cx, cy = L+1.95, T-1.25; slab(2.75,1.3,.65,0,.13,.06,bump,(cx,cy)); lens(cx-.72,cy,.52,.08,.12); lens(cx+.72,cy,.52,.08,.12); lamp(cx+1.95,cy,.0,.2); dot(cx+1.62,cy,.0)
elif shape=="pro":
    cy = T-2.13; slab(bw-.30,3.96,1.25,0,.20,.10,shell,(0,cy))
    for dx, dy in ((1.28,.86),(1.28,-.86),(2.86,0)): lens(L+dx,cy+dy,.80,.14,.2)
    lamp(-L-1.15,cy+.95,.16); disc(-L-1.15,cy-.95,.25,.16,.21,black,.01); dot(-L-1.15,cy,.17)
elif shape=="bar":
    cy = T-1.35; slab(bw-.62,2.05,1.02,0,.22,.10,bump,(0,cy)); lens(L+1.40,cy,.82,.16,.2); lamp(-L-1.35,cy,.18); dot(L+2.62,cy,.18)
elif shape=="fold":
    cy = T-1.50; slab(bw-.34,2.45,1.10,0,.20,.12,bump,(0,cy)); lens(L+1.50,cy,.86,.14,.2); lens(L+3.42,cy,.86,.14,.2); lamp(-L-1.35,cy+.3,.16); dot(-L-1.35,cy-.4,.16)
# 影棚灯：大柔光箱 + 细长条灯，磨砂面上才有渐变
def light(loc, sx, sy, e, col=(1,1,1)):
    l = bpy.data.lights.new("l","AREA"); l.shape="RECTANGLE"; l.size, l.size_y, l.energy, l.color = sx, sy, e, col
    o = bpy.data.objects.new("l",l); o.location = loc; o.rotation_euler = (Vector((0,0,0))-Vector(loc)).to_track_quat("-Z","Y").to_euler(); S.collection.objects.link(o)
light((14,10,20),14,18,2900); light((-22,4,9),5,26,2200,(.93,.96,1)); light((3,-22,8),24,4,900,(1,.96,.92)); light((24,-4,3),3,24,1500)
w = bpy.data.worlds.new("w"); S.world = w; w.use_nodes = True; w.node_tree.nodes["Background"].inputs[0].default_value=(.62,.64,.68,1); w.node_tree.nodes["Background"].inputs[1].default_value=.25
cam = bpy.data.objects.new("c", bpy.data.cameras.new("c")); S.collection.objects.link(cam); S.camera = cam; cam.data.lens = 85
loc, up, asp = {"hero":((-17,-23,37),(-.32,1,0),1.25), "flat":((0,0,48),(0,1,0),1.9), "stand":((-15,-3,43),(0,1,0),1.85)}[view]
cam.location = loc; d = -Vector(loc).normalized()
z = -d; x = Vector(up).cross(z).normalized(); y = z.cross(x)
from mathutils import Matrix
cam.rotation_euler = Matrix((x,y,z)).transposed().to_euler()
S.render.resolution_x, S.render.resolution_y = W, int(W*asp)
cam.data.sensor_fit = "VERTICAL"; cam.data.sensor_height = {"hero":34.5,"flat":31,"stand":31.5}[view]
S.render.engine = "CYCLES"; S.cycles.samples = spp; S.cycles.use_denoising = True; S.render.film_transparent = True
p = bpy.context.preferences.addons["cycles"].preferences; p.compute_device_type = "METAL"; p.get_devices()
for q in p.devices: q.use = True
S.cycles.device = "GPU"; S.view_settings.view_transform = "AgX"; S.view_settings.look = "AgX - Medium High Contrast"; S.view_settings.exposure=.6
S.render.image_settings.file_format = "PNG"; S.render.image_settings.color_mode = "RGBA"
for name, c in COL.items():
    b, f = c.split("/")
    for m, h in [(back,b),(bump,b),(frame,f),(ring,f)]+([(shell,f)] if shell else []): m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = lin(h)
    S.render.filepath = f"{out}/{view}-{name}.png"; bpy.ops.render.render(write_still=True)
