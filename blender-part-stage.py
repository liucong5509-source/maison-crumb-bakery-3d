# -*- coding: utf-8 -*-
"""
可颂烘焙间 3D 场景 —— 舞台部分（上半场）
================================================
只建房间壳、地板、落地窗、灯光、相机。不含家具（见 blender-part-furniture.py）、
不含渲染调用（拼脚本时由 blender-scene-v1.py 统一做）。

统一约定（与家具部分同一套）：
- 单位：米；原点在房间地面中心；地面 z=0；相机在 y 负方向。
- 房间：宽 8（x：-4 到 4）、深 6（y：-3 到 3）、高 3.4。
- 左墙 x=-4 是整排高瘦黑框落地窗；正前方 y=-3 不建墙（相机从这里看进去）。
- 柜台中心 (0.3, 0.2)；层炉中心 (1.8, 2.2)；吊灯灯泡位置与家具部分的灯体一致：
  x = -1.5 / -0.75 / 0.0 / 1.0 / 2.2，y = 0.2，灯泡 z = 2.51（x=1.0 那盏锥形罩为 2.56）。

用法（Blender 4.5，headless）：
    blender -b --python blender-part-stage.py
单独跑只建舞台、不渲染；build_stage() 返回舞台物件列表。
拼脚本时用 exec 载入本文件（不触发 __main__），再调 build_stage()。

参考图：现代版-正面三刻视角.jpg（2720×1530）
"""

import bpy
import math
from mathutils import Vector

STAGE_COLL = None  # build_stage() 里初始化为 "舞台" 集合
S = {}             # 舞台材质表，make_stage_materials() 填充


def _ensure_collection(name):
    """取到或新建一个集合，挂在场景根下。"""
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(coll)
    return coll


def _link(obj):
    """把新建物件移入舞台集合。"""
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    STAGE_COLL.objects.link(obj)
    return obj


def _box(name, loc, dims, mat=None):
    """建一个方块（中心 loc，尺寸 dims），可选材质。"""
    bpy.ops.mesh.primitive_cube_add(location=loc)
    obj = bpy.context.active_object
    obj.name = name
    obj.dimensions = dims
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if mat is not None:
        obj.data.materials.append(mat)
    return _link(obj)


def _principled(name, color, roughness=0.8, metallic=0.0, **extra):
    """建一个 Principled BSDF 材质。extra 可传 transmission / emission 等。"""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    for key, val in extra.items():
        if key in bsdf.inputs:
            bsdf.inputs[key].default_value = val
    return mat


def _noise_bump(mat, scale=8.0, detail=2.0, strength=0.15):
    """给材质加噪波凹凸（微水泥 / 木纹质感）。"""
    tree = mat.node_tree
    bsdf = tree.nodes["Principled BSDF"]
    tex = tree.nodes.new("ShaderNodeTexNoise")
    tex.inputs["Scale"].default_value = scale
    tex.inputs["Detail"].default_value = detail
    bump = tree.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = strength
    bump.inputs["Distance"].default_value = 0.02
    tex_coord = tree.nodes.new("ShaderNodeTexCoord")
    tree.links.new(tex_coord.outputs["Generated"], tex.inputs["Vector"])
    tree.links.new(tex.outputs["Fac"], bump.inputs["Height"])
    tree.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])


def make_stage_materials():
    """舞台材质：微水泥墙、橡木地板（3 个深浅变体）、黑钢、玻璃、吊顶。"""
    wall = _principled("微水泥墙", (0.93, 0.88, 0.80), roughness=0.92)
    _noise_bump(wall, scale=6.0, detail=2.0, strength=0.12)
    S["墙"] = wall

    S["吊顶"] = _principled("吊顶", (0.95, 0.93, 0.89), roughness=0.95)

    # 地板：3 个深浅的橡木变体，逐块随机取，拼出自然色差
    for i, c in enumerate((
            (0.66, 0.50, 0.34),
            (0.60, 0.45, 0.30),
            (0.71, 0.55, 0.38))):
        m = _principled("橡木地板_%d" % i, c, roughness=0.55)
        _noise_bump(m, scale=24.0, detail=2.0, strength=0.06)
        S["地板_%d" % i] = m

    S["黑钢"] = _principled("黑钢", (0.05, 0.05, 0.05), roughness=0.35, metallic=0.9)

    # 注意：Blender 4.x 里透射输入叫 "Transmission Weight"，不是 "Transmission"
    glass = _principled("窗玻璃", (1.0, 1.0, 1.0), roughness=0.05, metallic=0.0,
                        **{"Transmission Weight": 1.0})
    glass.node_tree.nodes["Principled BSDF"].inputs["IOR"].default_value = 1.45
    S["玻璃"] = glass


def _track_rotation(direction, up="Y"):
    """把 -Z 轴对准 direction 向量的旋转（用于太阳和相机）。"""
    return Vector(direction).to_track_quat("-Z", up).to_euler()


# ----------------------------------------------------------------------
# 1. 房间壳：地板、墙、天花板
# ----------------------------------------------------------------------

