import math
import os
import random
import bpy
import bmesh
from mathutils import Vector, Matrix


def log_stage(msg: str) -> None:
    print(f"[STAGE] {msg}", flush=True)


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    log_stage("场景清空完成")


def mix_color_node(nodes, links, fac_socket, col_a, col_b):
    """Blender 4.x safe color mix node."""
    mix = nodes.new(type="ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MIX"
    color_inputs = [s for s in mix.inputs if s.type == "RGBA"]
    color_outputs = [s for s in mix.outputs if s.type == "RGBA"]
    if fac_socket is not None:
        links.new(fac_socket, mix.inputs[0])
    if isinstance(col_a, tuple):
        color_inputs[0].default_value = col_a
    else:
        links.new(col_a, color_inputs[0])
    if isinstance(col_b, tuple):
        color_inputs[1].default_value = col_b
    else:
        links.new(col_b, color_inputs[1])
    return color_outputs[0]


def create_oak_herringbone_material() -> bpy.types.Material:
    mat = bpy.data.materials.new(name="Mat_Herringbone_Oak")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (900, 0)

    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (600, 0)
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    # Per-plank random attribute & local plank UV
    attr_rand = nodes.new("ShaderNodeAttribute")
    attr_rand.attribute_name = "plank_rand"
    attr_rand.location = (-850, 200)

    tex_coord = nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-850, -50)

    # Offset UV per plank so grain doesn't repeat across adjacent planks
    comb_off = nodes.new("ShaderNodeCombineXYZ")
    comb_off.location = (-650, 150)
    links.new(attr_rand.outputs["Fac"], comb_off.inputs["X"])

    math_off_y = nodes.new("ShaderNodeMath")
    math_off_y.operation = "MULTIPLY"
    math_off_y.inputs[1].default_value = 3.71
    math_off_y.location = (-650, 250)
    links.new(attr_rand.outputs["Fac"], math_off_y.inputs[0])
    links.new(math_off_y.outputs["Value"], comb_off.inputs["Y"])

    vec_add = nodes.new("ShaderNodeVectorMath")
    vec_add.operation = "ADD"
    vec_add.location = (-450, 50)
    links.new(tex_coord.outputs["UV"], vec_add.inputs[0])
    links.new(comb_off.outputs["Vector"], vec_add.inputs[1])

    # Wood grain along plank length (UV.x)
    mapping = nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (1.6, 18.0, 1.0)
    mapping.location = (-280, 50)
    links.new(vec_add.outputs["Vector"], mapping.inputs["Vector"])

    noise_warp = nodes.new("ShaderNodeTexNoise")
    noise_warp.inputs["Scale"].default_value = 4.5
    noise_warp.inputs["Detail"].default_value = 6.0
    noise_warp.inputs["Roughness"].default_value = 0.65
    noise_warp.location = (-100, 200)
    links.new(mapping.outputs["Vector"], noise_warp.inputs["Vector"])

    wave = nodes.new("ShaderNodeTexWave")
    wave.wave_type = "BANDS"
    wave.bands_direction = "Y"
    wave.wave_profile = "SIN"
    wave.inputs["Scale"].default_value = 6.5
    wave.inputs["Distortion"].default_value = 5.5
    wave.inputs["Detail"].default_value = 6.0
    wave.inputs["Detail Scale"].default_value = 1.8
    wave.location = (-100, -40)
    links.new(mapping.outputs["Vector"], wave.inputs["Vector"])

    # Fine pores
    noise_fine = nodes.new("ShaderNodeTexNoise")
    noise_fine.inputs["Scale"].default_value = 65.0
    noise_fine.inputs["Detail"].default_value = 8.0
    noise_fine.location = (-100, -280)
    links.new(mapping.outputs["Vector"], noise_fine.inputs["Vector"])

    grain_mix = nodes.new("ShaderNodeMath")
    grain_mix.operation = "MULTIPLY_ADD"
    grain_mix.inputs[1].default_value = 0.72
    grain_mix.location = (100, -20)
    links.new(wave.outputs["Fac"], grain_mix.inputs[0])

    fine_scaled = nodes.new("ShaderNodeMath")
    fine_scaled.operation = "MULTIPLY"
    fine_scaled.inputs[1].default_value = 0.28
    fine_scaled.location = (-80, -460)
    links.new(noise_fine.outputs["Fac"], fine_scaled.inputs[0])
    links.new(fine_scaled.outputs["Value"], grain_mix.inputs[2])

    # Warm honey/natural oak color ramp
    ramp_wood = nodes.new("ShaderNodeValToRGB")
    ramp_wood.location = (260, 120)
    elts = ramp_wood.color_ramp.elements
    elts[0].position = 0.15
    elts[0].color = (0.19, 0.115, 0.062, 1.0)
    elts[1].position = 0.85
    elts[1].color = (0.39, 0.255, 0.145, 1.0)
    mid = ramp_wood.color_ramp.elements.new(0.5)
    mid.color = (0.29, 0.185, 0.102, 1.0)
    links.new(grain_mix.outputs["Value"], ramp_wood.inputs["Fac"])

    # Per-plank tone variation (subtle light/dark oak boards)
    ramp_plank = nodes.new("ShaderNodeValToRGB")
    ramp_plank.location = (260, 340)
    ramp_plank.color_ramp.elements[0].position = 0.0
    ramp_plank.color_ramp.elements[0].color = (0.78, 0.75, 0.72, 1.0)
    ramp_plank.color_ramp.elements[1].position = 1.0
    ramp_plank.color_ramp.elements[1].color = (1.16, 1.12, 1.06, 1.0)
    links.new(attr_rand.outputs["Fac"], ramp_plank.inputs["Fac"])

    mult_col = nodes.new("ShaderNodeMix")
    mult_col.data_type = "RGBA"
    mult_col.blend_type = "MULTIPLY"
    mult_col.inputs[0].default_value = 1.0
    mult_col.location = (440, 220)
    c_in = [s for s in mult_col.inputs if s.type == "RGBA"]
    c_out = [s for s in mult_col.outputs if s.type == "RGBA"]
    links.new(ramp_wood.outputs["Color"], c_in[0])
    links.new(ramp_plank.outputs["Color"], c_in[1])
    links.new(c_out[0], bsdf.inputs["Base Color"])

    # Satin matte oak roughness (0.32 .. 0.48)
    ramp_rough = nodes.new("ShaderNodeValToRGB")
    ramp_rough.location = (260, -140)
    ramp_rough.color_ramp.elements[0].position = 0.15
    ramp_rough.color_ramp.elements[0].color = (0.32, 0.32, 0.32, 1.0)
    ramp_rough.color_ramp.elements[1].position = 0.90
    ramp_rough.color_ramp.elements[1].color = (0.48, 0.48, 0.48, 1.0)
    links.new(grain_mix.outputs["Value"], ramp_rough.inputs["Fac"])
    links.new(ramp_rough.outputs["Color"], bsdf.inputs["Roughness"])

    # Subtle bump for wood grain
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.06
    bump.inputs["Distance"].default_value = 0.002
    bump.location = (420, -280)
    links.new(grain_mix.outputs["Value"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    return mat


def create_subfloor_material() -> bpy.types.Material:
    mat = bpy.data.materials.new(name="Mat_Subfloor_Grout")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.045, 0.032, 0.022, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.85
    return mat


def create_cream_plaster_material() -> bpy.types.Material:
    mat = bpy.data.materials.new(name="Mat_Cream_Plaster")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (700, 0)

    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (420, 0)
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tex_coord = nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-600, 0)

    # Large soft limewash / plaster clouding
    noise_large = nodes.new("ShaderNodeTexNoise")
    noise_large.inputs["Scale"].default_value = 1.3
    noise_large.inputs["Detail"].default_value = 5.0
    noise_large.inputs["Roughness"].default_value = 0.6
    noise_large.location = (-360, 120)
    links.new(tex_coord.outputs["Object"], noise_large.inputs["Vector"])

    # Fine plaster grain
    noise_fine = nodes.new("ShaderNodeTexNoise")
    noise_fine.inputs["Scale"].default_value = 28.0
    noise_fine.inputs["Detail"].default_value = 8.0
    noise_fine.inputs["Roughness"].default_value = 0.7
    noise_fine.location = (-360, -140)
    links.new(tex_coord.outputs["Object"], noise_fine.inputs["Vector"])

    # Warm cream palette
    col_out = mix_color_node(
        nodes,
        links,
        noise_large.outputs["Fac"],
        (0.76, 0.70, 0.61, 1.0),
        (0.87, 0.82, 0.73, 1.0),
    )
    links.new(col_out, bsdf.inputs["Base Color"])

    # Subtle roughness variation
    ramp_r = nodes.new("ShaderNodeValToRGB")
    ramp_r.location = (120, -60)
    ramp_r.color_ramp.elements[0].position = 0.2
    ramp_r.color_ramp.elements[0].color = (0.72, 0.72, 0.72, 1.0)
    ramp_r.color_ramp.elements[1].position = 0.85
    ramp_r.color_ramp.elements[1].color = (0.88, 0.88, 0.88, 1.0)
    links.new(noise_large.outputs["Fac"], ramp_r.inputs["Fac"])
    links.new(ramp_r.outputs["Color"], bsdf.inputs["Roughness"])

    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.04
    bump.inputs["Distance"].default_value = 0.003
    bump.location = (200, -240)
    links.new(noise_fine.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    return mat


def create_baseboard_material() -> bpy.types.Material:
    mat = bpy.data.materials.new(name="Mat_Baseboard")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.85, 0.82, 0.76, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.45
    return mat


def create_black_frame_material() -> bpy.types.Material:
    mat = bpy.data.materials.new(name="Mat_Black_Steel_Frame")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (520, 0)

    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (240, 0)
    bsdf.inputs["Base Color"].default_value = (0.025, 0.027, 0.030, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.75
    bsdf.inputs["Roughness"].default_value = 0.34
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tex_coord = nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-300, -120)
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 40.0
    noise.inputs["Detail"].default_value = 4.0
    noise.location = (-100, -120)
    links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])

    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.03
    bump.inputs["Distance"].default_value = 0.001
    bump.location = (60, -120)
    links.new(noise.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    return mat


def create_glass_material() -> bpy.types.Material:
    """Blender 4.x architectural glass using Transmission Weight + shadow-ray transparency."""
    mat = bpy.data.materials.new(name="Mat_Window_Glass")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (650, 0)

    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (120, 120)
    bsdf.inputs["Base Color"].default_value = (0.96, 0.98, 0.99, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.02
    bsdf.inputs["IOR"].default_value = 1.52
    bsdf.inputs["Transmission Weight"].default_value = 1.0

    transp = nodes.new("ShaderNodeBsdfTransparent")
    transp.location = (120, -180)
    transp.inputs["Color"].default_value = (0.98, 0.98, 0.98, 1.0)

    lp = nodes.new("ShaderNodeLightPath")
    lp.location = (120, 320)

    mix_sh = nodes.new("ShaderNodeMixShader")
    mix_sh.location = (430, 0)
    links.new(lp.outputs["Is Shadow Ray"], mix_sh.inputs["Fac"])
    links.new(bsdf.outputs["BSDF"], mix_sh.inputs[1])
    links.new(transp.outputs["BSDF"], mix_sh.inputs[2])
    links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])

    return mat


