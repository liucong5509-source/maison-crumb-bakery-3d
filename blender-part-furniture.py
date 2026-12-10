# -*- coding: utf-8 -*-
"""
可颂烘焙间 3D 场景 —— 家具与物件部分（下半场）
================================================
只建场景里的全部家具和物件，存为 blender-part-furniture.py。
不含：房间壳、灯光、相机、渲染调用（另一位作者负责舞台部分，最后拼脚本时合并）。

统一约定（与上半场作者同一套）：
- 单位：米；原点在房间地面中心；地面 z=0；相机在 y 负方向。
- 房间：宽 8（x：-4 到 4）、深 6（y：-3 到 3）、高 3.4。
- 柜台中心约 (0.3, 0.2)；层炉在后方墙边约 (1.8, 2.2)；右侧吊柜贴右墙 x=4。
- 大理石岛台在柜台后方约 (0.5, 1.4)。

用法（Blender 4.5，headless）：
    blender -b --python blender-part-furniture.py
单独跑只建家具、不渲染；build_furniture() 返回全部物件列表，
舞台部分 import 本文件后调用 build_furniture() 再补壳、灯光、相机。

参考图：现代版-正面三刻视角.jpg（2720×1530）
"""

import bpy
import math
import random

# ----------------------------------------------------------------------
# 基础工具
# ----------------------------------------------------------------------

FURNITURE_COLL = None  # build_furniture() 里初始化为 "家具" 集合
M = {}                 # 材质表，make_materials() 填充


def _ensure_collection(name):
    """取到或新建一个集合，挂在场景根下。"""
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(coll)
    return coll


def _link(obj):
    """把新建物件移入家具集合。"""
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    FURNITURE_COLL.objects.link(obj)
    return obj


def _apply_scale(obj):
    """把缩放烘进网格（之后加倒角、弯曲等修改器才不会变形）。"""
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)


def _apply_modifier(obj, mod):
    """应用一个修改器。"""
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=mod.name)


def _smooth(obj):
    """平滑着色（纯数据接口，headless 安全）。"""
    for p in obj.data.polygons:
        p.use_smooth = True


# ----------------------------------------------------------------------
# 材质（全部程序化，Blender 内置节点，不用外部贴图）
# ----------------------------------------------------------------------

def _principled(name, color, roughness=0.5, metallic=0.0):
    """新建或取回一个 Principled 材质。"""
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes["Principled BSDF"]
        bsdf.inputs["Base Color"].default_value = (*color, 1.0)
        bsdf.inputs["Roughness"].default_value = roughness
        bsdf.inputs["Metallic"].default_value = metallic
    return mat


def _noise_color(mat, scale, col_a, col_b, pos_a=0.3, pos_b=0.7):
    """噪波 → 色阶 → 底色：给材质加颜色云斑。"""
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = 3.0
    noise.inputs["Roughness"].default_value = 0.7
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = pos_a
    ramp.color_ramp.elements[0].color = (*col_a, 1.0)
    ramp.color_ramp.elements[1].position = pos_b
    ramp.color_ramp.elements[1].color = (*col_b, 1.0)
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])


def _noise_bump(mat, scale=5.0, detail=2.0, strength=0.3, distance=0.05):
    """噪波 → 凹凸：给材质加表面起伏。"""
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = detail
    noise.inputs["Roughness"].default_value = 0.7
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = strength
    bump.inputs["Distance"].default_value = distance
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])