def build_floor():
    """人字拼先用顺铺木板代替（v1 求稳）：0.9×0.12 的木板顺 x 铺、错缝，
    3 个深浅变体随机取。注：人字拼是 v2 项，等第一帧验过构图后再换。
    注意：3 个变体各做一块母版网格（材质挂在网格上），木板按变体共用网格，
    不能共用一块网格再逐块改材质（材质是网格级的，会互相覆盖）。"""
    import random
    random.seed(20261210)
    objs = []
    masters = []
    for i in range(3):
        bpy.ops.mesh.primitive_cube_add(location=(0, 0, -10))
        master = bpy.context.active_object
        master.name = "地板母版_%d" % i
        master.dimensions = (0.9, 0.12, 0.02)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        master.hide_render = True
        master.data.materials.append(S["地板_%d" % i])
        _link(master)
        masters.append(master)
        objs.append(master)

    plank_w = 0.12
    gap = 0.002
    rows = int(6.0 / (plank_w + gap))
    for r in range(rows):
        y = -3.0 + (r + 0.5) * (plank_w + gap)
        # 错缝：偶数行从 -4 开始，奇数行半块偏移
        x = -4.0 + (0.45 if r % 2 else 0.0)
        while x < 4.0:
            mi = random.randint(0, 2)
            o = bpy.data.objects.new("地板", masters[mi].data)
            o.location = (x + 0.45, y, -0.01)
            STAGE_COLL.objects.link(o)
            objs.append(o)
            x += 0.9 + gap
    print("[舞台] 地板：%d 块木板" % (len(objs) - 3))
    return objs


def build_walls():
    """三面墙 + 天花板。正前方 y=-3 不建墙（相机口）。
    左墙 x=-4 留 4 个窗洞（y 中心 -2.25/-0.75/0.75/2.25，洞宽 1.2，z 0.5~2.9），
    墙体用底带 + 顶带 + 窗间柱拼出来。"""
    objs = []
    # 后墙 y=3
    objs.append(_box("后墙", (0, 3.075, 1.7), (8.3, 0.15, 3.4), S["墙"]))
    # 右墙 x=4
    objs.append(_box("右墙", (4.075, 0, 1.7), (0.15, 6.15, 3.4), S["墙"]))
    # 左墙底带 z 0~0.5、顶带 z 2.9~3.4
    objs.append(_box("左墙_底带", (-4.075, 0, 0.25), (0.15, 6.15, 0.5), S["墙"]))
    objs.append(_box("左墙_顶带", (-4.075, 0, 3.15), (0.15, 6.15, 0.5), S["墙"]))
    # 窗间柱：洞口边缘 y = -2.85/-1.65、-1.35/-0.15、0.15/1.35、1.65/2.85
    for y0, y1 in ((-3.0, -2.85), (-1.65, -1.35), (-0.15, 0.15),
                   (1.35, 1.65), (2.85, 3.0)):
        objs.append(_box("左墙_窗间柱", (-4.075, (y0 + y1) / 2, 1.7),
                         (0.15, y1 - y0, 2.4), S["墙"]))
    # 天花板（单独命名，方便打光测试时隐藏）
    objs.append(_box("天花板", (0, 0, 3.45), (8.3, 6.15, 0.1), S["吊顶"]))
    print("[舞台] 墙体 + 天花板：%d 件" % len(objs))
    return objs


# ----------------------------------------------------------------------
# 2. 落地窗：黑框 + 竖纹 + 玻璃（阳光透过它打窗框影的关键）
# ----------------------------------------------------------------------

def build_windows():
    """左墙 4 扇落地窗：每扇外框 + 1 竖 2 横中棂（2 列 × 3 排）+ 一块玻璃。"""
    objs = []
    for cy in (-2.25, -0.75, 0.75, 2.25):
        # 外框：上下左右 4 根
        objs.append(_box("窗框_上", (-4.0, cy, 2.88), (0.08, 1.24, 0.06), S["黑钢"]))
        objs.append(_box("窗框_下", (-4.0, cy, 0.52), (0.08, 1.24, 0.06), S["黑钢"]))
        objs.append(_box("窗框_左", (-4.0, cy - 0.6, 1.7), (0.08, 0.06, 2.42), S["黑钢"]))
        objs.append(_box("窗框_右", (-4.0, cy + 0.6, 1.7), (0.08, 0.06, 2.42), S["黑钢"]))
        # 中棂：1 竖 + 2 横，2 列 × 3 排
        objs.append(_box("窗棂_竖", (-4.0, cy, 1.7), (0.05, 0.04, 2.36), S["黑钢"]))
        for pz in (1.283, 2.117):
            objs.append(_box("窗棂_横", (-4.0, cy, pz), (0.05, 1.2, 0.04), S["黑钢"]))
        # 玻璃
        objs.append(_box("窗玻璃", (-4.0, cy, 1.7), (0.01, 1.2, 2.4), S["玻璃"]))
    print("[舞台] 落地窗：%d 件" % len(objs))
    return objs


# ----------------------------------------------------------------------
# 3. 灯光：暖色阳光 + 吊灯 + 灯带 + 柜内光 + 炉光（这张图的灵魂）
# ----------------------------------------------------------------------