def build_herringbone_floor(mat_oak: bpy.types.Material, mat_subfloor: bpy.types.Material) -> None:
    """
    Mathematically exact 45-degree herringbone oak planks with zero gaps,
    zero overlaps, and zero misalignment.
    Each plank has a 0.8mm inset bevel seam over a dark subfloor.
    """
    # Subfloor plane
    bm_sub = bmesh.new()
    bmesh.ops.create_cube(bm_sub, size=1.0)
    for v in bm_sub.verts:
        v.co.x *= 8.70
        v.co.y *= 6.30
        v.co.z = -0.02 if v.co.z < 0 else -0.0025
    mesh_sub = bpy.data.meshes.new("Subfloor_Mesh")
    bm_sub.to_mesh(mesh_sub)
    bm_sub.free()
    obj_sub = bpy.data.objects.new("Subfloor", mesh_sub)
    obj_sub.data.materials.append(mat_subfloor)
    bpy.context.collection.objects.link(obj_sub)

    # Herringbone parameters
    w = 0.095        # plank width (9.5 cm)
    k = 5            # aspect ratio -> plank length = 47.5 cm
    inset = 0.0008   # 0.8 mm half-seam -> 1.6 mm clean micro-grout
    bevel_h = 0.0012 # subtle chamfer depth
    thickness = 0.015
    inv_sqrt2 = 1.0 / math.sqrt(2.0)

    def uv_to_xy(u: float, v: float):
        return (u - v) * inv_sqrt2 * w, (u + v) * inv_sqrt2 * w

    bm = bmesh.new()
    rand_layer = bm.faces.layers.float.new("plank_rand")
    uv_layer = bm.loops.layers.uv.new("UVMap")

    rng = random.Random(42)

    def add_plank(u0: float, u1: float, v0: float, v1: float, along_u: bool) -> None:
        # Shrink slightly in local u, v for crisp micro-seam without overlap
        du = inset / w
        dv = inset / w
        ua, ub = u0 + du, u1 - du
        va, vb = v0 + dv, v1 - dv

        # Check rough bounding box against room [-4.15, 4.15] x [-3.15, 3.15]
        corners_uv = [(ua, va), (ub, va), (ub, vb), (ua, vb)]
        corners_xy = [uv_to_xy(u, v) for u, v in corners_uv]
        xs = [p[0] for p in corners_xy]
        ys = [p[1] for p in corners_xy]
        if max(xs) < -4.15 or min(xs) > 4.15 or max(ys) < -3.15 or min(ys) > 3.15:
            return

        # Top face (z=0) and slightly wider body down to -thickness for clean bevel
        top_verts = [bm.verts.new((x, y, 0.0)) for x, y in corners_xy]

        # Outer bottom ring for subtle chamfered edge
        uc0, uc1 = u0 + du * 0.25, u1 - du * 0.25
        vc0, vc1 = v0 + dv * 0.25, v1 - dv * 0.25
        chamfer_xy = [uv_to_xy(u, v) for u, v in [(uc0, vc0), (uc1, vc0), (uc1, vc1), (uc0, vc1)]]
        mid_verts = [bm.verts.new((x, y, -bevel_h)) for x, y in chamfer_xy]
        bot_verts = [bm.verts.new((x, y, -thickness)) for x, y in chamfer_xy]

        r_val = rng.random()

        f_top = bm.faces.new(top_verts)
        f_top[rand_layer] = r_val
        f_top.smooth = False

        # Assign plank-aligned UVs (length along U, width along V)
        uv_coords = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)] if along_u else [(0.0, 0.0), (0.0, 1.0), (1.0, 1.0), (1.0, 0.0)]
        for loop, uv in zip(f_top.loops, uv_coords):
            loop[uv_layer].uv = uv

        for i in range(4):
            j = (i + 1) % 4
            f_bevel = bm.faces.new([top_verts[i], mid_verts[i], mid_verts[j], top_verts[j]])
            f_bevel[rand_layer] = r_val
            f_side = bm.faces.new([mid_verts[i], bot_verts[i], bot_verts[j], mid_verts[j]])
            f_side[rand_layer] = r_val

    # Tile the entire [-4.15, 4.15] x [-3.15, 3.15] region using exact 2k-strip herringbone
    # Max |u|, |v| needed: (4.15 + 3.15) * sqrt(2) / w ~ 109
    max_uv = int(math.ceil((4.2 + 3.2) * math.sqrt(2.0) / w)) + k + 4
    t_min = -max_uv // k - 2
    t_max = max_uv // k + 2
    s_min = -max_uv - 2
    s_max = max_uv + 2

    for t in range(t_min, t_max + 1):
        u_shift = 2 * k * t
        for s in range(s_min, s_max + 1):
            # Horizontal-in-(u,v) plank: [s + u_shift, s + k + u_shift] x [s, s + 1]
            add_plank(s + u_shift, s + k + u_shift, s, s + 1, along_u=True)
            # Vertical-in-(u,v) plank: [s + u_shift, s + 1 + u_shift] x [s + 1, s + 1 + k]
            add_plank(s + u_shift, s + 1 + u_shift, s + 1, s + 1 + k, along_u=False)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("Herringbone_Floor_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    obj_floor = bpy.data.objects.new("Herringbone_Floor", mesh)
    obj_floor.data.materials.append(mat_oak)
    bpy.context.collection.objects.link(obj_floor)
    log_stage("地板完成")


def add_box(name: str, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float, mat: bpy.types.Material):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    cx, cy, cz = 0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1)
    sx, sy, sz = (x1 - x0), (y1 - y0), (z1 - z0)
    for v in bm.verts:
        v.co.x = cx + v.co.x * sx
        v.co.y = cy + v.co.y * sy
        v.co.z = cz + v.co.z * sz
    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.data.materials.append(mat)
    bpy.context.collection.objects.link(obj)
    return obj