def _glass(name, fluted=False):
    """低铁玻璃；fluted=True 时加竖纹凹凸（竖纹玻璃门）。"""
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes["Principled BSDF"]
        bsdf.inputs["Base Color"].default_value = (1.0, 1.0, 1.0, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.03
        bsdf.inputs["Transmission Weight"].default_value = 1.0
        bsdf.inputs["IOR"].default_value = 1.45
        if fluted:
            wave = mat.node_tree.nodes.new("ShaderNodeTexWave")
            wave.wave_type = 'BANDS'
            wave.bands_direction = 'X'
            wave.inputs["Scale"].default_value = 60.0
            wave.inputs["Distortion"].default_value = 0.0
            bump = mat.node_tree.nodes.new("ShaderNodeBump")
            bump.inputs["Strength"].default_value = 0.5
            bump.inputs["Distance"].default_value = 0.02
            mat.node_tree.links.new(wave.outputs["Fac"], bump.inputs["Height"])
            mat.node_tree.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def _emission(name, color, strength):
    """自发光材质（炉内暖光、吊灯灯泡）。"""
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        nt = mat.node_tree
        bsdf = nt.nodes.get("Principled BSDF")
        if bsdf:
            nt.nodes.remove(bsdf)
        em = nt.nodes.new("ShaderNodeEmission")
        em.inputs["Color"].default_value = (*color, 1.0)
        em.inputs["Strength"].default_value = strength
        nt.links.new(em.outputs["Emission"], nt.nodes["Material Output"].inputs["Surface"])
    return mat


def _make_marble():
    """大理石：白底 + 灰色纹路（两层噪波叠加）。"""
    mat = _principled("大理石", (0.94, 0.93, 0.91), roughness=0.25)
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    n1 = nt.nodes.new("ShaderNodeTexNoise")
    n1.inputs["Scale"].default_value = 2.5
    n1.inputs["Detail"].default_value = 4.0
    r1 = nt.nodes.new("ShaderNodeValToRGB")
    r1.color_ramp.elements[0].position = 0.3
    r1.color_ramp.elements[0].color = (0.96, 0.95, 0.93, 1.0)
    r1.color_ramp.elements[1].position = 0.8
    r1.color_ramp.elements[1].color = (0.82, 0.81, 0.79, 1.0)
    nt.links.new(n1.outputs["Fac"], r1.inputs["Fac"])
    n2 = nt.nodes.new("ShaderNodeTexNoise")
    n2.inputs["Scale"].default_value = 9.0
    n2.inputs["Detail"].default_value = 5.0
    r2 = nt.nodes.new("ShaderNodeValToRGB")
    r2.color_ramp.elements[0].position = 0.45
    r2.color_ramp.elements[0].color = (0.55, 0.54, 0.52, 1.0)
    r2.color_ramp.elements[1].position = 0.55
    r2.color_ramp.elements[1].color = (0.97, 0.96, 0.94, 1.0)
    nt.links.new(n2.outputs["Fac"], r2.inputs["Fac"])
    mix = nt.nodes.new("ShaderNodeMixRGB")
    mix.blend_type = 'MIX'
    mix.inputs[0].default_value = 0.35
    nt.links.new(r1.outputs["Color"], mix.inputs[1])
    nt.links.new(r2.outputs["Color"], mix.inputs[2])
    nt.links.new(mix.outputs["Color"], bsdf.inputs["Base Color"])
    _noise_bump(mat, scale=6.0, strength=0.12, distance=0.02)
    return mat


def make_materials():
    """建全部材质，存进全局表 M。"""
    global M
    # 石灰华：暖奶油色，粗糙石感
    m = _principled("石灰华", (0.86, 0.79, 0.67), roughness=0.55)
    _noise_color(m, 6.0, (0.90, 0.83, 0.70), (0.76, 0.68, 0.54))
    _noise_bump(m, scale=5.0, detail=2.0, strength=0.35, distance=0.05)
    M["石灰华"] = m
    # 大理石
    M["大理石"] = _make_marble()
    # 香槟不锈钢（柜台包边）：暖金色拉丝金属
    m = _principled("香槟钢", (0.82, 0.72, 0.58), roughness=0.32, metallic=1.0)
    _noise_bump(m, scale=20.0, detail=2.0, strength=0.05, distance=0.01)
    M["香槟钢"] = m
    # 不锈钢（冷却架、层炉拉手）
    M["不锈钢"] = _principled("不锈钢", (0.75, 0.76, 0.78), roughness=0.28, metallic=1.0)
    # 哑光黑金属（层炉外壳、排烟罩）
    M["哑光黑"] = _principled("哑光黑", (0.03, 0.03, 0.035), roughness=0.45, metallic=0.6)
    # 玻璃 / 竖纹玻璃
    M["玻璃"] = _glass("玻璃")
    M["竖纹玻璃"] = _glass("竖纹玻璃", fluted=True)
    # 胡桃木（深棕）/ 白橡木（浅）
    m = _principled("胡桃木", (0.23, 0.13, 0.07), roughness=0.5)
    _noise_color(m, 8.0, (0.28, 0.16, 0.08), (0.16, 0.09, 0.04))
    _noise_bump(m, scale=12.0, detail=3.0, strength=0.15, distance=0.02)
    M["胡桃木"] = m
    m = _principled("白橡木", (0.72, 0.58, 0.42), roughness=0.55)
    _noise_color(m, 8.0, (0.78, 0.63, 0.46), (0.62, 0.48, 0.33))
    _noise_bump(m, scale=12.0, detail=3.0, strength=0.12, distance=0.02)
    M["白橡木"] = m
    # 黄铜（吊灯）
    M["黄铜"] = _principled("黄铜", (0.72, 0.52, 0.22), roughness=0.28, metallic=1.0)
    # 可颂：金黄，带烘焙色斑和酥皮起伏
    m = _principled("可颂", (0.72, 0.42, 0.13), roughness=0.55)
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Subsurface Weight"].default_value = 0.15
    # 注意：Blender 4.3+ 的 Principled BSDF 已取消 "Subsurface Color" 插口，
    # 次表面散射的颜色改由 Base Color 决定（本材质 Base Color 已是金黄），故不另设。
    _noise_color(m, 8.0, (0.85, 0.55, 0.20), (0.55, 0.30, 0.08))
    _noise_bump(m, scale=10.0, detail=3.0, strength=0.3, distance=0.03)
    M["可颂"] = m
    # 石器（托盘、碗碟）：暖白哑光陶瓷
    M["石器"] = _principled("石器", (0.92, 0.89, 0.82), roughness=0.35)
    # 面团：浅米色
    m = _principled("面团", (0.93, 0.88, 0.75), roughness=0.7)
    _noise_bump(m, scale=8.0, detail=2.0, strength=0.2, distance=0.02)
    M["面团"] = m
    # 纸袋 / 面粉袋：粗糙米色
    m = _principled("纸袋", (0.78, 0.68, 0.50), roughness=0.9)
    _noise_bump(m, scale=6.0, detail=2.0, strength=0.5, distance=0.05)
    M["纸袋"] = m
    # 谷物（玻璃罐里的馅料）：颗粒感暖棕
    m = _principled("谷物", (0.80, 0.68, 0.45), roughness=0.9)
    _noise_bump(m, scale=14.0, detail=3.0, strength=0.6, distance=0.05)
    M["谷物"] = m
    # 深色（碗内、控制面板）
    M["深色"] = _principled("深色", (0.12, 0.10, 0.09), roughness=0.85)
    # 自发光：炉内暖光 / 吊灯灯泡
    M["炉内暖光"] = _emission("炉内暖光", (1.0, 0.55, 0.18), 4.0)
    M["灯泡暖光"] = _emission("灯泡暖光", (1.0, 0.72, 0.38), 3.0)
    M["面板亮点"] = _emission("面板亮点", (1.0, 0.6, 0.25), 2.0)
    return M


# ----------------------------------------------------------------------
# 几何小工具
# ----------------------------------------------------------------------

def _box(name, loc, dims, mat, bevel=0.0):
    """长方体，loc 是中心点，dims 是 (长x, 深y, 高z)。"""
    bpy.ops.mesh.primitive_cube_add(location=loc)
    obj = bpy.context.active_object
    obj.name = name
    obj.dimensions = dims
    _apply_scale(obj)
    if mat:
        obj.data.materials.append(mat)
    if bevel > 0:
        mod = obj.modifiers.new("倒角", 'BEVEL')
        mod.width = bevel
        mod.segments = 2
        mod.limit_method = 'ANGLE'
    return _link(obj)


def _cyl(name, loc, radius, depth, mat, rot=(0, 0, 0), vertices=24):
    """圆柱，loc 是中心点，默认轴沿 z。"""
    bpy.ops.mesh.primitive_cylinder_add(radius=radius, depth=depth, vertices=vertices,
                                        location=loc, rotation=rot)
    obj = bpy.context.active_object
    obj.name = name
    if mat:
        obj.data.materials.append(mat)
    return _link(obj)


def _cone(name, loc, r_bottom, r_top, depth, mat, rot=(0, 0, 0), vertices=24):
    """截头锥，loc 是中心点，默认轴沿 z。"""
    bpy.ops.mesh.primitive_cone_add(radius1=r_bottom, radius2=r_top, depth=depth,
                                    vertices=vertices, location=loc, rotation=rot)
    obj = bpy.context.active_object
    obj.name = name
    if mat:
        obj.data.materials.append(mat)
    return _link(obj)


def _bowl(name, loc, mat, r=0.09, scale=1.0):
    """碗：截头锥碗身 + 深色圆片假装碗口。loc 是碗底。返回 [碗身, 碗口]。"""
    body = _cone(name, (loc[0], loc[1], loc[2] + 0.035 * scale),
                 0.05 * scale, r, 0.07 * scale, mat, vertices=24)
    _smooth(body)
    inner = _cyl(name + "_碗口", (loc[0], loc[1], loc[2] + 0.068 * scale),
                 r * 0.85, 0.006, M["深色"], vertices=24)
    return [body, inner]


def _plate_stack(name, loc, mat, n=3):
    """一摞盘子：n 只薄圆盘叠放。loc 是摞底。返回盘子列表。"""
    objs = []
    for i in range(n):
        objs.append(_cyl("%s_%d" % (name, i), (loc[0], loc[1], loc[2] + 0.008 + i * 0.016),
                         0.11, 0.014, mat, vertices=28))
    return objs


# ----------------------------------------------------------------------
# 可颂：先做一只母版，再 link 复制摆放（省内存、省时间）
# ----------------------------------------------------------------------

def _make_croissant_base():
    """可颂母版：锥体弯成牛角形，压扁一点，藏起来只当模板。"""
    bpy.ops.mesh.primitive_cone_add(vertices=12, radius1=0.048, radius2=0.012,
                                    depth=0.26, location=(0, 0, 0),
                                    rotation=(0, math.radians(90), 0))
    obj = bpy.context.active_object
    obj.name = "可颂_母版"
    _apply_scale(obj)  # 把 90 度旋转烘进网格，弯曲才沿锥体长轴走
    mod = obj.modifiers.new("弯曲", 'SIMPLE_DEFORM')
    mod.deform_method = 'BEND'
    mod.deform_axis = 'X'
    mod.angle = 1.9  # 约 109 度，弯成牛角
    _apply_modifier(obj, mod)
    obj.scale = (1.0, 1.0, 0.78)  # 压扁一点，更像可颂
    _apply_scale(obj)
    _smooth(obj)
    obj.data.materials.append(M["可颂"])
    obj.hide_render = True
    obj.hide_viewport = True
    return _link(obj)


def _place_croissant(base, loc, rot_z, scale=1.0):
    """在指定位置放一只可颂（link 复制，共用母版网格）。"""
    dup = base.copy()
    dup.name = "可颂"
    dup.location = loc
    dup.rotation_euler = (0.0, 0.0, rot_z)
    dup.scale = (scale, scale, scale)
    dup.hide_render = False
    dup.hide_viewport = False
    return _link(dup)


def _tray_with_croissants(base, cx, cy, z, n=3):
    """一只石盘 + 上面 n 只可颂。z 是盘底高度。"""
    objs = [_box("石盘", (cx, cy, z + 0.01), (0.62, 0.5, 0.02), M["石器"], bevel=0.005)]
    for j in range(n):
        dx = (j - (n - 1) / 2.0) * 0.2
        objs.append(_place_croissant(
            base, (cx + dx, cy, z + 0.055),
            random.uniform(-0.25, 0.25), scale=random.uniform(0.92, 1.05)))
    return objs


# ----------------------------------------------------------------------
# 1. 中央石灰华柜台
# ----------------------------------------------------------------------

def build_counter():
    """中央石灰华柜台：约 4.2 长 × 1.1 深 × 1.05 高，中心 (0.3, 0.2)。"""
    objs = []
    cx, cy = 0.3, 0.2
    # 柜身：石灰华
    objs.append(_box("柜台_柜身", (cx, cy, 0.50), (4.2, 1.1, 1.0), M["石灰华"]))
    # 台面：略出头，带小倒角
    objs.append(_box("柜台_台面", (cx, cy, 1.03), (4.3, 1.2, 0.06), M["石灰华"], bevel=0.01))
    # 香槟不锈钢包边：台面下沿一圈
    objs.append(_box("柜台_钢带", (cx, cy, 0.965), (4.24, 1.14, 0.07), M["香槟钢"]))
    # 底部不锈钢踢脚
    objs.append(_box("柜台_踢脚", (cx, cy, 0.05), (4.0, 1.0, 0.10), M["香槟钢"]))
    # 正面两条竖向不锈钢条（参考图里柜台正面的装饰条）
    for sx in (cx - 1.9, cx + 1.9):
        objs.append(_box("柜台_竖钢条", (sx, cy - 0.56, 0.50), (0.04, 0.02, 0.90), M["香槟钢"]))
    return objs


# ----------------------------------------------------------------------
# 2. 柜台顶部的无框低铁玻璃展示柜
# ----------------------------------------------------------------------

def build_display_case(croissant_base):
    """玻璃展示柜：约 4.0 × 0.9 × 0.45，坐在柜台上；柜里 5 盘可颂 + 2 只石质托盘架。"""
    objs = []
    cx, cy, z0 = 0.3, 0.2, 1.06  # 柜底高度 = 台面顶
    h = 0.45
    # 五块玻璃：顶、前、后、左、右（无框，只留玻璃本身）
    objs.append(_box("展示柜_顶玻璃", (cx, cy, z0 + h), (4.0, 0.9, 0.01), M["玻璃"]))
    objs.append(_box("展示柜_前玻璃", (cx, cy - 0.45, z0 + h / 2), (4.0, 0.01, h), M["玻璃"]))
    objs.append(_box("展示柜_后玻璃", (cx, cy + 0.45, z0 + h / 2), (4.0, 0.01, h), M["玻璃"]))
    objs.append(_box("展示柜_左玻璃", (cx - 2.0, cy, z0 + h / 2), (0.01, 0.9, h), M["玻璃"]))
    objs.append(_box("展示柜_右玻璃", (cx + 2.0, cy, z0 + h / 2), (0.01, 0.9, h), M["玻璃"]))
    # 柜里 5 盘可颂，沿柜台排开
    for i in range(5):
        tx = cx - 1.44 + i * 0.72
        objs += _tray_with_croissants(croissant_base, tx, cy, z0)
    # 右端两只石质托盘架（参考图里柜内右边的白色高脚托盘）
    for sx, sy in ((1.95, 0.30), (1.95, -0.25)):
        objs.append(_cyl("托盘架_底座", (sx, sy, z0 + 0.01), 0.09, 0.02, M["石器"]))
        objs.append(_cyl("托盘架_支柱", (sx, sy, z0 + 0.06), 0.02, 0.08, M["石器"]))
        objs.append(_cyl("托盘架_托盘", (sx, sy, z0 + 0.11), 0.13, 0.015, M["石器"]))
    return objs


# ----------------------------------------------------------------------
# 3. 后方哑光黑三层商用层炉
# ----------------------------------------------------------------------

def build_deck_oven():
    """三层层炉：约 1.8 宽 × 1.0 深 × 2.2 高，中心 (1.8, 2.2)，炉门朝相机（-y）。"""
    objs = []
    cx, cy = 1.8, 2.25  # 炉身中心（炉身比门靠后 0.05，门组件装在前面）
    # 炉身：哑光黑（前脸在 y=1.8）
    objs.append(_box("层炉_炉身", (cx, cy, 1.10), (1.8, 0.9, 2.2), M["哑光黑"]))
    # 顶盖略出头
    objs.append(_box("层炉_顶盖", (cx, cy, 2.24), (1.9, 0.95, 0.08), M["哑光黑"]))
    # 四只炉脚
    for fx in (cx - 0.8, cx + 0.8):
        for fy in (cy - 0.38, cy + 0.38):
            objs.append(_cyl("层炉_炉脚", (fx, fy, 0.04), 0.04, 0.08, M["深色"]))
    # 三层炉门：每层 = 边框条 + 玻璃 + 炉内暖光面
    for i, dz in enumerate((0.55, 1.15, 1.75)):
        # 炉内暖光面（在玻璃后、炉身前脸前，透过玻璃看是暖光）
        objs.append(_box("层炉_炉内暖光_%d" % (i + 1), (cx, 1.78, dz), (1.30, 0.01, 0.32), M["炉内暖光"]))
        # 门玻璃
        objs.append(_box("层炉_门玻璃_%d" % (i + 1), (cx, 1.74, dz), (1.34, 0.015, 0.36), M["玻璃"]))
        # 门框：上下两条 + 左右两条
        objs.append(_box("层炉_门框上_%d" % (i + 1), (cx, 1.75, dz + 0.24), (1.50, 0.03, 0.06), M["哑光黑"]))
        objs.append(_box("层炉_门框下_%d" % (i + 1), (cx, 1.75, dz - 0.24), (1.50, 0.03, 0.06), M["哑光黑"]))
        objs.append(_box("层炉_门框左_%d" % (i + 1), (cx - 0.72, 1.75, dz), (0.06, 0.03, 0.42), M["哑光黑"]))
        objs.append(_box("层炉_门框右_%d" % (i + 1), (cx + 0.72, 1.75, dz), (0.06, 0.03, 0.42), M["哑光黑"]))
        # 门拉手：横向不锈钢杆
        objs.append(_cyl("层炉_拉手_%d" % (i + 1), (cx, 1.70, dz + 0.30), 0.015, 1.20,
                         M["不锈钢"], rot=(0, math.radians(90), 0)))
    # 右侧控制面板 + 三个亮点
    objs.append(_box("层炉_控制面板", (2.62, 1.79, 1.15), (0.24, 0.02, 1.90), M["深色"]))
    for dz in (0.60, 1.15, 1.70):
        objs.append(_box("层炉_面板亮点", (2.62, 1.775, dz), (0.06, 0.01, 0.06), M["面板亮点"]))
    # 上方排烟罩
    objs.append(_box("层炉_排烟罩", (cx, 2.40, 2.95), (1.7, 0.70, 0.45), M["哑光黑"]))
    return objs


# ----------------------------------------------------------------------
# 4. 层炉两侧不锈钢冷却架 ×2
# ----------------------------------------------------------------------

def build_cooling_rack(croissant_base, cx, cy):
    """一只冷却架：4 根立柱 + 6 层架子，每层 3 只可颂。中心 (cx, cy)。"""
    objs = []
    # 4 根立柱
    for px in (cx - 0.28, cx + 0.28):
        for py in (cy - 0.24, cy + 0.24):
            objs.append(_cyl("冷却架_立柱", (px, py, 0.95), 0.015, 1.90, M["不锈钢"]))
    # 6 层架子 + 每层 3 只可颂
    for i in range(6):
        sz = 0.25 + i * 0.28
        objs.append(_box("冷却架_层板", (cx, cy, sz), (0.58, 0.50, 0.02), M["不锈钢"]))
        for j, dx in enumerate((-0.17, 0.0, 0.17)):
            objs.append(_place_croissant(
                croissant_base, (cx + dx, cy, sz + 0.045),
                random.uniform(-0.3, 0.3), scale=random.uniform(0.92, 1.05)))
    return objs


def build_cooling_racks(croissant_base):
    """两只冷却架，分列层炉左右。"""
    objs = []
    objs += build_cooling_rack(croissant_base, 0.55, 2.2)   # 左架
    objs += build_cooling_rack(croissant_base, 3.05, 2.2)   # 右架
    return objs


# ----------------------------------------------------------------------
# 5. 右侧胡桃木 + 白橡木吊柜（贴右墙 x=4）
# ----------------------------------------------------------------------

def build_wall_cabinets():
    """右墙整排柜：上层吊柜（竖纹玻璃门，柜里有碗碟）、中层开放层板、
    大理石挡水板、下层柜 + 大理石台面。沿 y 从 -0.6 到 2.8。"""
    objs = []
    # ---- 上层吊柜：做成空腔（背板+顶底+侧板），前面装竖纹玻璃门 ----
    # 背板 / 顶板 / 底板 / 两侧板
    objs.append(_box("吊柜_背板", (3.965, 1.1, 2.60), (0.03, 3.4, 0.90), M["胡桃木"]))
    objs.append(_box("吊柜_顶板", (3.80, 1.1, 3.035), (0.36, 3.4, 0.03), M["胡桃木"]))
    objs.append(_box("吊柜_底板", (3.80, 1.1, 2.165), (0.36, 3.4, 0.03), M["胡桃木"]))
    objs.append(_box("吊柜_左侧板", (3.80, -0.585, 2.60), (0.36, 0.03, 0.90), M["胡桃木"]))
    objs.append(_box("吊柜_右侧板", (3.80, 2.785, 2.60), (0.36, 0.03, 0.90), M["胡桃木"]))
    # 中间层板
    objs.append(_box("吊柜_中层板", (3.79, 1.1, 2.60), (0.33, 3.34, 0.025), M["白橡木"]))
    # 柜内碗碟：下层（z=2.18）与上层（z=2.62）交错放
    for y in (-0.2, 1.4):
        objs += _bowl("吊柜_碗", (3.79, y, 2.18), M["石器"])
    for y in (0.6, 2.2):
        objs += _plate_stack("吊柜_盘", (3.79, y, 2.18), M["石器"])
    for y in (0.2, 1.8):
        objs += _bowl("吊柜_碗", (3.79, y, 2.62), M["石器"])
    for y in (1.0, 2.5):
        objs += _plate_stack("吊柜_盘", (3.79, y, 2.62), M["石器"])
    # 5 扇竖纹玻璃门 + 胡桃木边框条
    for i, dy in enumerate((-0.28, 0.40, 1.08, 1.76, 2.44)):
        objs.append(_box("吊柜_玻璃门_%d" % (i + 1), (3.605, dy, 2.60),
                         (0.015, 0.56, 0.76), M["竖纹玻璃"]))
        objs.append(_box("吊柜_门框上_%d" % (i + 1), (3.615, dy, 3.005),
                         (0.015, 0.66, 0.05), M["胡桃木"]))
        objs.append(_box("吊柜_门框下_%d" % (i + 1), (3.615, dy, 2.195),
                         (0.015, 0.66, 0.05), M["胡桃木"]))
        objs.append(_box("吊柜_门框左_%d" % (i + 1), (3.615, dy - 0.305, 2.60),
                         (0.015, 0.05, 0.76), M["胡桃木"]))
        objs.append(_box("吊柜_门框右_%d" % (i + 1), (3.615, dy + 0.305, 2.60),
                         (0.015, 0.05, 0.76), M["胡桃木"]))
    # ---- 中层开放层板（吊柜下方，摆碗碟）----
    objs.append(_box("层板", (3.80, 1.1, 1.92), (0.34, 3.4, 0.03), M["胡桃木"]))
    for y in (-0.3, 0.5, 1.3, 2.1):
        objs += _bowl("层板_碗", (3.80, y, 1.935), M["石器"])
    for y in (0.9, 1.7, 2.5):
        objs += _plate_stack("层板_盘", (3.80, y, 1.935), M["石器"])
    # ---- 大理石挡水板（台面与层板之间贴墙）----
    objs.append(_box("挡水板", (3.985, 1.1, 1.425), (0.02, 3.4, 0.95), M["大理石"]))
    # ---- 下层柜 + 大理石台面 ----
    objs.append(_box("下柜_柜身", (3.68, 1.1, 0.45), (0.60, 3.4, 0.90), M["胡桃木"]))
    objs.append(_box("下柜_台面", (3.66, 1.1, 0.925), (0.68, 3.5, 0.05), M["大理石"], bevel=0.01))
    # 两扇柜门 + 中间四格抽屉
    for dy in (-0.35, 2.35):
        objs.append(_box("下柜_柜门", (3.375, dy, 0.45), (0.02, 1.00, 0.78), M["胡桃木"]))
    for j, dz in enumerate((0.22, 0.42, 0.62, 0.82)):
        objs.append(_box("下柜_抽屉_%d" % (j + 1), (3.375, 1.10, dz),
                         (0.02, 0.90, 0.16), M["胡桃木"]))
        objs.append(_cyl("下柜_抽屉拉手_%d" % (j + 1), (3.36, 1.10, dz), 0.008, 0.30,
                         M["不锈钢"], rot=(math.radians(90), 0, 0)))
    return objs


# ----------------------------------------------------------------------
# 6. 大理石岛台
# ----------------------------------------------------------------------

def build_marble_island(croissant_base):
    """大理石岛台：约 2.0 × 0.9 × 0.9，中心 (0.5, 1.4)，台面带纹路大理石。"""
    objs = []
    cx, cy = 0.5, 1.4
    objs.append(_box("岛台_柜身", (cx, cy, 0.43), (2.0, 0.9, 0.86), M["胡桃木"]))
    objs.append(_box("岛台_台面", (cx, cy, 0.89), (2.1, 1.0, 0.06), M["大理石"], bevel=0.01))
    # 台面上一张摊开的面皮
    objs.append(_box("岛台_面皮", (-0.25, 1.35, 0.93), (0.45, 0.32, 0.02), M["面团"], bevel=0.005))
    # 台面上两只可颂
    objs.append(_place_croissant(croissant_base, (0.95, 1.25, 0.955), 0.4))
    objs.append(_place_croissant(croissant_base, (1.15, 1.60, 0.955), -0.5))
    return objs


# ----------------------------------------------------------------------
# 7. 5 盏黄铜吊灯灯体（只做灯体，不做光源）
# ----------------------------------------------------------------------

def build_pendant_lights():
    """5 盏黄铜吊灯：细线 + 黄铜灯罩，吊在柜台上方，x 从 -1.5 到 2.2 排开。
    其中 4 盏圆柱罩、1 盏锥形罩（参考图中间那盏是锥形）。灯泡是灯体的一部分，
    真正的光源由舞台部分加。"""
    objs = []
    for i, px in enumerate((-1.5, -0.75, 0.0, 1.0, 2.2)):
        if i == 3:
            # 锥形罩：下口大、上口小
            objs.append(_cone("吊灯_锥形罩", (px, 0.2, 2.64), 0.16, 0.03, 0.18, M["黄铜"], vertices=32))
            shade_top = 2.73
            bulb_z = 2.56
        else:
            # 圆柱罩
            objs.append(_cyl("吊灯_圆柱罩", (px, 0.2, 2.62), 0.055, 0.24, M["黄铜"], vertices=24))
            shade_top = 2.74
            bulb_z = 2.51
        # 细线：从天花板（z=3.4）垂到灯罩顶
        cord_len = 3.4 - shade_top
        objs.append(_cyl("吊灯_细线", (px, 0.2, shade_top + cord_len / 2),
                         0.008, cord_len, M["深色"], vertices=8))
        # 灯泡：罩口内一小片暖光圆盘
        objs.append(_cyl("吊灯_灯泡", (px, 0.2, bulb_z), 0.045, 0.005, M["灯泡暖光"], vertices=16))
    return objs


# ----------------------------------------------------------------------
# 8. 小物件：擀面杖、面粉袋、石盘、玻璃罐等点缀
# ----------------------------------------------------------------------

def build_small_props(croissant_base):
    """小物件：岛台上的擀面杖、后方木台 + 托盘、面粉袋、玻璃罐、纸袋、石碗。"""
    objs = []
    # 擀面杖：放在大理石岛台上（主辊 + 两端手柄）
    objs.append(_cyl("擀面杖_主辊", (0.10, 1.45, 0.955), 0.035, 0.50,
                     M["白橡木"], rot=(0, math.radians(90), 0)))
    for hx in (-0.29, 0.49):
        objs.append(_cyl("擀面杖_手柄", (hx, 1.45, 0.955), 0.014, 0.09,
                         M["白橡木"], rot=(0, math.radians(90), 0)))
    # 后方木台（展示柜后、左侧）：木台 + 两盘可颂（参考图里透过玻璃看到的那排）
    objs.append(_box("后木台_台身", (-1.4, 1.05, 0.425), (1.6, 0.5, 0.85), M["胡桃木"]))
    objs.append(_box("后木台_台面", (-1.4, 1.05, 0.87), (1.65, 0.55, 0.04), M["白橡木"], bevel=0.005))
    for tx in (-1.75, -1.05):
        objs += _tray_with_croissants(croissant_base, tx, 1.05, 0.89)
    # 面粉袋：两只靠后墙、层炉左边
    for i, (sx, sy) in enumerate(((0.0, 2.75), (0.35, 2.78))):
        sack = _box("面粉袋_%d" % (i + 1), (sx, sy, 0.225), (0.35, 0.18, 0.45), M["纸袋"], bevel=0.03)
        sack.rotation_euler = (0.0, 0.0, random.uniform(-0.12, 0.12))
    # 下柜台面上的玻璃罐 ×3（玻璃外壁 + 谷物内芯 + 木盖）
    for i, jy in enumerate((0.20, 0.55, 0.90)):
        objs.append(_cyl("玻璃罐_%d" % (i + 1), (3.62, jy, 1.05), 0.085, 0.20, M["玻璃"], vertices=24))
        objs.append(_cyl("玻璃罐_谷物_%d" % (i + 1), (3.62, jy, 1.02), 0.07, 0.13, M["谷物"], vertices=16))
        objs.append(_cyl("玻璃罐_木盖_%d" % (i + 1), (3.62, jy, 1.16), 0.085, 0.02, M["胡桃木"], vertices=24))
    # 下柜台面上的纸袋 ×2 + 一只石碗
    for i, by in enumerate((1.50, 1.85)):
        objs.append(_box("纸袋_%d" % (i + 1), (3.62, by, 1.09), (0.16, 0.12, 0.28), M["纸袋"], bevel=0.01))
    objs += _bowl("石碗", (3.62, 2.50, 0.95), M["石器"], r=0.11)
    return objs


# ----------------------------------------------------------------------
# 入口：建全部家具和物件
# ----------------------------------------------------------------------

def build_furniture():
    """建全部家具和物件，返回物件列表。"""
    global FURNITURE_COLL
    FURNITURE_COLL = _ensure_collection("家具")
    make_materials()
    random.seed(20261210)  # 固定随机种子：每次跑出来的摆法一致
    croissant_base = _make_croissant_base()

    objs = []
    objs += build_counter()                    # 1. 中央石灰华柜台
    objs += build_display_case(croissant_base)  # 2. 玻璃展示柜 + 盘中可颂
    objs += build_deck_oven()                  # 3. 三层层炉
    objs += build_cooling_racks(croissant_base)  # 4. 两侧冷却架
    objs += build_wall_cabinets()              # 5. 右侧吊柜整排
    objs += build_marble_island(croissant_base)  # 6. 大理石岛台
    objs += build_pendant_lights()             # 7. 5 盏黄铜吊灯灯体
    objs += build_small_props(croissant_base)  # 8. 小物件

    print("[家具] 完成：%d 件物件（含 %d 只可颂实例）"
          % (len(objs), sum(1 for o in objs if o.name == "可颂")))
    return objs


if __name__ == "__main__":
    build_furniture()