def _sun(name, direction, energy, color):
    """方向光（Sun）：direction 是光线行进方向。"""
    bpy.ops.object.light_add(type="SUN", location=(0, 0, 5))
    sun = bpy.context.active_object
    sun.name = name
    sun.rotation_euler = _track_rotation(direction)
    sun.data.energy = energy
    sun.data.color = color
    sun.data.angle = 0.5  # 影子边缘略柔
    return _link(sun)


def _point(name, loc, energy, color, radius=0.03):
    bpy.ops.object.light_add(type="POINT", location=loc)
    lamp = bpy.context.active_object
    lamp.name = name
    lamp.data.energy = energy
    lamp.data.color = color
    lamp.data.shadow_soft_size = radius
    return _link(lamp)


def _area(name, loc, size, energy, color, direction=(0, 0, -1)):
    """面光：direction 是照射方向（默认朝下）。"""
    bpy.ops.object.light_add(type="AREA", location=loc)
    lamp = bpy.context.active_object
    lamp.name = name
    lamp.rotation_euler = _track_rotation(direction)
    lamp.data.shape = "RECTANGLE"
    lamp.data.size = size[0]
    lamp.data.size_y = size[1]
    lamp.data.energy = energy
    lamp.data.color = color
    return _link(lamp)


def setup_lighting():
    """灯光布置。阳光从左窗斜射（低角度暖金色），吊灯 2700K 暖光，
    层板灯带、展示柜内光、炉前暖光补齐。"""
    objs = []
    # 世界背景：微暖底色，强度低，别抢了阳光
    world = bpy.data.worlds["World"]
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.88, 0.83, 0.75, 1.0)
    bg.inputs["Strength"].default_value = 0.5

    # 主太阳：从左前方高处斜射，仰角约 25°，暖金色。
    # 行进方向 (1, 0.35, -0.5)：朝右、略朝后、向下，穿过左窗在地板和柜台上打窗框影
    objs.append(_sun("主阳光", (1, 0.35, -0.5), 5.0, (1.0, 0.72, 0.42)))
    # 补光太阳：强度低一点的同向暖光，让阴影里不至于死黑
    objs.append(_sun("补阳光", (1, 0.35, -0.5), 1.2, (1.0, 0.8, 0.6)))

    # 5 盏吊灯点光（位置与家具灯体灯泡一致）
    for i, (px, bz) in enumerate((
            (-1.5, 2.51), (-0.75, 2.51), (0.0, 2.51),
            (1.0, 2.56), (2.2, 2.51))):
        objs.append(_point("吊灯光_%d" % (i + 1), (px, 0.2, bz),
                           40.0, (1.0, 0.6, 0.22), radius=0.03))
    # 右墙吊柜下层板灯带（朝下，偏向房间）
    for j, ly in enumerate((0.3, 2.0)):
        objs.append(_area("层板灯带_%d" % (j + 1), (3.55, ly, 1.95),
                          (1.2, 0.15), 30.0, (1.0, 0.66, 0.3),
                          direction=(-0.3, 0, -1)))
    # 展示柜内暖光（柜台上方朝下）
    objs.append(_area("展示柜光", (0.3, 0.2, 1.9), (3.5, 0.5),
                      25.0, (1.0, 0.7, 0.35)))
    # 炉前暖光（层炉门前，烘出炉内暖光的外溢）
    objs.append(_point("炉前暖光", (1.8, 1.5, 1.2), 15.0, (1.0, 0.55, 0.2),
                       radius=0.1))
    print("[舞台] 灯光：%d 盏" % len(objs))
    return objs


# ----------------------------------------------------------------------
# 4. 相机：24mm，正面偏三刻，shift 校正竖直线
# ----------------------------------------------------------------------

def setup_camera():
    """相机：位置 (2.6, -2.7, 1.9)，看向柜台中心 (0.3, 0.2, 1.0)，
    24mm 广角。相机下俯约 13.7°，shift_y≈0.12 把竖直线拉直（可调）。"""
    bpy.ops.object.camera_add(location=(2.6, -2.7, 1.9))
    cam = bpy.context.active_object
    cam.name = "主相机"
    target = Vector((0.3, 0.2, 1.0))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = 24.0
    cam.data.shift_y = 0.12
    bpy.context.scene.camera = cam
    print("[舞台] 相机：24mm，位置 (2.6, -2.7, 1.9)，shift_y=0.12")
    return _link(cam)


# ----------------------------------------------------------------------
# 入口：建全部舞台
# ----------------------------------------------------------------------

def build_stage():
    """建全部舞台（房间壳 + 落地窗 + 灯光 + 相机），返回物件列表。"""
    global STAGE_COLL
    STAGE_COLL = _ensure_collection("舞台")
    make_stage_materials()
    objs = []
    objs += build_floor()       # 1. 地板
    objs += build_walls()       # 2. 墙 + 天花板
    objs += build_windows()     # 3. 落地窗
    objs += setup_lighting()    # 4. 灯光
    objs.append(setup_camera())  # 5. 相机
    print("[舞台] 完成：%d 件物件" % len(objs))
    return objs


if __name__ == "__main__":
    build_stage()