def build_walls_and_ceiling(mat_wall: bpy.types.Material, mat_baseboard: bpy.types.Material):
    wall_t = 0.35
    # Window openings on left wall (x = -4.0): 4 tall windows, z = 0.5..2.9
    win_spans = [
        (-2.64, -1.59),
        (-1.23, -0.18),
        (0.18, 1.23),
        (1.59, 2.64),
    ]
    pier_spans = [
        (-3.00, -2.64),
        (-1.59, -1.23),
        (-0.18, 0.18),
        (1.23, 1.59),
        (2.64, 3.00),
    ]

    # Left wall bottom apron (z = 0.0 .. 0.5) & top header (z = 2.9 .. 3.4)
    add_box("Wall_Left_Bottom", -4.0 - wall_t, -4.0, -3.00, 3.00, 0.0, 0.5, mat_wall)
    add_box("Wall_Left_Top", -4.0 - wall_t, -4.0, -3.00, 3.00, 2.9, 3.4, mat_wall)

    # Left wall vertical piers (z = 0.5 .. 2.9)
    for idx, (y0, y1) in enumerate(pier_spans, start=1):
        add_box(f"Wall_Left_Pier_{idx}", -4.0 - wall_t, -4.0, y0, y1, 0.5, 2.9, mat_wall)

    # Back wall (y = 3.0 .. 3.35)
    add_box("Wall_Back", -4.0 - wall_t, 4.0 + wall_t, 3.0, 3.0 + wall_t, 0.0, 3.4, mat_wall)

    # Right wall (x = 4.0 .. 4.35)
    add_box("Wall_Right", 4.0, 4.0 + wall_t, -3.0, 3.0 + wall_t, 0.0, 3.4, mat_wall)

    # Ceiling (z = 3.4 .. 3.65); front wall y = -3 is left open for camera
    add_box("Ceiling", -4.0 - wall_t, 4.0 + wall_t, -3.0, 3.0 + wall_t, 3.4, 3.65, mat_wall)

    # Clean baseboards along left, back, and right walls
    bb_h = 0.095
    bb_t = 0.015
    add_box("Baseboard_Left", -4.0, -4.0 + bb_t, -3.0, 3.0, 0.0, bb_h, mat_baseboard)
    add_box("Baseboard_Back", -4.0, 4.0, 3.0 - bb_t, 3.0, 0.0, bb_h, mat_baseboard)
    add_box("Baseboard_Right", 4.0 - bb_t, 4.0, -3.0, 3.0, 0.0, bb_h, mat_baseboard)

    log_stage("墙体与天花板完成")
    return win_spans


def build_left_windows(win_spans, mat_frame: bpy.types.Material, mat_glass: bpy.types.Material) -> None:
    """4 tall black-steel windows on left wall (x = -4), each 2 columns x 3 rows, z = 0.5..2.9."""
    z0, z1 = 0.5, 2.9
    x_center = -4.16
    frame_depth = 0.065
    outer_t = 0.042
    mullion_t = 0.028
    glass_t = 0.006

    fx0 = x_center - frame_depth * 0.5
    fx1 = x_center + frame_depth * 0.5

    for idx, (y0, y1) in enumerate(win_spans, start=1):
        # Perimeter frame
        add_box(f"Win_{idx}_Frame_Bot", fx0, fx1, y0, y1, z0, z0 + outer_t, mat_frame)
        add_box(f"Win_{idx}_Frame_Top", fx0, fx1, y0, y1, z1 - outer_t, z1, mat_frame)
        add_box(f"Win_{idx}_Frame_L", fx0, fx1, y0, y0 + outer_t, z0 + outer_t, z1 - outer_t, mat_frame)
        add_box(f"Win_{idx}_Frame_R", fx0, fx1, y1 - outer_t, y1, z0 + outer_t, z1 - outer_t, mat_frame)

        # 1 center vertical mullion -> 2 columns
        ym = 0.5 * (y0 + y1)
        add_box(
            f"Win_{idx}_Mullion_V",
            fx0 + 0.006,
            fx1 - 0.006,
            ym - mullion_t * 0.5,
            ym + mullion_t * 0.5,
            z0 + outer_t,
            z1 - outer_t,
            mat_frame,
        )

        # 2 horizontal transoms -> 3 rows
        inner_h = (z1 - outer_t) - (z0 + outer_t)
        for row_i in (1, 2):
            zr = (z0 + outer_t) + inner_h * (row_i / 3.0)
            add_box(
                f"Win_{idx}_Transom_H{row_i}",
                fx0 + 0.006,
                fx1 - 0.006,
                y0 + outer_t,
                y1 - outer_t,
                zr - mullion_t * 0.5,
                zr + mullion_t * 0.5,
                mat_frame,
            )

        # Glass pane
        add_box(
            f"Win_{idx}_Glass",
            x_center - glass_t * 0.5,
            x_center + glass_t * 0.5,
            y0 + outer_t,
            y1 - outer_t,
            z0 + outer_t,
            z1 - outer_t,
            mat_glass,
        )

    log_stage("左墙窗户完成")


def setup_lighting() -> None:
    # World: soft warm ambient fill so shadows stay luminous and never dead black
    world = bpy.data.worlds.new("Warm_Ambient_World")
    bpy.context.scene.world = world
    world.use_nodes = True
    wnodes = world.node_tree.nodes
    wlinks = world.node_tree.links
    wnodes.clear()

    w_out = wnodes.new("ShaderNodeOutputWorld")
    w_out.location = (300, 0)
    w_bg = wnodes.new("ShaderNodeBackground")
    w_bg.location = (60, 0)
    w_bg.inputs["Color"].default_value = (0.96, 0.88, 0.76, 1.0)
    w_bg.inputs["Strength"].default_value = 0.45
    wlinks.new(w_bg.outputs["Background"], w_out.inputs["Surface"])

    # Primary key: low-angle warm sunlight streaming from left (-X, slight -Y) into room (+X, slight +Y)
    sun_data = bpy.data.lights.new(name="Sun_Key", type="SUN")
    sun_data.color = (1.0, 0.72, 0.42)
    sun_data.energy = 8.5
    sun_data.angle = math.radians(1.1)  # Crisp geometric window-frame shadows

    sun_obj = bpy.data.objects.new(name="Sun_Key", object_data=sun_data)
    bpy.context.collection.objects.link(sun_obj)
    sun_obj.location = (-8.0, -2.0, 4.0)

    # Direction vector: elevation ~22.5 deg, azimuth ~19 deg toward +Y
    elev = math.radians(22.5)
    azim = math.radians(19.0)
    sun_dir = Vector((
        math.cos(elev) * math.cos(azim),
        math.cos(elev) * math.sin(azim),
        -math.sin(elev),
    )).normalized()
    sun_obj.rotation_euler = sun_dir.to_track_quat("-Z", "Y").to_euler()

    # Soft warm bounce fill from the open camera side (-Y) so shadow areas aren't crushed
    fill_data = bpy.data.lights.new(name="Fill_Warm_Bounce", type="AREA")
    fill_data.shape = "RECTANGLE"
    fill_data.size = 6.0
    fill_data.size_y = 2.8
    fill_data.color = (1.0, 0.90, 0.78)
    fill_data.energy = 35.0
    fill_obj = bpy.data.objects.new(name="Fill_Warm_Bounce", object_data=fill_data)
    bpy.context.collection.objects.link(fill_obj)
    fill_obj.location = (0.5, -3.6, 1.7)
    fill_dir = (Vector((0.0, 1.0, 1.5)) - fill_obj.location).normalized()
    fill_obj.rotation_euler = fill_dir.to_track_quat("-Z", "Y").to_euler()

    log_stage("灯光与世界环境完成")


def setup_camera() -> None:
    cam_data = bpy.data.cameras.new(name="Main_Camera")
    cam_data.lens = 24.0
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.05
    cam_data.clip_end = 100.0

    cam_obj = bpy.data.objects.new(name="Main_Camera", object_data=cam_data)
    bpy.context.collection.objects.link(cam_obj)

    cam_pos = Vector((2.6, -2.7, 1.9))
    target_pos = Vector((0.3, 0.2, 1.0))
    cam_obj.location = cam_pos

    # Level horizontal look direction for architectural vertical-line correction,
    # then compensate vertical target offset with lens shift_y
    horiz_target = Vector((target_pos.x, target_pos.y, cam_pos.z))
    horiz_dir = (horiz_target - cam_pos).normalized()
    cam_obj.rotation_euler = horiz_dir.to_track_quat("-Z", "Y").to_euler()

    dist_xy = (horiz_target - cam_pos).length
    delta_z = target_pos.z - cam_pos.z
    cam_data.shift_y = (delta_z / dist_xy) * (cam_data.lens / cam_data.sensor_width)

    bpy.context.scene.camera = cam_obj
    log_stage("相机设置完成")


def configure_render_and_run() -> None:
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 64
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.015
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 8
    scene.cycles.transparent_max_bounces = 8

    # Prefer GPU if available, otherwise CPU
    prefs = bpy.context.preferences.addons.get("cycles")
    device_set = False
    if prefs:
        cprefs = prefs.preferences
        for dev_type in ("OPTIX", "CUDA", "METAL", "HIP"):
            try:
                cprefs.compute_device_type = dev_type
                cprefs.get_devices()
                if any(d.type == dev_type for d in cprefs.devices):
                    for d in cprefs.devices:
                        d.use = True
                    scene.cycles.device = "GPU"
                    device_set = True
                    break
            except Exception:
                continue
    if not device_set:
        scene.cycles.device = "CPU"

    scene.render.resolution_x = 1280
    scene.render.resolution_y = 720
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"

    # Natural contrast color management
    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium Contrast"
    except Exception:
        scene.view_settings.view_transform = "Filmic"
        scene.view_settings.look = "Medium Contrast"
    scene.view_settings.exposure = 0.0

    script_dir = os.path.dirname(os.path.abspath(__file__))
    out_path = os.path.join(script_dir, "render-stage-empty.png")
    scene.render.filepath = out_path

    log_stage(f"开始渲染 -> {out_path}")
    bpy.ops.render.render(write_still=True)
    log_stage("渲染完成")


def main() -> None:
    clear_scene()

    mat_oak = create_oak_herringbone_material()
    mat_subfloor = create_subfloor_material()
    mat_wall = create_cream_plaster_material()
    mat_baseboard = create_baseboard_material()
    mat_frame = create_black_frame_material()
    mat_glass = create_glass_material()
    log_stage("材质创建完成")

    build_herringbone_floor(mat_oak, mat_subfloor)
    win_spans = build_walls_and_ceiling(mat_wall, mat_baseboard)
    build_left_windows(win_spans, mat_frame, mat_glass)

    setup_lighting()
    setup_camera()
    configure_render_and_run()
    log_stage("DONE")


if __name__ == "__main__":
    main()