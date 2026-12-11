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
    wave.inputs["Scale"].default_value = 8.0
    wave.inputs["Distortion"].default_value = 8.5
    wave.inputs["Detail"].default_value = 7.0
    wave.inputs["Detail Scale"].default_value = 2.2
    wave.location = (-100, -40)
    links.new(mapping.outputs["Vector"], wave.inputs["Vector"])

    # Contrast boost on wave grain
    ramp_wave = nodes.new("ShaderNodeValToRGB")
    ramp_wave.location = (60, -40)
    ramp_wave.color_ramp.elements[0].position = 0.22
    ramp_wave.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp_wave.color_ramp.elements[1].position = 0.78
    ramp_wave.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    links.new(wave.outputs["Fac"], ramp_wave.inputs["Fac"])

    # Fine pores
    noise_fine = nodes.new("ShaderNodeTexNoise")
    noise_fine.inputs["Scale"].default_value = 75.0
    noise_fine.inputs["Detail"].default_value = 8.0
    noise_fine.location = (-100, -280)
    links.new(mapping.outputs["Vector"], noise_fine.inputs["Vector"])

    grain_mix = nodes.new("ShaderNodeMath")
    grain_mix.operation = "MULTIPLY_ADD"
    grain_mix.inputs[1].default_value = 0.76
    grain_mix.location = (180, -20)
    links.new(ramp_wave.outputs["Color"], grain_mix.inputs[0])

    fine_scaled = nodes.new("ShaderNodeMath")
    fine_scaled.operation = "MULTIPLY"
    fine_scaled.inputs[1].default_value = 0.24
    fine_scaled.location = (-80, -460)
    links.new(noise_fine.outputs["Fac"], fine_scaled.inputs[0])
    links.new(fine_scaled.outputs["Value"], grain_mix.inputs[2])

    # Warm honey oak color ramp (wider dark-to-warm-honey contrast)
    ramp_wood = nodes.new("ShaderNodeValToRGB")
    ramp_wood.location = (280, 120)
    elts = ramp_wood.color_ramp.elements
    elts[0].position = 0.18
    elts[0].color = (0.11, 0.055, 0.022, 1.0)
    elts[1].position = 0.82
    elts[1].color = (0.52, 0.325, 0.155, 1.0)
    mid = ramp_wood.color_ramp.elements.new(0.50)
    mid.color = (0.31, 0.175, 0.075, 1.0)
    links.new(grain_mix.outputs["Value"], ramp_wood.inputs["Fac"])

    # Per-plank tone variation (0.65 .. 1.30)
    ramp_plank = nodes.new("ShaderNodeValToRGB")
    ramp_plank.location = (280, 340)
    ramp_plank.color_ramp.elements[0].position = 0.0
    ramp_plank.color_ramp.elements[0].color = (0.65, 0.61, 0.57, 1.0)
    ramp_plank.color_ramp.elements[1].position = 1.0
    ramp_plank.color_ramp.elements[1].color = (1.30, 1.24, 1.15, 1.0)
    links.new(attr_rand.outputs["Fac"], ramp_plank.inputs["Fac"])

    mult_col = nodes.new("ShaderNodeMix")
    mult_col.data_type = "RGBA"
    mult_col.blend_type = "MULTIPLY"
    mult_col.inputs[0].default_value = 1.0
    mult_col.location = (460, 220)
    c_in = [s for s in mult_col.inputs if s.type == "RGBA"]
    c_out = [s for s in mult_col.outputs if s.type == "RGBA"]
    links.new(ramp_wood.outputs["Color"], c_in[0])
    links.new(ramp_plank.outputs["Color"], c_in[1])
    links.new(c_out[0], bsdf.inputs["Base Color"])

    # Satin matte oak roughness (0.30 .. 0.48)
    ramp_rough = nodes.new("ShaderNodeValToRGB")
    ramp_rough.location = (280, -140)
    ramp_rough.color_ramp.elements[0].position = 0.15
    ramp_rough.color_ramp.elements[0].color = (0.30, 0.30, 0.30, 1.0)
    ramp_rough.color_ramp.elements[1].position = 0.88
    ramp_rough.color_ramp.elements[1].color = (0.48, 0.48, 0.48, 1.0)
    links.new(grain_mix.outputs["Value"], ramp_rough.inputs["Fac"])
    links.new(ramp_rough.outputs["Color"], bsdf.inputs["Roughness"])

    # Stronger bump for wood grain (0.15)
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.15
    bump.inputs["Distance"].default_value = 0.003
    bump.location = (440, -280)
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
    out.location = (760, 0)

    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (460, 0)
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tex_coord = nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-700, 0)

    noise_large = nodes.new("ShaderNodeTexNoise")
    noise_large.inputs["Scale"].default_value = 1.4
    noise_large.inputs["Detail"].default_value = 6.0
    noise_large.inputs["Roughness"].default_value = 0.65
    noise_large.location = (-440, 140)
    links.new(tex_coord.outputs["Object"], noise_large.inputs["Vector"])

    ramp_cloud = nodes.new("ShaderNodeValToRGB")
    ramp_cloud.location = (-200, 140)
    ramp_cloud.color_ramp.elements[0].position = 0.28
    ramp_cloud.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp_cloud.color_ramp.elements[1].position = 0.72
    ramp_cloud.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    links.new(noise_large.outputs["Fac"], ramp_cloud.inputs["Fac"])

    noise_fine = nodes.new("ShaderNodeTexNoise")
    noise_fine.inputs["Scale"].default_value = 85.0
    noise_fine.inputs["Detail"].default_value = 10.0
    noise_fine.inputs["Roughness"].default_value = 0.75
    noise_fine.location = (-440, -160)
    links.new(tex_coord.outputs["Object"], noise_fine.inputs["Vector"])

    ramp_fine = nodes.new("ShaderNodeValToRGB")
    ramp_fine.location = (-200, -160)
    ramp_fine.color_ramp.elements[0].position = 0.30
    ramp_fine.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp_fine.color_ramp.elements[1].position = 0.70
    ramp_fine.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    links.new(noise_fine.outputs["Fac"], ramp_fine.inputs["Fac"])

    col_out = mix_color_node(
        nodes,
        links,
        ramp_cloud.outputs["Color"],
        (0.58, 0.52, 0.44, 1.0),
        (0.93, 0.88, 0.79, 1.0),
    )
    links.new(col_out, bsdf.inputs["Base Color"])

    ramp_r = nodes.new("ShaderNodeValToRGB")
    ramp_r.location = (140, -40)
    ramp_r.color_ramp.elements[0].position = 0.15
    ramp_r.color_ramp.elements[0].color = (0.70, 0.70, 0.70, 1.0)
    ramp_r.color_ramp.elements[1].position = 0.85
    ramp_r.color_ramp.elements[1].color = (0.90, 0.90, 0.90, 1.0)
    links.new(ramp_cloud.outputs["Color"], ramp_r.inputs["Fac"])
    links.new(ramp_r.outputs["Color"], bsdf.inputs["Roughness"])

    bump_mix = nodes.new("ShaderNodeMath")
    bump_mix.operation = "MULTIPLY_ADD"
    bump_mix.inputs[1].default_value = 0.75
    bump_mix.location = (40, -240)
    links.new(ramp_fine.outputs["Color"], bump_mix.inputs[0])

    cloud_scaled = nodes.new("ShaderNodeMath")
    cloud_scaled.operation = "MULTIPLY"
    cloud_scaled.inputs[1].default_value = 0.25
    cloud_scaled.location = (40, -390)
    links.new(ramp_cloud.outputs["Color"], cloud_scaled.inputs[0])
    links.new(cloud_scaled.outputs["Value"], bump_mix.inputs[2])

    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.15
    bump.inputs["Distance"].default_value = 0.004
    bump.location = (240, -240)
    links.new(bump_mix.outputs["Value"], bump.inputs["Height"])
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


def create_skylight_panel_material() -> bpy.types.Material:
    """Warm sunlit exterior sky gradient backdrop visible above Parisian buildings."""
    mat = bpy.data.materials.new(name="Mat_Exterior_Skylight_Panel")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (560, 0)

    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-380, 0)
    sep = nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-180, 0)
    links.new(tc.outputs["Generated"], sep.inputs["Vector"])

    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.location = (40, 0)
    ramp.color_ramp.elements[0].position = 0.20
    ramp.color_ramp.elements[0].color = (1.0, 0.92, 0.78, 1.0)
    ramp.color_ramp.elements[1].position = 0.85
    ramp.color_ramp.elements[1].color = (0.86, 0.92, 1.0, 1.0)
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])

    emit = nodes.new("ShaderNodeEmission")
    emit.location = (320, 0)
    emit.inputs["Strength"].default_value = 6.5
    links.new(ramp.outputs["Color"], emit.inputs["Color"])
    links.new(emit.outputs["Emission"], out.inputs["Surface"])

    return mat


def create_street_materials() -> dict:
    """Materials for exterior Parisian limestone buildings, dark windows, roofs, and trees."""
    mat_stone = bpy.data.materials.new(name="Mat_Paris_Limestone")
    mat_stone.use_nodes = True
    nodes = mat_stone.node_tree.nodes
    links = mat_stone.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.78
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nodes.new("ShaderNodeTexCoord")
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 1.8
    noise.inputs["Detail"].default_value = 5.0
    links.new(tc.outputs["Object"], noise.inputs["Vector"])
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.25
    ramp.color_ramp.elements[0].color = (0.64, 0.56, 0.44, 1.0)
    ramp.color_ramp.elements[1].position = 0.78
    ramp.color_ramp.elements[1].color = (0.86, 0.79, 0.66, 1.0)
    links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])

    mat_win = bpy.data.materials.new(name="Mat_Paris_Building_Window")
    mat_win.use_nodes = True
    bsdf_w = mat_win.node_tree.nodes.get("Principled BSDF")
    bsdf_w.inputs["Base Color"].default_value = (0.045, 0.052, 0.065, 1.0)
    bsdf_w.inputs["Roughness"].default_value = 0.14
    bsdf_w.inputs["Specular IOR Level"].default_value = 0.7

    mat_roof = bpy.data.materials.new(name="Mat_Paris_Zinc_Roof")
    mat_roof.use_nodes = True
    bsdf_r = mat_roof.node_tree.nodes.get("Principled BSDF")
    bsdf_r.inputs["Base Color"].default_value = (0.16, 0.18, 0.20, 1.0)
    bsdf_r.inputs["Metallic"].default_value = 0.45
    bsdf_r.inputs["Roughness"].default_value = 0.55

    mat_foliage = bpy.data.materials.new(name="Mat_Street_Tree_Foliage")
    mat_foliage.use_nodes = True
    nodes_f = mat_foliage.node_tree.nodes
    links_f = mat_foliage.node_tree.links
    nodes_f.clear()
    out_f = nodes_f.new("ShaderNodeOutputMaterial")
    bsdf_f = nodes_f.new("ShaderNodeBsdfPrincipled")
    bsdf_f.inputs["Roughness"].default_value = 0.65
    links_f.new(bsdf_f.outputs["BSDF"], out_f.inputs["Surface"])

    tc_f = nodes_f.new("ShaderNodeTexCoord")
    n_f = nodes_f.new("ShaderNodeTexNoise")
    n_f.inputs["Scale"].default_value = 6.0
    n_f.inputs["Detail"].default_value = 5.0
    links_f.new(tc_f.outputs["Object"], n_f.inputs["Vector"])
    r_f = nodes_f.new("ShaderNodeValToRGB")
    r_f.color_ramp.elements[0].position = 0.25
    r_f.color_ramp.elements[0].color = (0.09, 0.19, 0.06, 1.0)
    r_f.color_ramp.elements[1].position = 0.78
    r_f.color_ramp.elements[1].color = (0.24, 0.38, 0.12, 1.0)
    links_f.new(n_f.outputs["Fac"], r_f.inputs["Fac"])
    links_f.new(r_f.outputs["Color"], bsdf_f.inputs["Base Color"])

    mat_trunk = bpy.data.materials.new(name="Mat_Street_Tree_Trunk")
    mat_trunk.use_nodes = True
    bsdf_t = mat_trunk.node_tree.nodes.get("Principled BSDF")
    bsdf_t.inputs["Base Color"].default_value = (0.14, 0.10, 0.07, 1.0)
    bsdf_t.inputs["Roughness"].default_value = 0.85

    return {
        "stone": mat_stone,
        "window": mat_win,
        "roof": mat_roof,
        "foliage": mat_foliage,
        "trunk": mat_trunk,
    }


def create_oven_materials() -> dict:
    """Procedural materials for the matte black 3-deck baking oven."""
    mat_body = bpy.data.materials.new(name="Mat_Oven_Matte_Black")
    mat_body.use_nodes = True
    nodes = mat_body.node_tree.nodes
    links = mat_body.node_tree.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (520, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (240, 0)
    bsdf.inputs["Base Color"].default_value = (0.020, 0.021, 0.024, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.45
    bsdf.inputs["Roughness"].default_value = 0.44
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-320, -140)
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 90.0
    noise.inputs["Detail"].default_value = 6.0
    noise.location = (-120, -140)
    links.new(tc.outputs["Object"], noise.inputs["Vector"])

    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.03
    bump.inputs["Distance"].default_value = 0.001
    bump.location = (60, -140)
    links.new(noise.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    mat_steel = bpy.data.materials.new(name="Mat_Oven_Brushed_Steel")
    mat_steel.use_nodes = True
    bsdf_s = mat_steel.node_tree.nodes.get("Principled BSDF")
    bsdf_s.inputs["Base Color"].default_value = (0.58, 0.59, 0.61, 1.0)
    bsdf_s.inputs["Metallic"].default_value = 0.92
    bsdf_s.inputs["Roughness"].default_value = 0.28

    mat_chamber_dark = bpy.data.materials.new(name="Mat_Oven_Chamber_Dark")
    mat_chamber_dark.use_nodes = True
    bsdf_cd = mat_chamber_dark.node_tree.nodes.get("Principled BSDF")
    bsdf_cd.inputs["Base Color"].default_value = (0.012, 0.012, 0.014, 1.0)
    bsdf_cd.inputs["Roughness"].default_value = 0.72

    mat_glow = bpy.data.materials.new(name="Mat_Oven_Chamber_Glow")
    mat_glow.use_nodes = True
    nodes_g = mat_glow.node_tree.nodes
    links_g = mat_glow.node_tree.links
    nodes_g.clear()
    out_g = nodes_g.new("ShaderNodeOutputMaterial")
    emit_g = nodes_g.new("ShaderNodeEmission")
    emit_g.inputs["Color"].default_value = (1.0, 0.48, 0.12, 1.0)
    emit_g.inputs["Strength"].default_value = 14.0
    links_g.new(emit_g.outputs["Emission"], out_g.inputs["Surface"])

    mat_hearth = bpy.data.materials.new(name="Mat_Oven_Hearth_Stone")
    mat_hearth.use_nodes = True
    bsdf_h = mat_hearth.node_tree.nodes.get("Principled BSDF")
    bsdf_h.inputs["Base Color"].default_value = (0.28, 0.21, 0.14, 1.0)
    bsdf_h.inputs["Roughness"].default_value = 0.88

    mat_baked_pastry = bpy.data.materials.new(name="Mat_Oven_Baked_Croissant")
    mat_baked_pastry.use_nodes = True
    bsdf_bp = mat_baked_pastry.node_tree.nodes.get("Principled BSDF")
    bsdf_bp.inputs["Base Color"].default_value = (0.16, 0.055, 0.014, 1.0)
    bsdf_bp.inputs["Roughness"].default_value = 0.34
    bsdf_bp.inputs["Coat Weight"].default_value = 0.40

    mat_glass = bpy.data.materials.new(name="Mat_Oven_Door_Glass")
    mat_glass.use_nodes = True
    nodes_gl = mat_glass.node_tree.nodes
    links_gl = mat_glass.node_tree.links
    nodes_gl.clear()

    out_gl = nodes_gl.new("ShaderNodeOutputMaterial")
    out_gl.location = (820, 0)
    bsdf_gl = nodes_gl.new("ShaderNodeBsdfPrincipled")
    bsdf_gl.location = (80, 140)
    bsdf_gl.inputs["Base Color"].default_value = (0.96, 0.88, 0.76, 1.0)
    bsdf_gl.inputs["Roughness"].default_value = 0.06
    bsdf_gl.inputs["IOR"].default_value = 1.52
    bsdf_gl.inputs["Transmission Weight"].default_value = 1.0

    lw_gl = nodes_gl.new("ShaderNodeLayerWeight")
    lw_gl.inputs["Blend"].default_value = 0.20
    lw_gl.location = (-140, 320)
    ramp_lw_gl = nodes_gl.new("ShaderNodeValToRGB")
    ramp_lw_gl.location = (80, 320)
    ramp_lw_gl.color_ramp.elements[0].position = 0.15
    ramp_lw_gl.color_ramp.elements[0].color = (0.06, 0.06, 0.06, 1.0)
    ramp_lw_gl.color_ramp.elements[1].position = 0.85
    ramp_lw_gl.color_ramp.elements[1].color = (0.28, 0.28, 0.28, 1.0)
    links_gl.new(lw_gl.outputs["Facing"], ramp_lw_gl.inputs["Fac"])

    glossy_gl = nodes_gl.new("ShaderNodeBsdfGlossy")
    glossy_gl.location = (80, -40)
    glossy_gl.inputs["Color"].default_value = (0.92, 0.90, 0.86, 1.0)
    glossy_gl.inputs["Roughness"].default_value = 0.04

    mix_refl_gl = nodes_gl.new("ShaderNodeMixShader")
    mix_refl_gl.location = (340, 140)
    links_gl.new(ramp_lw_gl.outputs["Color"], mix_refl_gl.inputs["Fac"])
    links_gl.new(bsdf_gl.outputs["BSDF"], mix_refl_gl.inputs[1])
    links_gl.new(glossy_gl.outputs["BSDF"], mix_refl_gl.inputs[2])

    transp_gl = nodes_gl.new("ShaderNodeBsdfTransparent")
    transp_gl.location = (340, -180)
    transp_gl.inputs["Color"].default_value = (0.94, 0.88, 0.80, 1.0)

    lp_gl = nodes_gl.new("ShaderNodeLightPath")
    lp_gl.location = (340, 340)

    mix_gl = nodes_gl.new("ShaderNodeMixShader")
    mix_gl.location = (580, 0)
    links_gl.new(lp_gl.outputs["Is Shadow Ray"], mix_gl.inputs["Fac"])
    links_gl.new(mix_refl_gl.outputs["Shader"], mix_gl.inputs[1])
    links_gl.new(transp_gl.outputs["BSDF"], mix_gl.inputs[2])
    links_gl.new(mix_gl.outputs["Shader"], out_gl.inputs["Surface"])

    mat_ctrl_bg = bpy.data.materials.new(name="Mat_Oven_Control_Face")
    mat_ctrl_bg.use_nodes = True
    bsdf_cb = mat_ctrl_bg.node_tree.nodes.get("Principled BSDF")
    bsdf_cb.inputs["Base Color"].default_value = (0.010, 0.011, 0.013, 1.0)
    bsdf_cb.inputs["Metallic"].default_value = 0.2
    bsdf_cb.inputs["Roughness"].default_value = 0.22

    mat_led = bpy.data.materials.new(name="Mat_Oven_Control_LED")
    mat_led.use_nodes = True
    nodes_l = mat_led.node_tree.nodes
    links_l = mat_led.node_tree.links
    nodes_l.clear()
    out_l = nodes_l.new("ShaderNodeOutputMaterial")
    emit_l = nodes_l.new("ShaderNodeEmission")
    emit_l.inputs["Color"].default_value = (1.0, 0.65, 0.22, 1.0)
    emit_l.inputs["Strength"].default_value = 4.0
    links_l.new(emit_l.outputs["Emission"], out_l.inputs["Surface"])

    return {
        "body": mat_body,
        "steel": mat_steel,
        "chamber_dark": mat_chamber_dark,
        "glow": mat_glow,
        "hearth": mat_hearth,
        "baked_pastry": mat_baked_pastry,
        "glass": mat_glass,
        "ctrl_bg": mat_ctrl_bg,
        "led": mat_led,
    }


def create_rack_materials() -> dict:
    """Procedural materials for stainless steel cooling racks, baking trays, and rich golden-brown croissants."""
    mat_steel = bpy.data.materials.new(name="Mat_Rack_Stainless_Steel")
    mat_steel.use_nodes = True
    bsdf_s = mat_steel.node_tree.nodes.get("Principled BSDF")
    bsdf_s.inputs["Base Color"].default_value = (0.64, 0.65, 0.67, 1.0)
    bsdf_s.inputs["Metallic"].default_value = 0.94
    bsdf_s.inputs["Roughness"].default_value = 0.24

    mat_wheel = bpy.data.materials.new(name="Mat_Rack_Caster_Wheel")
    mat_wheel.use_nodes = True
    bsdf_w = mat_wheel.node_tree.nodes.get("Principled BSDF")
    bsdf_w.inputs["Base Color"].default_value = (0.04, 0.04, 0.045, 1.0)
    bsdf_w.inputs["Roughness"].default_value = 0.65

    mat_tray = bpy.data.materials.new(name="Mat_Rack_Baking_Tray")
    mat_tray.use_nodes = True
    bsdf_t = mat_tray.node_tree.nodes.get("Principled BSDF")
    bsdf_t.inputs["Base Color"].default_value = (0.36, 0.37, 0.39, 1.0)
    bsdf_t.inputs["Metallic"].default_value = 0.82
    bsdf_t.inputs["Roughness"].default_value = 0.40

    # Rich golden-brown glossy egg-wash croissant material with clear laminated layer contrast
    mat_croissant = bpy.data.materials.new(name="Mat_Golden_Croissant")
    mat_croissant.use_nodes = True
    nodes = mat_croissant.node_tree.nodes
    links = mat_croissant.node_tree.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (820, 0)

    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (520, 0)
    bsdf.inputs["Coat Weight"].default_value = 0.55
    bsdf.inputs["Coat Roughness"].default_value = 0.14
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-720, -80)

    attr_seam = nodes.new("ShaderNodeAttribute")
    attr_seam.attribute_name = "layer_seam"
    attr_seam.location = (-720, 180)

    noise_bake = nodes.new("ShaderNodeTexNoise")
    noise_bake.inputs["Scale"].default_value = 24.0
    noise_bake.inputs["Detail"].default_value = 6.0
    noise_bake.inputs["Roughness"].default_value = 0.65
    noise_bake.location = (-480, 40)
    links.new(tc.outputs["Object"], noise_bake.inputs["Vector"])

    noise_flake = nodes.new("ShaderNodeTexNoise")
    noise_flake.inputs["Scale"].default_value = 140.0
    noise_flake.inputs["Detail"].default_value = 8.0
    noise_flake.inputs["Roughness"].default_value = 0.72
    noise_flake.location = (-480, -200)
    links.new(tc.outputs["Object"], noise_flake.inputs["Vector"])

    # Combine layer_seam (0 = deep crevice, 1 = puffed ridge) with bake noise
    seam_weighted = nodes.new("ShaderNodeMath")
    seam_weighted.operation = "MULTIPLY"
    seam_weighted.inputs[1].default_value = 0.72
    seam_weighted.location = (-240, 180)
    links.new(attr_seam.outputs["Fac"], seam_weighted.inputs[0])

    bake_weighted = nodes.new("ShaderNodeMath")
    bake_weighted.operation = "MULTIPLY"
    bake_weighted.inputs[1].default_value = 0.28
    bake_weighted.location = (-240, 20)
    links.new(noise_bake.outputs["Fac"], bake_weighted.inputs[0])

    bake_fac = nodes.new("ShaderNodeMath")
    bake_fac.operation = "ADD"
    bake_fac.location = (-40, 120)
    links.new(seam_weighted.outputs["Value"], bake_fac.inputs[0])
    links.new(bake_weighted.outputs["Value"], bake_fac.inputs[1])

    # Deep caramelized brown crevices -> rich golden-amber crust -> warm toasted highlights
    ramp_col = nodes.new("ShaderNodeValToRGB")
    ramp_col.location = (180, 160)
    elts = ramp_col.color_ramp.elements
    elts[0].position = 0.16
    elts[0].color = (0.19, 0.062, 0.014, 1.0)
    elts[1].position = 0.86
    elts[1].color = (0.60, 0.285, 0.068, 1.0)
    m1 = ramp_col.color_ramp.elements.new(0.45)
    m1.color = (0.36, 0.145, 0.030, 1.0)
    m2 = ramp_col.color_ramp.elements.new(0.68)
    m2.color = (0.49, 0.215, 0.045, 1.0)
    links.new(bake_fac.outputs["Value"], ramp_col.inputs["Fac"])
    links.new(ramp_col.outputs["Color"], bsdf.inputs["Base Color"])

    # Glossy outer crust (0.24) vs slightly more matte flaky creases (0.42)
    ramp_rough = nodes.new("ShaderNodeValToRGB")
    ramp_rough.location = (180, -60)
    ramp_rough.color_ramp.elements[0].position = 0.20
    ramp_rough.color_ramp.elements[0].color = (0.42, 0.42, 0.42, 1.0)
    ramp_rough.color_ramp.elements[1].position = 0.82
    ramp_rough.color_ramp.elements[1].color = (0.24, 0.24, 0.24, 1.0)
    links.new(bake_fac.outputs["Value"], ramp_rough.inputs["Fac"])
    links.new(ramp_rough.outputs["Color"], bsdf.inputs["Roughness"])

    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.16
    bump.inputs["Distance"].default_value = 0.0025
    bump.location = (280, -240)
    links.new(noise_flake.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    return {
        "steel": mat_steel,
        "wheel": mat_wheel,
        "tray": mat_tray,
        "croissant": mat_croissant,
    }


def create_counter_materials() -> dict:
    """
    Procedural natural travertine stone (organic sedimentary clouds + fine porous pits),
    champagne stainless trim, honed stone cake stands, and clear vitrine glass with green edge.
    """
    # 1. Natural warm-beige travertine stone (no uniform wave stripes)
    mat_trav = bpy.data.materials.new(name="Mat_Travertine_Stone")
    mat_trav.use_nodes = True
    nodes = mat_trav.node_tree.nodes
    links = mat_trav.node_tree.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (980, 0)

    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (680, 0)
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-920, 0)

    # Organic horizontally-stretched sedimentary veins (Noise, not Wave)
    map_vein = nodes.new("ShaderNodeMapping")
    map_vein.inputs["Scale"].default_value = (0.65, 0.65, 5.8)
    map_vein.location = (-700, 180)
    links.new(tc.outputs["Object"], map_vein.inputs["Vector"])

    noise_vein = nodes.new("ShaderNodeTexNoise")
    noise_vein.inputs["Scale"].default_value = 2.8
    noise_vein.inputs["Detail"].default_value = 9.0
    noise_vein.inputs["Roughness"].default_value = 0.70
    noise_vein.inputs["Distortion"].default_value = 0.85
    noise_vein.location = (-460, 220)
    links.new(map_vein.outputs["Vector"], noise_vein.inputs["Vector"])

    # Broad natural stone blotches across panels
    noise_cloud = nodes.new("ShaderNodeTexNoise")
    noise_cloud.inputs["Scale"].default_value = 0.95
    noise_cloud.inputs["Detail"].default_value = 5.0
    noise_cloud.inputs["Roughness"].default_value = 0.60
    noise_cloud.location = (-460, -20)
    links.new(tc.outputs["Object"], noise_cloud.inputs["Vector"])

    # Fine elongated travertine pores / pits
    map_pores = nodes.new("ShaderNodeMapping")
    map_pores.inputs["Scale"].default_value = (0.8, 0.8, 3.6)
    map_pores.location = (-700, -240)
    links.new(tc.outputs["Object"], map_pores.inputs["Vector"])

    noise_pores = nodes.new("ShaderNodeTexNoise")
    noise_pores.inputs["Scale"].default_value = 52.0
    noise_pores.inputs["Detail"].default_value = 10.0
    noise_pores.inputs["Roughness"].default_value = 0.78
    noise_pores.location = (-460, -260)
    links.new(map_pores.outputs["Vector"], noise_pores.inputs["Vector"])

    # Combine broad cloud (28%) + organic horizontal veins (72%)
    vein_w = nodes.new("ShaderNodeMath")
    vein_w.operation = "MULTIPLY"
    vein_w.inputs[1].default_value = 0.72
    vein_w.location = (-220, 200)
    links.new(noise_vein.outputs["Fac"], vein_w.inputs[0])

    cloud_w = nodes.new("ShaderNodeMath")
    cloud_w.operation = "MULTIPLY"
    cloud_w.inputs[1].default_value = 0.28
    cloud_w.location = (-220, 20)
    links.new(noise_cloud.outputs["Fac"], cloud_w.inputs[0])

    stone_fac = nodes.new("ShaderNodeMath")
    stone_fac.operation = "ADD"
    stone_fac.location = (-20, 140)
    links.new(vein_w.outputs["Value"], stone_fac.inputs[0])
    links.new(cloud_w.outputs["Value"], stone_fac.inputs[1])

    ramp_trav = nodes.new("ShaderNodeValToRGB")
    ramp_trav.location = (180, 200)
    elts = ramp_trav.color_ramp.elements
    elts[0].position = 0.30
    elts[0].color = (0.46, 0.37, 0.25, 1.0)
    elts[1].position = 0.72
    elts[1].color = (0.85, 0.77, 0.63, 1.0)
    mid = ramp_trav.color_ramp.elements.new(0.50)
    mid.color = (0.70, 0.60, 0.46, 1.0)
    links.new(stone_fac.outputs["Value"], ramp_trav.inputs["Fac"])

    # Tight pit mask for crisp travertine pinholes
    ramp_pits = nodes.new("ShaderNodeValToRGB")
    ramp_pits.location = (-40, -240)
    ramp_pits.color_ramp.elements[0].position = 0.62
    ramp_pits.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp_pits.color_ramp.elements[1].position = 0.73
    ramp_pits.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    links.new(noise_pores.outputs["Fac"], ramp_pits.inputs["Fac"])

    # Slightly darken the porous pits
    col_with_pits = mix_color_node(
        nodes,
        links,
        ramp_pits.outputs["Color"],
        ramp_trav.outputs["Color"],
        (0.36, 0.29, 0.20, 1.0),
    )
    links.new(col_with_pits, bsdf.inputs["Base Color"])

    ramp_rough = nodes.new("ShaderNodeValToRGB")
    ramp_rough.location = (220, -40)
    ramp_rough.color_ramp.elements[0].position = 0.0
    ramp_rough.color_ramp.elements[0].color = (0.40, 0.40, 0.40, 1.0)
    ramp_rough.color_ramp.elements[1].position = 1.0
    ramp_rough.color_ramp.elements[1].color = (0.74, 0.74, 0.74, 1.0)
    links.new(ramp_pits.outputs["Color"], ramp_rough.inputs["Fac"])
    links.new(ramp_rough.outputs["Color"], bsdf.inputs["Roughness"])

    # Combine fine grain + pit relief for bump
    bump_h = nodes.new("ShaderNodeMath")
    bump_h.operation = "MULTIPLY_ADD"
    bump_h.inputs[1].default_value = -0.65
    bump_h.location = (220, -260)
    links.new(ramp_pits.outputs["Color"], bump_h.inputs[0])
    links.new(noise_pores.outputs["Fac"], bump_h.inputs[2])

    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.20
    bump.inputs["Distance"].default_value = 0.003
    bump.location = (440, -240)
    links.new(bump_h.outputs["Value"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    # 2. Champagne brushed stainless steel trim
    mat_champ = bpy.data.materials.new(name="Mat_Champagne_Stainless")
    mat_champ.use_nodes = True
    bsdf_c = mat_champ.node_tree.nodes.get("Principled BSDF")
    bsdf_c.inputs["Base Color"].default_value = (0.66, 0.60, 0.52, 1.0)
    bsdf_c.inputs["Metallic"].default_value = 0.92
    bsdf_c.inputs["Roughness"].default_value = 0.26

    # 3. Frameless vitrine clear glass with subtle cool-green grazing reflection
    mat_vglass = bpy.data.materials.new(name="Mat_Vitrine_Clear_Glass")
    mat_vglass.use_nodes = True
    nodes_g = mat_vglass.node_tree.nodes
    links_g = mat_vglass.node_tree.links
    nodes_g.clear()

    out_g = nodes_g.new("ShaderNodeOutputMaterial")
    out_g.location = (820, 0)

    bsdf_g = nodes_g.new("ShaderNodeBsdfPrincipled")
    bsdf_g.location = (80, 140)
    bsdf_g.inputs["Base Color"].default_value = (0.90, 0.96, 0.93, 1.0)
    bsdf_g.inputs["Roughness"].default_value = 0.015
    bsdf_g.inputs["IOR"].default_value = 1.52
    bsdf_g.inputs["Transmission Weight"].default_value = 1.0

    # Grazing angle specular sheen so side glass panels catch visible light
    lw = nodes_g.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.22
    lw.location = (-160, 340)

    ramp_lw = nodes_g.new("ShaderNodeValToRGB")
    ramp_lw.location = (80, 340)
    ramp_lw.color_ramp.elements[0].position = 0.15
    ramp_lw.color_ramp.elements[0].color = (0.04, 0.04, 0.04, 1.0)
    ramp_lw.color_ramp.elements[1].position = 0.85
    ramp_lw.color_ramp.elements[1].color = (0.38, 0.38, 0.38, 1.0)
    links_g.new(lw.outputs["Facing"], ramp_lw.inputs["Fac"])

    glossy_g = nodes_g.new("ShaderNodeBsdfGlossy")
    glossy_g.location = (80, -40)
    glossy_g.inputs["Color"].default_value = (0.82, 0.95, 0.89, 1.0)
    glossy_g.inputs["Roughness"].default_value = 0.02

    mix_refl = nodes_g.new("ShaderNodeMixShader")
    mix_refl.location = (340, 140)
    links_g.new(ramp_lw.outputs["Color"], mix_refl.inputs["Fac"])
    links_g.new(bsdf_g.outputs["BSDF"], mix_refl.inputs[1])
    links_g.new(glossy_g.outputs["BSDF"], mix_refl.inputs[2])

    transp_g = nodes_g.new("ShaderNodeBsdfTransparent")
    transp_g.location = (340, -160)
    transp_g.inputs["Color"].default_value = (0.97, 0.99, 0.98, 1.0)

    lp_g = nodes_g.new("ShaderNodeLightPath")
    lp_g.location = (340, 340)

    mix_g = nodes_g.new("ShaderNodeMixShader")
    mix_g.location = (580, 0)
    links_g.new(lp_g.outputs["Is Shadow Ray"], mix_g.inputs["Fac"])
    links_g.new(mix_refl.outputs["Shader"], mix_g.inputs[1])
    links_g.new(transp_g.outputs["BSDF"], mix_g.inputs[2])
    links_g.new(mix_g.outputs["Shader"], out_g.inputs["Surface"])

    # 4. Polished tempered-glass green edge tint material
    mat_vglass_edge = bpy.data.materials.new(name="Mat_Vitrine_Glass_Green_Edge")
    mat_vglass_edge.use_nodes = True
    nodes_ge = mat_vglass_edge.node_tree.nodes
    links_ge = mat_vglass_edge.node_tree.links
    nodes_ge.clear()

    out_ge = nodes_ge.new("ShaderNodeOutputMaterial")
    out_ge.location = (520, 0)

    bsdf_ge = nodes_ge.new("ShaderNodeBsdfPrincipled")
    bsdf_ge.location = (200, 0)
    bsdf_ge.inputs["Base Color"].default_value = (0.34, 0.68, 0.56, 1.0)
    bsdf_ge.inputs["Roughness"].default_value = 0.06
    bsdf_ge.inputs["IOR"].default_value = 1.52
    bsdf_ge.inputs["Transmission Weight"].default_value = 0.82
    bsdf_ge.inputs["Coat Weight"].default_value = 0.6
    bsdf_ge.inputs["Coat Roughness"].default_value = 0.03
    links_ge.new(bsdf_ge.outputs["BSDF"], out_ge.inputs["Surface"])

    # 5. Warm stone pastry tray & pedestal cake stand with subtle stone grain
    mat_stand = bpy.data.materials.new(name="Mat_Display_Stone_Stand")
    mat_stand.use_nodes = True
    nodes_st = mat_stand.node_tree.nodes
    links_st = mat_stand.node_tree.links
    nodes_st.clear()

    out_st = nodes_st.new("ShaderNodeOutputMaterial")
    out_st.location = (620, 0)
    bsdf_st = nodes_st.new("ShaderNodeBsdfPrincipled")
    bsdf_st.location = (340, 0)
    links_st.new(bsdf_st.outputs["BSDF"], out_st.inputs["Surface"])

    tc_st = nodes_st.new("ShaderNodeTexCoord")
    tc_st.location = (-360, 0)
    n_st = nodes_st.new("ShaderNodeTexNoise")
    n_st.inputs["Scale"].default_value = 18.0
    n_st.inputs["Detail"].default_value = 6.0
    n_st.location = (-140, 60)
    links_st.new(tc_st.outputs["Object"], n_st.inputs["Vector"])

    ramp_st = nodes_st.new("ShaderNodeValToRGB")
    ramp_st.location = (80, 60)
    ramp_st.color_ramp.elements[0].position = 0.25
    ramp_st.color_ramp.elements[0].color = (0.72, 0.66, 0.57, 1.0)
    ramp_st.color_ramp.elements[1].position = 0.78
    ramp_st.color_ramp.elements[1].color = (0.85, 0.80, 0.72, 1.0)
    links_st.new(n_st.outputs["Fac"], ramp_st.inputs["Fac"])
    links_st.new(ramp_st.outputs["Color"], bsdf_st.inputs["Base Color"])
    bsdf_st.inputs["Roughness"].default_value = 0.45

    return {
        "travertine": mat_trav,
        "champagne": mat_champ,
        "glass": mat_vglass,
        "glass_edge": mat_vglass_edge,
        "stand": mat_stand,
    }



def create_cabinet_materials() -> dict:
    """
    Procedural materials for right-wall walnut cabinetry, fluted (reeded) glass,
    Calacatta marble countertop & backsplash, white ceramic tableware, and warm LED strips.
    """
    # 1. Warm walnut wood (vertical wood grain along Z for cabinet doors/carcass)
    mat_walnut = bpy.data.materials.new(name="Mat_Cabinet_Walnut")
    mat_walnut.use_nodes = True
    nodes = mat_walnut.node_tree.nodes
    links = mat_walnut.node_tree.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (820, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (520, 0)
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-780, 0)
    mapping = nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (12.0, 14.0, 1.4)
    mapping.location = (-580, 0)
    links.new(tc.outputs["Object"], mapping.inputs["Vector"])

    wave = nodes.new("ShaderNodeTexWave")
    wave.wave_type = "BANDS"
    wave.bands_direction = "X"
    wave.wave_profile = "SIN"
    wave.inputs["Scale"].default_value = 4.2
    wave.inputs["Distortion"].default_value = 6.5
    wave.inputs["Detail"].default_value = 6.0
    wave.location = (-360, 100)
    links.new(mapping.outputs["Vector"], wave.inputs["Vector"])

    noise_f = nodes.new("ShaderNodeTexNoise")
    noise_f.inputs["Scale"].default_value = 48.0
    noise_f.inputs["Detail"].default_value = 8.0
    noise_f.location = (-360, -160)
    links.new(mapping.outputs["Vector"], noise_f.inputs["Vector"])

    g_mix = nodes.new("ShaderNodeMath")
    g_mix.operation = "MULTIPLY_ADD"
    g_mix.inputs[1].default_value = 0.75
    g_mix.location = (-120, 40)
    links.new(wave.outputs["Fac"], g_mix.inputs[0])

    f_sc = nodes.new("ShaderNodeMath")
    f_sc.operation = "MULTIPLY"
    f_sc.inputs[1].default_value = 0.25
    f_sc.location = (-160, -180)
    links.new(noise_f.outputs["Fac"], f_sc.inputs[0])
    links.new(f_sc.outputs["Value"], g_mix.inputs[2])

    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.location = (120, 120)
    elts = ramp.color_ramp.elements
    elts[0].position = 0.18
    elts[0].color = (0.095, 0.048, 0.022, 1.0)
    elts[1].position = 0.82
    elts[1].color = (0.28, 0.155, 0.075, 1.0)
    mid = ramp.color_ramp.elements.new(0.50)
    mid.color = (0.18, 0.095, 0.044, 1.0)
    links.new(g_mix.outputs["Value"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])

    bsdf.inputs["Roughness"].default_value = 0.36

    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.09
    bump.inputs["Distance"].default_value = 0.002
    bump.location = (260, -160)
    links.new(g_mix.outputs["Value"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    # 2. Fluted (reeded) translucent glass
    mat_fluted = bpy.data.materials.new(name="Mat_Cabinet_Fluted_Glass")
    mat_fluted.use_nodes = True
    nodes_fg = mat_fluted.node_tree.nodes
    links_fg = mat_fluted.node_tree.links
    nodes_fg.clear()

    out_fg = nodes_fg.new("ShaderNodeOutputMaterial")
    out_fg.location = (640, 0)
    bsdf_fg = nodes_fg.new("ShaderNodeBsdfPrincipled")
    bsdf_fg.location = (120, 120)
    bsdf_fg.inputs["Base Color"].default_value = (0.93, 0.96, 0.94, 1.0)
    bsdf_fg.inputs["Roughness"].default_value = 0.14
    bsdf_fg.inputs["IOR"].default_value = 1.52
    bsdf_fg.inputs["Transmission Weight"].default_value = 0.90

    transp_fg = nodes_fg.new("ShaderNodeBsdfTransparent")
    transp_fg.location = (120, -160)
    transp_fg.inputs["Color"].default_value = (0.92, 0.94, 0.92, 1.0)

    lp_fg = nodes_fg.new("ShaderNodeLightPath")
    lp_fg.location = (120, 320)

    mix_fg = nodes_fg.new("ShaderNodeMixShader")
    mix_fg.location = (420, 0)
    links_fg.new(lp_fg.outputs["Is Shadow Ray"], mix_fg.inputs["Fac"])
    links_fg.new(bsdf_fg.outputs["BSDF"], mix_fg.inputs[1])
    links_fg.new(transp_fg.outputs["BSDF"], mix_fg.inputs[2])
    links_fg.new(mix_fg.outputs["Shader"], out_fg.inputs["Surface"])

    # 3. Delicate pale-gray fine-veined marble (countertop & backsplash)
    mat_marble = bpy.data.materials.new(name="Mat_Cabinet_Marble")
    mat_marble.use_nodes = True
    nodes_m = mat_marble.node_tree.nodes
    links_m = mat_marble.node_tree.links
    nodes_m.clear()

    out_m = nodes_m.new("ShaderNodeOutputMaterial")
    out_m.location = (780, 0)
    bsdf_m = nodes_m.new("ShaderNodeBsdfPrincipled")
    bsdf_m.location = (480, 0)
    bsdf_m.inputs["Roughness"].default_value = 0.24
    links_m.new(bsdf_m.outputs["BSDF"], out_m.inputs["Surface"])

    tc_m = nodes_m.new("ShaderNodeTexCoord")
    tc_m.location = (-740, 0)

    noise_m1 = nodes_m.new("ShaderNodeTexNoise")
    noise_m1.inputs["Scale"].default_value = 4.5
    noise_m1.inputs["Detail"].default_value = 10.0
    noise_m1.inputs["Roughness"].default_value = 0.68
    noise_m1.inputs["Distortion"].default_value = 2.2
    noise_m1.location = (-480, 120)
    links_m.new(tc_m.outputs["Object"], noise_m1.inputs["Vector"])

    noise_m2 = nodes_m.new("ShaderNodeTexNoise")
    noise_m2.inputs["Scale"].default_value = 18.0
    noise_m2.inputs["Detail"].default_value = 9.0
    noise_m2.inputs["Roughness"].default_value = 0.72
    noise_m2.location = (-480, -140)
    links_m.new(tc_m.outputs["Object"], noise_m2.inputs["Vector"])

    fac_m = nodes_m.new("ShaderNodeMath")
    fac_m.operation = "MULTIPLY_ADD"
    fac_m.inputs[1].default_value = 0.65
    fac_m.location = (-260, 40)
    links_m.new(noise_m1.outputs["Fac"], fac_m.inputs[0])

    f_m2 = nodes_m.new("ShaderNodeMath")
    f_m2.operation = "MULTIPLY"
    f_m2.inputs[1].default_value = 0.35
    f_m2.location = (-280, -140)
    links_m.new(noise_m2.outputs["Fac"], f_m2.inputs[0])
    links_m.new(f_m2.outputs["Value"], fac_m.inputs[2])

    ramp_vein = nodes_m.new("ShaderNodeValToRGB")
    ramp_vein.location = (-80, -40)
    ramp_vein.color_ramp.elements[0].position = 0.34
    ramp_vein.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp_vein.color_ramp.elements[1].position = 0.68
    ramp_vein.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    links_m.new(fac_m.outputs["Value"], ramp_vein.inputs["Fac"])

    col_m = mix_color_node(
        nodes_m,
        links_m,
        ramp_vein.outputs["Color"],
        (0.79, 0.78, 0.76, 1.0),
        (0.89, 0.88, 0.86, 1.0),
    )
    links_m.new(col_m, bsdf_m.inputs["Base Color"])

    # 4. White ceramic tableware (bowls, plates, cups)
    mat_ceramic = bpy.data.materials.new(name="Mat_White_Ceramic")
    mat_ceramic.use_nodes = True
    bsdf_cer = mat_ceramic.node_tree.nodes.get("Principled BSDF")
    bsdf_cer.inputs["Base Color"].default_value = (0.90, 0.88, 0.84, 1.0)
    bsdf_cer.inputs["Roughness"].default_value = 0.18
    bsdf_cer.inputs["Coat Weight"].default_value = 0.4

    # 5. Warm LED strip emissive material
    mat_led = bpy.data.materials.new(name="Mat_Cabinet_Warm_LED")
    mat_led.use_nodes = True
    nodes_l = mat_led.node_tree.nodes
    links_l = mat_led.node_tree.links
    nodes_l.clear()
    out_l = nodes_l.new("ShaderNodeOutputMaterial")
    emit_l = nodes_l.new("ShaderNodeEmission")
    emit_l.inputs["Color"].default_value = (1.0, 0.72, 0.36, 1.0)
    emit_l.inputs["Strength"].default_value = 8.5
    links_l.new(emit_l.outputs["Emission"], out_l.inputs["Surface"])

    # 6. Dark recessed kickboard & brass/dark handles
    mat_kick = bpy.data.materials.new(name="Mat_Cabinet_Dark_Kick")
    mat_kick.use_nodes = True
    bsdf_k = mat_kick.node_tree.nodes.get("Principled BSDF")
    bsdf_k.inputs["Base Color"].default_value = (0.045, 0.032, 0.022, 1.0)
    bsdf_k.inputs["Roughness"].default_value = 0.55

    return {
        "walnut": mat_walnut,
        "fluted": mat_fluted,
        "marble": mat_marble,
        "ceramic": mat_ceramic,
        "led": mat_led,
        "kick": mat_kick,
    }



def create_preptable_materials() -> dict:
    """
    Subtle fine-veined warm-white marble (no thick stripes) and warm beechwood
    for the wooden rolling pins on the rear prep table.
    """
    mat_marble = bpy.data.materials.new(name="Mat_PrepTable_Marble")
    mat_marble.use_nodes = True
    nodes = mat_marble.node_tree.nodes
    links = mat_marble.node_tree.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (760, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (460, 0)
    bsdf.inputs["Roughness"].default_value = 0.24
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-720, 0)

    noise_soft = nodes.new("ShaderNodeTexNoise")
    noise_soft.inputs["Scale"].default_value = 3.8
    noise_soft.inputs["Detail"].default_value = 10.0
    noise_soft.inputs["Roughness"].default_value = 0.65
    noise_soft.inputs["Distortion"].default_value = 1.6
    noise_soft.location = (-440, 100)
    links.new(tc.outputs["Object"], noise_soft.inputs["Vector"])

    noise_fine = nodes.new("ShaderNodeTexNoise")
    noise_fine.inputs["Scale"].default_value = 14.0
    noise_fine.inputs["Detail"].default_value = 8.0
    noise_fine.inputs["Roughness"].default_value = 0.70
    noise_fine.location = (-440, -140)
    links.new(tc.outputs["Object"], noise_fine.inputs["Vector"])

    fac_mix = nodes.new("ShaderNodeMath")
    fac_mix.operation = "MULTIPLY_ADD"
    fac_mix.inputs[1].default_value = 0.70
    fac_mix.location = (-180, 40)
    links.new(noise_soft.outputs["Fac"], fac_mix.inputs[0])

    f_sc = nodes.new("ShaderNodeMath")
    f_sc.operation = "MULTIPLY"
    f_sc.inputs[1].default_value = 0.30
    f_sc.location = (-200, -140)
    links.new(noise_fine.outputs["Fac"], f_sc.inputs[0])
    links.new(f_sc.outputs["Value"], fac_mix.inputs[2])

    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.location = (80, 80)
    ramp.color_ramp.elements[0].position = 0.30
    ramp.color_ramp.elements[0].color = (0.76, 0.74, 0.70, 1.0)
    ramp.color_ramp.elements[1].position = 0.72
    ramp.color_ramp.elements[1].color = (0.90, 0.88, 0.84, 1.0)
    links.new(fac_mix.outputs["Value"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])

    mat_wood = bpy.data.materials.new(name="Mat_RollingPin_Wood")
    mat_wood.use_nodes = True
    bsdf_w = mat_wood.node_tree.nodes.get("Principled BSDF")
    bsdf_w.inputs["Base Color"].default_value = (0.58, 0.39, 0.22, 1.0)
    bsdf_w.inputs["Roughness"].default_value = 0.38

    return {
        "marble": mat_marble,
        "rolling_pin": mat_wood,
    }



def create_pendant_materials() -> dict:
    """
    Procedural brushed warm brass, matte black suspension cord,
    and warm emissive bulb material (no extra point lights).
    """
    mat_brass = bpy.data.materials.new(name="Mat_Pendant_Brushed_Brass")
    mat_brass.use_nodes = True
    nodes = mat_brass.node_tree.nodes
    links = mat_brass.node_tree.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (560, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (260, 0)
    bsdf.inputs["Base Color"].default_value = (0.76, 0.56, 0.24, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.94
    bsdf.inputs["Roughness"].default_value = 0.24
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-360, -120)
    mapping = nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (8.0, 8.0, 120.0)
    mapping.location = (-180, -120)
    links.new(tc.outputs["Object"], mapping.inputs["Vector"])

    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 18.0
    noise.inputs["Detail"].default_value = 4.0
    noise.location = (0, -120)
    links.new(mapping.outputs["Vector"], noise.inputs["Vector"])

    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.035
    bump.inputs["Distance"].default_value = 0.001
    bump.location = (140, -120)
    links.new(noise.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    mat_cord = bpy.data.materials.new(name="Mat_Pendant_Black_Cord")
    mat_cord.use_nodes = True
    bsdf_c = mat_cord.node_tree.nodes.get("Principled BSDF")
    bsdf_c.inputs["Base Color"].default_value = (0.020, 0.020, 0.022, 1.0)
    bsdf_c.inputs["Roughness"].default_value = 0.55

    mat_bulb = bpy.data.materials.new(name="Mat_Pendant_Warm_Bulb")
    mat_bulb.use_nodes = True
    nodes_b = mat_bulb.node_tree.nodes
    links_b = mat_bulb.node_tree.links
    nodes_b.clear()
    out_b = nodes_b.new("ShaderNodeOutputMaterial")
    emit_b = nodes_b.new("ShaderNodeEmission")
    emit_b.inputs["Color"].default_value = (1.0, 0.78, 0.42, 1.0)
    emit_b.inputs["Strength"].default_value = 12.0
    links_b.new(emit_b.outputs["Emission"], out_b.inputs["Surface"])

    return {
        "brass": mat_brass,
        "cord": mat_cord,
        "bulb": mat_bulb,
    }




def create_range_hood_materials() -> dict:
    """Matte dark-gray metal and warm emissive under-hood LED strip (no extra lights)."""
    mat_metal = bpy.data.materials.new(name="Mat_RangeHood_Dark_Metal")
    mat_metal.use_nodes = True
    nodes = mat_metal.node_tree.nodes
    links = mat_metal.node_tree.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (520, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (240, 0)
    bsdf.inputs["Base Color"].default_value = (0.045, 0.048, 0.052, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.72
    bsdf.inputs["Roughness"].default_value = 0.42
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-320, -140)
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 80.0
    noise.inputs["Detail"].default_value = 5.0
    noise.location = (-120, -140)
    links.new(tc.outputs["Object"], noise.inputs["Vector"])

    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.025
    bump.inputs["Distance"].default_value = 0.001
    bump.location = (60, -140)
    links.new(noise.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    mat_led = bpy.data.materials.new(name="Mat_RangeHood_Warm_LED")
    mat_led.use_nodes = True
    nodes_l = mat_led.node_tree.nodes
    links_l = mat_led.node_tree.links
    nodes_l.clear()
    out_l = nodes_l.new("ShaderNodeOutputMaterial")
    emit_l = nodes_l.new("ShaderNodeEmission")
    emit_l.inputs["Color"].default_value = (1.0, 0.74, 0.38, 1.0)
    emit_l.inputs["Strength"].default_value = 6.5
    links_l.new(emit_l.outputs["Emission"], out_l.inputs["Surface"])

    return {
        "metal": mat_metal,
        "led": mat_led,
    }


def build_herringbone_floor(mat_oak: bpy.types.Material, mat_subfloor: bpy.types.Material) -> None:
    """
    Mathematically exact 45-degree herringbone oak planks with zero gaps,
    zero overlaps, and zero misalignment for 5.8m x 6.0m room (x: -2.9..2.9, y: -3..3).
    Each plank has a 0.8mm inset bevel seam over a dark subfloor.
    """
    bm_sub = bmesh.new()
    bmesh.ops.create_cube(bm_sub, size=1.0)
    for v in bm_sub.verts:
        v.co.x *= 6.50
        v.co.y *= 6.30
        v.co.z = -0.02 if v.co.z < 0 else -0.0025
    mesh_sub = bpy.data.meshes.new("Subfloor_Mesh")
    bm_sub.to_mesh(mesh_sub)
    bm_sub.free()
    obj_sub = bpy.data.objects.new("Subfloor", mesh_sub)
    obj_sub.data.materials.append(mat_subfloor)
    bpy.context.collection.objects.link(obj_sub)

    w = 0.095
    k = 5
    inset = 0.0008
    bevel_h = 0.0012
    thickness = 0.015
    inv_sqrt2 = 1.0 / math.sqrt(2.0)

    def uv_to_xy(u: float, v: float):
        return (u - v) * inv_sqrt2 * w, (u + v) * inv_sqrt2 * w

    bm = bmesh.new()
    rand_layer = bm.faces.layers.float.new("plank_rand")
    uv_layer = bm.loops.layers.uv.new("UVMap")

    rng = random.Random(42)

    def add_plank(u0: float, u1: float, v0: float, v1: float, along_u: bool) -> None:
        du = inset / w
        dv = inset / w
        ua, ub = u0 + du, u1 - du
        va, vb = v0 + dv, v1 - dv

        corners_uv = [(ua, va), (ub, va), (ub, vb), (ua, vb)]
        corners_xy = [uv_to_xy(u, v) for u, v in corners_uv]
        xs = [p[0] for p in corners_xy]
        ys = [p[1] for p in corners_xy]
        if max(xs) < -3.05 or min(xs) > 3.05 or max(ys) < -3.15 or min(ys) > 3.15:
            return

        top_verts = [bm.verts.new((x, y, 0.0)) for x, y in corners_xy]

        uc0, uc1 = u0 + du * 0.25, u1 - du * 0.25
        vc0, vc1 = v0 + dv * 0.25, v1 - dv * 0.25
        chamfer_xy = [uv_to_xy(u, v) for u, v in [(uc0, vc0), (uc1, vc0), (uc1, vc1), (uc0, vc1)]]
        mid_verts = [bm.verts.new((x, y, -bevel_h)) for x, y in chamfer_xy]
        bot_verts = [bm.verts.new((x, y, -thickness)) for x, y in chamfer_xy]

        r_val = rng.random()

        f_top = bm.faces.new(top_verts)
        f_top[rand_layer] = r_val
        f_top.smooth = False

        uv_coords = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)] if along_u else [(0.0, 0.0), (0.0, 1.0), (1.0, 1.0), (1.0, 0.0)]
        for loop, uv in zip(f_top.loops, uv_coords):
            loop[uv_layer].uv = uv

        for i in range(4):
            j = (i + 1) % 4
            f_bevel = bm.faces.new([top_verts[i], mid_verts[i], mid_verts[j], top_verts[j]])
            f_bevel[rand_layer] = r_val
            f_side = bm.faces.new([mid_verts[i], bot_verts[i], bot_verts[j], mid_verts[j]])
            f_side[rand_layer] = r_val

    max_uv = int(math.ceil((3.1 + 3.2) * math.sqrt(2.0) / w)) + k + 4
    t_min = -max_uv // k - 2
    t_max = max_uv // k + 2
    s_min = -max_uv - 2
    s_max = max_uv + 2

    for t in range(t_min, t_max + 1):
        u_shift = 2 * k * t
        for s in range(s_min, s_max + 1):
            add_plank(s + u_shift, s + k + u_shift, s, s + 1, along_u=True)
            add_plank(s + u_shift, s + 1 + u_shift, s + 1, s + 1 + k, along_u=False)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("Herringbone_Floor_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    obj_floor = bpy.data.objects.new("Herringbone_Floor", mesh)
    obj_floor.data.materials.append(mat_oak)
    bpy.context.collection.objects.link(obj_floor)
    log_stage("地板完成")


def add_box(name: str, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float, mat: bpy.types.Material, bevel_amt: float = 0.0):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    cx, cy, cz = 0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1)
    sx, sy, sz = (x1 - x0), (y1 - y0), (z1 - z0)
    for v in bm.verts:
        v.co.x = cx + v.co.x * sx
        v.co.y = cy + v.co.y * sy
        v.co.z = cz + v.co.z * sz
    if bevel_amt > 0.0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel_amt, segments=2, affect="EDGES")
    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.data.materials.append(mat)
    bpy.context.collection.objects.link(obj)
    return obj


def add_glass_panel(
    name: str,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    mat_face: bpy.types.Material,
    mat_edge: bpy.types.Material,
    thin_axis: str,
):
    """
    Create a tempered glass panel where the 2 broad faces get mat_face
    and the 4 narrow cut edges get mat_edge (polished green tempered glass edge).
    """
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    cx, cy, cz = 0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1)
    sx, sy, sz = (x1 - x0), (y1 - y0), (z1 - z0)
    for v in bm.verts:
        v.co.x = cx + v.co.x * sx
        v.co.y = cy + v.co.y * sy
        v.co.z = cz + v.co.z * sz

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        n = f.normal
        if thin_axis == "X":
            is_broad = abs(n.x) > 0.8
        elif thin_axis == "Y":
            is_broad = abs(n.y) > 0.8
        else:
            is_broad = abs(n.z) > 0.8
        f.material_index = 0 if is_broad else 1

    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.data.materials.append(mat_face)
    obj.data.materials.append(mat_edge)
    bpy.context.collection.objects.link(obj)
    return obj


def add_cylinder(name: str, cx: float, cy: float, z0: float, z1: float, radius: float, segs: int, mat: bpy.types.Material):
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=segs,
        radius1=radius,
        radius2=radius,
        depth=(z1 - z0),
    )
    cz = 0.5 * (z0 + z1)
    for v in bm.verts:
        v.co.x += cx
        v.co.y += cy
        v.co.z += cz
    for f in bm.faces:
        f.smooth = True
    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.data.materials.append(mat)
    bpy.context.collection.objects.link(obj)
    return obj


def build_walls_and_ceiling(mat_wall: bpy.types.Material, mat_baseboard: bpy.types.Material):
    wall_t = 0.35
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

    add_box("Wall_Left_Bottom", -2.9 - wall_t, -2.9, -3.00, 3.00, 0.0, 0.5, mat_wall)
    add_box("Wall_Left_Top", -2.9 - wall_t, -2.9, -3.00, 3.00, 2.9, 3.4, mat_wall)

    for idx, (y0, y1) in enumerate(pier_spans, start=1):
        add_box(f"Wall_Left_Pier_{idx}", -2.9 - wall_t, -2.9, y0, y1, 0.5, 2.9, mat_wall)

    add_box("Wall_Back", -2.9 - wall_t, 2.9 + wall_t, 3.0, 3.0 + wall_t, 0.0, 3.4, mat_wall)
    add_box("Wall_Right", 2.9, 2.9 + wall_t, -3.0, 3.0 + wall_t, 0.0, 3.4, mat_wall)
    add_box("Ceiling", -2.9 - wall_t, 2.9 + wall_t, -3.0, 3.0 + wall_t, 3.4, 3.65, mat_wall)

    bb_h = 0.095
    bb_t = 0.015
    add_box("Baseboard_Left", -2.9, -2.9 + bb_t, -3.0, 3.0, 0.0, bb_h, mat_baseboard)
    add_box("Baseboard_Back", -2.9, 2.9, 3.0 - bb_t, 3.0, 0.0, bb_h, mat_baseboard)
    add_box("Baseboard_Right", 2.9 - bb_t, 2.9, -3.0, 3.0, 0.0, bb_h, mat_baseboard)

    log_stage("墙体与天花板完成")
    return win_spans


def build_left_windows(
    win_spans,
    mat_frame: bpy.types.Material,
    mat_glass: bpy.types.Material,
    mat_skylight: bpy.types.Material,
) -> None:
    """4 tall black-steel windows on left wall (x = -2.9), each 2 columns x 3 rows, z = 0.5..2.9."""
    z0, z1 = 0.5, 2.9
    x_center = -3.06
    frame_depth = 0.065
    outer_t = 0.042
    mullion_t = 0.028
    glass_t = 0.006

    fx0 = x_center - frame_depth * 0.5
    fx1 = x_center + frame_depth * 0.5

    for idx, (y0, y1) in enumerate(win_spans, start=1):
        add_box(f"Win_{idx}_Frame_Bot", fx0, fx1, y0, y1, z0, z0 + outer_t, mat_frame)
        add_box(f"Win_{idx}_Frame_Top", fx0, fx1, y0, y1, z1 - outer_t, z1, mat_frame)
        add_box(f"Win_{idx}_Frame_L", fx0, fx1, y0, y0 + outer_t, z0 + outer_t, z1 - outer_t, mat_frame)
        add_box(f"Win_{idx}_Frame_R", fx0, fx1, y1 - outer_t, y1, z0 + outer_t, z1 - outer_t, mat_frame)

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

    sky_panel = add_box(
        "Exterior_Skylight_Panel",
        -16.50,
        -16.30,
        -8.00,
        28.00,
        -2.00,
        11.00,
        mat_skylight,
    )
    sky_panel.visible_camera = True
    sky_panel.visible_transmission = True
    sky_panel.visible_diffuse = False
    sky_panel.visible_glossy = False
    sky_panel.visible_shadow = False

    log_stage("左墙窗户与窗外天光板完成")




def build_exterior_streetscape(street_mats: dict) -> None:
    """
    Parisian streetscape outside the left windows (x < -4.5, y: -2..24) with
    visible_shadow=False and visible_diffuse=False so direct sunlight enters
    unobstructed while buildings, windows, and green trees appear through the glass.
    """
    m_stone = street_mats["stone"]
    m_win = street_mats["window"]
    m_roof = street_mats["roof"]
    m_fol = street_mats["foliage"]
    m_trunk = street_mats["trunk"]

    def set_bg_visibility(obj):
        obj.visible_camera = True
        obj.visible_transmission = True
        obj.visible_diffuse = False
        obj.visible_glossy = False
        obj.visible_shadow = False

    # 3 Parisian Haussmann-style limestone buildings across the street
    bldgs = [
        ("Paris_Bldg_1", -11.5, -9.2, -2.5, 5.5, -2.5, 4.9),
        ("Paris_Bldg_2", -11.8, -9.4, 5.7, 14.5, -2.5, 5.3),
        ("Paris_Bldg_3", -11.6, -9.3, 14.7, 25.0, -2.5, 5.0),
    ]
    for b_name, bx0, bx1, by0, by1, bz0, bz1 in bldgs:
        b_obj = add_box(b_name, bx0, bx1, by0, by1, bz0, bz1, m_stone)
        set_bg_visibility(b_obj)

        # Sloped/stepped zinc roof band above cornice
        r_obj = add_box(f"{b_name}_Roof", bx0 - 0.3, bx1 - 0.15, by0, by1, bz1, bz1 + 0.85, m_roof)
        set_bg_visibility(r_obj)

        # Stone cornice ledge
        c_obj = add_box(f"{b_name}_Cornice", bx0, bx1 + 0.12, by0 - 0.05, by1 + 0.05, bz1 - 0.16, bz1 + 0.04, m_stone)
        set_bg_visibility(c_obj)

        # Rows of tall dark Parisian windows facing +X toward the bakery
        n_cols = max(3, int((by1 - by0) / 1.7))
        for fl_z in (0.1, 1.85, 3.35):
            for col_i in range(n_cols):
                wy_c = by0 + 0.85 + col_i * ((by1 - by0 - 1.7) / max(1, n_cols - 1))
                w_obj = add_box(
                    f"{b_name}_Win_{fl_z:.1f}_{col_i}",
                    bx1 - 0.02,
                    bx1 + 0.03,
                    wy_c - 0.36,
                    wy_c + 0.36,
                    fl_z,
                    fl_z + 1.15,
                    m_win,
                )
                set_bg_visibility(w_obj)

    # Green street trees in front of the buildings (placed so foliage frames the view)
    rng = random.Random(77)
    tree_positions = [
        (-6.8, 0.8),
        (-7.4, 4.6),
        (-6.6, 8.8),
        (-7.6, 13.2),
        (-6.9, 17.8),
    ]
    for t_idx, (tx, ty) in enumerate(tree_positions, start=1):
        tr_obj = add_cylinder(f"Street_Tree_{t_idx}_Trunk", tx, ty, -2.5, 1.6, 0.14, 12, m_trunk)
        set_bg_visibility(tr_obj)

        for puff_i, (dx, dy, dz, rad) in enumerate(
            ((0.0, 0.0, 2.55, 1.05), (-0.45, 0.55, 2.25, 0.82), (0.35, -0.50, 2.30, 0.86)),
            start=1,
        ):
            bm = bmesh.new()
            bmesh.ops.create_icosphere(bm, subdivisions=2, radius=rad * rng.uniform(0.92, 1.08))
            for v in bm.verts:
                v.co.x += tx + dx
                v.co.y += ty + dy
                v.co.z += dz
            for f in bm.faces:
                f.smooth = True
            mesh = bpy.data.meshes.new(f"Street_Tree_{t_idx}_Canopy_{puff_i}_Mesh")
            bm.to_mesh(mesh)
            bm.free()
            can_obj = bpy.data.objects.new(f"Street_Tree_{t_idx}_Canopy_{puff_i}", mesh)
            can_obj.data.materials.append(m_fol)
            bpy.context.collection.objects.link(can_obj)
            set_bg_visibility(can_obj)

    log_stage("窗外巴黎街景（石质楼房、绿树、天空渐变）完成")


def build_three_deck_oven(oven_mats: dict, croissant_mesh: bpy.types.Mesh) -> None:
    """
    Matte black 3-deck commercial bakery oven against the back wall,
    scaled proportionally for the 5.8m room:
    width ~1.60m, depth ~0.90m, height ~2.20m, centered around x=0.60, y=2.45.
    """
    cx, cy = 0.60, 2.45
    w, d = 1.60, 0.90
    x0, x1 = cx - w * 0.5, cx + w * 0.5
    y0, y1 = cy - d * 0.5, cy + d * 0.5

    m_body = oven_mats["body"]
    m_steel = oven_mats["steel"]
    m_cdark = oven_mats["chamber_dark"]
    m_glow = oven_mats["glow"]
    m_hearth = oven_mats["hearth"]
    m_baked = oven_mats["baked_pastry"]
    m_glass = oven_mats["glass"]
    m_ctrl = oven_mats["ctrl_bg"]
    m_led = oven_mats["led"]

    leg_r = 0.032
    leg_in = 0.08
    for lx in (x0 + leg_in, x1 - leg_in):
        for ly in (y0 + leg_in, y1 - leg_in):
            add_box(
                f"Oven_Leg_{lx:.2f}_{ly:.2f}",
                lx - leg_r,
                lx + leg_r,
                ly - leg_r,
                ly + leg_r,
                0.0,
                0.12,
                m_steel,
            )

    add_box("Oven_Base_Cabinet", x0, x1, y0 + 0.02, y1, 0.12, 0.86, m_body)
    door_w = (w - 0.12) * 0.5
    add_box("Oven_Base_Door_L", x0 + 0.05, x0 + 0.05 + door_w - 0.005, y0, y0 + 0.025, 0.16, 0.82, m_body)
    add_box("Oven_Base_Door_R", x0 + 0.05 + door_w + 0.005, x1 - 0.05, y0, y0 + 0.025, 0.16, 0.82, m_body)
    mid_x = 0.5 * (x0 + x1)
    add_box("Oven_Base_Handle_L", mid_x - 0.045, mid_x - 0.028, y0 - 0.022, y0 + 0.002, 0.52, 0.74, m_steel)
    add_box("Oven_Base_Handle_R", mid_x + 0.028, mid_x + 0.045, y0 - 0.022, y0 + 0.002, 0.52, 0.74, m_steel)

    z_decks_start = 0.86
    deck_h = 0.39
    z_decks_end = z_decks_start + 3 * deck_h

    add_box("Oven_Rear_Chassis", x0, x1, y0 + 0.42, y1, z_decks_start, z_decks_end, m_body)
    add_box("Oven_Left_Side", x0, x0 + 0.06, y0 + 0.01, y0 + 0.42, z_decks_start, z_decks_end, m_body)
    ctrl_x0 = 1.12
    add_box("Oven_Right_Ctrl_Column", ctrl_x0, x1, y0 + 0.01, y0 + 0.42, z_decks_start, z_decks_end, m_body)

    win_x0 = x0 + 0.06
    win_x1 = ctrl_x0

    for i in range(3):
        dz0 = z_decks_start + i * deck_h
        dz1 = dz0 + deck_h
        add_box(f"Oven_Deck{i+1}_Divider_Bot", win_x0, win_x1, y0 + 0.01, y0 + 0.42, dz0, dz0 + 0.06, m_body)
        add_box(f"Oven_Deck{i+1}_Divider_Top", win_x0, win_x1, y0 + 0.01, y0 + 0.42, dz1 - 0.05, dz1, m_body)

        cz0 = dz0 + 0.06
        cz1 = dz1 - 0.05

        # Deep dark chamber walls (side, ceiling, rear) for authentic depth
        add_box(f"Oven_Deck{i+1}_Hearth", win_x0 + 0.01, win_x1 - 0.01, y0 + 0.05, y0 + 0.42, cz0, cz0 + 0.032, m_hearth)
        add_box(f"Oven_Deck{i+1}_Wall_L", win_x0 + 0.01, win_x0 + 0.03, y0 + 0.05, y0 + 0.42, cz0 + 0.032, cz1, m_cdark)
        add_box(f"Oven_Deck{i+1}_Wall_R", win_x1 - 0.03, win_x1 - 0.01, y0 + 0.05, y0 + 0.42, cz0 + 0.032, cz1, m_cdark)
        add_box(f"Oven_Deck{i+1}_Ceiling", win_x0 + 0.03, win_x1 - 0.03, y0 + 0.05, y0 + 0.42, cz1 - 0.02, cz1, m_cdark)
        add_box(f"Oven_Deck{i+1}_Wall_Back", win_x0 + 0.03, win_x1 - 0.03, y0 + 0.405, y0 + 0.42, cz0 + 0.032, cz1 - 0.02, m_cdark)

        # Warm amber rear heating elements & subtle top-back glow strip
        add_box(f"Oven_Deck{i+1}_HeatTube_Top", win_x0 + 0.05, win_x1 - 0.05, y0 + 0.35, y0 + 0.37, cz1 - 0.048, cz1 - 0.030, m_glow)
        add_box(f"Oven_Deck{i+1}_HeatTube_Back", win_x0 + 0.05, win_x1 - 0.05, y0 + 0.385, y0 + 0.404, cz0 + 0.14, cz0 + 0.165, m_glow)

        # Interior steel wire rack lines visible through glass
        for r_idx, ry in enumerate((y0 + 0.14, y0 + 0.24, y0 + 0.33), start=1):
            add_box(f"Oven_Deck{i+1}_RackBar_{r_idx}", win_x0 + 0.03, win_x1 - 0.03, ry - 0.004, ry + 0.004, cz0 + 0.042, cz0 + 0.050, m_steel)

        # Hazy dark-baked croissant silhouettes inside each deck
        for p_idx, px_off in enumerate((-0.34, -0.17, 0.0, 0.17, 0.34), start=1):
            p_obj = bpy.data.objects.new(f"Oven_Deck{i+1}_Croissant_{p_idx}", croissant_mesh)
            p_obj.data = croissant_mesh.copy()
            p_obj.data.materials.clear()
            p_obj.data.materials.append(m_baked)
            p_obj.location = (0.5 * (win_x0 + win_x1) + px_off, y0 + 0.22 + (p_idx % 2) * 0.04, cz0 + 0.050)
            p_obj.rotation_euler = (0.0, 0.0, math.radians((p_idx - 3) * 14.0))
            p_obj.scale = (0.76, 0.76, 0.76)
            bpy.context.collection.objects.link(p_obj)

        add_box(f"Oven_Deck{i+1}_Door_Glass", win_x0 + 0.025, win_x1 - 0.025, y0 + 0.012, y0 + 0.022, cz0 + 0.02, cz1 - 0.015, m_glass)
        add_box(f"Oven_Deck{i+1}_Door_Trim_L", win_x0, win_x0 + 0.025, y0 + 0.008, y0 + 0.028, cz0, cz1, m_body)
        add_box(f"Oven_Deck{i+1}_Door_Trim_R", win_x1 - 0.025, win_x1, y0 + 0.008, y0 + 0.028, cz0, cz1, m_body)

        add_box(
            f"Oven_Deck{i+1}_Handle_Bar",
            win_x0 + 0.06,
            win_x1 - 0.06,
            y0 - 0.032,
            y0 - 0.014,
            cz0 + 0.005,
            cz0 + 0.024,
            m_steel,
        )
        for hx in (win_x0 + 0.12, win_x1 - 0.12):
            add_box(
                f"Oven_Deck{i+1}_Handle_Post_{hx:.2f}",
                hx - 0.008,
                hx + 0.008,
                y0 - 0.014,
                y0 + 0.010,
                cz0 + 0.007,
                cz0 + 0.022,
                m_steel,
            )

        px0 = ctrl_x0 + 0.035
        px1 = x1 - 0.035
        pz0 = dz0 + 0.065
        pz1 = dz1 - 0.055
        add_box(f"Oven_Deck{i+1}_Ctrl_Plate", px0, px1, y0 + 0.002, y0 + 0.015, pz0, pz1, m_ctrl)

        add_box(f"Oven_Deck{i+1}_LED_Temp", px0 + 0.025, px0 + 0.095, y0 - 0.002, y0 + 0.004, pz1 - 0.065, pz1 - 0.035, m_led)
        add_box(f"Oven_Deck{i+1}_LED_Time", px0 + 0.115, px1 - 0.025, y0 - 0.002, y0 + 0.004, pz1 - 0.065, pz1 - 0.035, m_led)
        for b_idx in range(4):
            bx0 = px0 + 0.025 + b_idx * 0.042
            add_box(
                f"Oven_Deck{i+1}_Btn_{b_idx+1}",
                bx0,
                bx0 + 0.024,
                y0 - 0.004,
                y0 + 0.004,
                pz0 + 0.045,
                pz0 + 0.065,
                m_steel,
            )

    add_box("Oven_Top_Canopy", x0, x1, y0 - 0.06, y1, 2.03, 2.20, m_body)
    log_stage("后墙三层层炉完成")


def create_croissant_mesh(mat_croissant: bpy.types.Material) -> bpy.types.Mesh:
    """
    Create a detailed, plump laminated French croissant mesh (~16cm x 9cm x 6cm)
    with 5 distinct overlapping rolled pastry layers and a layer_seam vertex/face
    attribute for realistic caramelized crevice vs. glossy golden-brown contrast.
    """
    bm = bmesh.new()
    seam_layer = bm.faces.layers.float.new("layer_seam")

    n_spine = 48
    n_ring = 18
    arc_radius = 0.078
    half_angle = math.radians(72.0)

    rings = []
    ring_seams = []

    for i in range(n_spine + 1):
        t = i / n_spine
        ang = -half_angle + 2.0 * half_angle * t
        cx = arc_radius * math.sin(ang)
        cy = arc_radius * (math.cos(ang) - 0.62)
        tangent = Vector((math.cos(ang), -math.sin(ang), 0.0)).normalized()
        normal_xy = Vector((-tangent.y, tangent.x, 0.0)).normalized()
        up = Vector((0.0, 0.0, 1.0))

        # Overall plump crescent taper
        envelope = math.sin(math.pi * t) ** 0.78

        # 5 distinct overlapping rolled dough layers along the spine
        n_wraps = 5.0
        u = t * n_wraps
        frac = u - math.floor(u)
        fold = math.sin(math.pi * (frac ** 0.72))
        seam_val = min(1.0, max(0.0, fold ** 0.65))

        ridge = 0.80 + 0.34 * fold
        r_w = max(0.0040, 0.0335 * envelope * ridge)
        r_h = max(0.0035, 0.0292 * envelope * ridge)
        cz = r_h * 0.84

        ring_verts = []
        for j in range(n_ring):
            phi = 2.0 * math.pi * j / n_ring
            tuck = 0.0030 * envelope * (1.0 - fold) * math.cos(phi)
            sin_p = math.sin(phi)
            if sin_p < -0.55:
                sin_p = -0.55 + (sin_p + 0.55) * 0.35
            offset = (
                normal_xy * (math.cos(phi) * r_w)
                + up * (sin_p * r_h)
                + tangent * tuck
            )
            z_co = max(0.0, cz + offset.z)
            v = bm.verts.new((cx + offset.x, cy + offset.y, z_co))
            ring_verts.append(v)
        rings.append(ring_verts)
        ring_seams.append(seam_val)

    for i in range(n_spine):
        r0 = rings[i]
        r1 = rings[i + 1]
        s_avg = 0.5 * (ring_seams[i] + ring_seams[i + 1])
        for j in range(n_ring):
            jn = (j + 1) % n_ring
            f = bm.faces.new([r0[j], r0[jn], r1[jn], r1[j]])
            f.smooth = True
            f[seam_layer] = s_avg

    f_start = bm.faces.new(list(reversed(rings[0])))
    f_start.smooth = True
    f_start[seam_layer] = 0.25

    f_end = bm.faces.new(rings[-1])
    f_end.smooth = True
    f_end[seam_layer] = 0.25

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("Croissant_Shared_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(mat_croissant)
    return mesh


def build_cooling_racks(rack_mats: dict, croissant_mesh: bpy.types.Mesh) -> None:
    """
    Two stainless steel 6-tier cooling racks flanking the oven against the back wall:
    Left rack centered at x = -1.20, Right rack centered at x = 2.10,
    each ~0.90m wide x 0.50m deep x 1.80m tall, loaded with trays and golden croissants.
    """
    m_steel = rack_mats["steel"]
    m_wheel = rack_mats["wheel"]
    m_tray = rack_mats["tray"]

    rng = random.Random(108)
    rack_specs = [
        ("Left", -1.20, 2.65),
        ("Right", 2.10, 2.65),
    ]

    rack_w = 0.90
    rack_d = 0.50
    rack_h = 1.80
    post_t = 0.024
    wheel_h = 0.055
    shelf_zs = [0.22, 0.52, 0.82, 1.12, 1.42, 1.72]

    for side_name, cx, cy in rack_specs:
        x0, x1 = cx - rack_w * 0.5, cx + rack_w * 0.5
        y0, y1 = cy - rack_d * 0.5, cy + rack_d * 0.5

        post_offsets = [
            (x0 + post_t * 0.5, y0 + post_t * 0.5),
            (x1 - post_t * 0.5, y0 + post_t * 0.5),
            (x0 + post_t * 0.5, y1 - post_t * 0.5),
            (x1 - post_t * 0.5, y1 - post_t * 0.5),
        ]
        for idx, (px, py) in enumerate(post_offsets, start=1):
            add_box(
                f"Rack_{side_name}_Wheel_{idx}",
                px - 0.022,
                px + 0.022,
                py - 0.022,
                py + 0.022,
                0.0,
                wheel_h,
                m_wheel,
            )
            add_box(
                f"Rack_{side_name}_Post_{idx}",
                px - post_t * 0.5,
                px + post_t * 0.5,
                py - post_t * 0.5,
                py + post_t * 0.5,
                wheel_h,
                rack_h,
                m_steel,
            )

        tray_w = rack_w - 0.07
        tray_d = rack_d - 0.06
        tx0, tx1 = cx - tray_w * 0.5, cx + tray_w * 0.5
        ty0, ty1 = cy - tray_d * 0.5, cy + tray_d * 0.5

        for s_idx, sz in enumerate(shelf_zs, start=1):
            rail_h = 0.020
            rail_t = 0.016
            add_box(f"Rack_{side_name}_S{s_idx}_Rail_F", x0 + post_t, x1 - post_t, y0, y0 + rail_t, sz - rail_h, sz, m_steel)
            add_box(f"Rack_{side_name}_S{s_idx}_Rail_B", x0 + post_t, x1 - post_t, y1 - rail_t, y1, sz - rail_h, sz, m_steel)
            add_box(f"Rack_{side_name}_S{s_idx}_Rail_L", x0, x0 + rail_t, y0 + post_t, y1 - post_t, sz - rail_h, sz, m_steel)
            add_box(f"Rack_{side_name}_S{s_idx}_Rail_R", x1 - rail_t, x1, y0 + post_t, y1 - post_t, sz - rail_h, sz, m_steel)

            add_box(
                f"Rack_{side_name}_S{s_idx}_ShelfPan",
                x0 + rail_t,
                x1 - rail_t,
                y0 + rail_t,
                y1 - rail_t,
                sz - 0.008,
                sz,
                m_steel,
            )

            tray_z0 = sz
            tray_z1 = sz + 0.012
            add_box(f"Rack_{side_name}_S{s_idx}_Tray", tx0, tx1, ty0, ty1, tray_z0, tray_z1, m_tray)

            cols = 4
            rows = 2
            for r_i in range(rows):
                for c_i in range(cols):
                    fx = tx0 + 0.115 + c_i * ((tray_w - 0.230) / (cols - 1)) + rng.uniform(-0.006, 0.006)
                    fy = ty0 + 0.135 + r_i * ((tray_d - 0.270) / (rows - 1)) + rng.uniform(-0.006, 0.006)
                    cr_obj = bpy.data.objects.new(
                        f"Croissant_{side_name}_S{s_idx}_{r_i}_{c_i}",
                        croissant_mesh,
                    )
                    cr_obj.location = (fx, fy, tray_z1)
                    cr_obj.rotation_euler = (0.0, 0.0, math.radians(rng.uniform(-25.0, 25.0)))
                    sc = rng.uniform(0.94, 1.06)
                    cr_obj.scale = (sc, sc, sc)
                    bpy.context.collection.objects.link(cr_obj)

    log_stage("两侧不锈钢冷却架与可颂完成")


def build_central_counter(counter_mats: dict, croissant_mesh: bpy.types.Mesh) -> None:
    """
    L-shaped central travertine island counter (v7):
    - Main horizontal counter: 4.20m x 1.00m x 1.01m centered at (0.0, -0.40) -> x: -2.10..2.10, y: -0.90..0.10
    - Left return wing: 1.00m x 1.80m x 1.01m -> x: -2.10..-1.10, y: 0.10..1.90
    - 18cm thick overhanging travertine slab (z = 0.83..1.01), champagne plinth, shadow-gap & pilasters
    - L-shaped frameless glass display case (0.64m tall, z = 1.01..1.65) with green tempered edges:
      * Main section: 3.90m (x: -1.95..1.95, y: -0.825..0.025) with 6 trays x 9 croissants + 2 cake stands x 2 croissants
      * Return section: 1.00m back (x: -1.95..-1.18, y: 0.025..1.025) with 2 trays x 9 croissants
    """
    cx, cy = 0.0, -0.40
    cw, cd, ch = 4.20, 1.00, 1.01
    x0, x1 = cx - cw * 0.5, cx + cw * 0.5  # -2.10 ..  2.10
    y0, y1 = cy - cd * 0.5, cy + cd * 0.5  # -0.90 ..  0.10

    rx0, rx1 = -2.10, -1.10
    ry0, ry1 = 0.10, 1.90

    m_trav = counter_mats["travertine"]
    m_champ = counter_mats["champagne"]
    m_glass = counter_mats["glass"]
    m_glass_edge = counter_mats["glass_edge"]
    m_stand = counter_mats["stand"]

    # --- A. Main horizontal counter body ---
    add_box("Counter_Main_Plinth", x0 + 0.06, x1 - 0.06, y0 + 0.06, y1 - 0.06, 0.0, 0.05, m_champ)
    add_box("Counter_Main_Body", x0, x1, y0, y1, 0.05, 0.81, m_trav)
    add_box("Counter_Main_ShadowGap", x0 + 0.04, x1 - 0.04, y0 + 0.04, y1 - 0.04, 0.81, 0.83, m_champ)

    # Vertical champagne stainless pilasters framing the center travertine front & back panels
    pilaster_w = 0.055
    for idx, px in enumerate((-1.32, 1.32), start=1):
        add_box(
            f"Counter_Pilaster_{idx}",
            px - pilaster_w * 0.5,
            px + pilaster_w * 0.5,
            y0 - 0.012,
            y1 + 0.012,
            0.0,
            0.83,
            m_champ,
        )

    add_box(
        "Counter_Main_Top_Slab",
        x0 - 0.03,
        x1 + 0.03,
        y0 - 0.03,
        y1 + 0.03,
        0.83,
        ch,
        m_trav,
        bevel_amt=0.003,
    )

    # --- B. Left return wing (L-shape backward extension) ---
    add_box("Counter_Return_Plinth", rx0 + 0.06, rx1 - 0.06, ry0 - 0.06, ry1 - 0.06, 0.0, 0.05, m_champ)
    add_box("Counter_Return_Body", rx0, rx1, ry0, ry1, 0.05, 0.81, m_trav)
    add_box("Counter_Return_ShadowGap", rx0 + 0.04, rx1 - 0.04, ry0 - 0.04, ry1 - 0.04, 0.81, 0.83, m_champ)
    add_box(
        "Counter_Return_Top_Slab",
        rx0 - 0.03,
        rx1 + 0.03,
        y1 + 0.03,
        ry1 + 0.03,
        0.83,
        ch,
        m_trav,
        bevel_amt=0.003,
    )

    # --- C. L-shaped frameless glass display case (z = 1.01 .. 1.65) ---
    vw, vd, vh = 3.90, 0.85, 0.64
    vx0, vx1 = cx - vw * 0.5, cx + vw * 0.5   # -1.95 .. 1.95
    vy0, vy1 = cy - vd * 0.5, cy + vd * 0.5   # -0.825 .. 0.025
    vz0, vz1 = ch, ch + vh                    #  1.01 .. 1.65
    gt = 0.010

    rvx0, rvx1 = vx0, -1.18                   # -1.95 .. -1.18
    rvy1 = vy1 + 1.00                         #  1.025 (1.00m backward return)

    add_glass_panel("Vitrine_Glass_Front", vx0, vx1, vy0, vy0 + gt, vz0, vz1 - gt, m_glass, m_glass_edge, "Y")
    add_glass_panel("Vitrine_Glass_Left", vx0, vx0 + gt, vy0 + gt, rvy1, vz0, vz1 - gt, m_glass, m_glass_edge, "X")
    add_glass_panel("Vitrine_Glass_Right", vx1 - gt, vx1, vy0 + gt, vy1, vz0, vz1 - gt, m_glass, m_glass_edge, "X")
    add_glass_panel("Vitrine_Glass_Return_Back", rvx0 + gt, rvx1, rvy1 - gt, rvy1, vz0, vz1 - gt, m_glass, m_glass_edge, "Y")
    add_glass_panel("Vitrine_Glass_Return_Inner", rvx1 - gt, rvx1, vy1, rvy1 - gt, vz0, vz1 - gt, m_glass, m_glass_edge, "X")
    add_glass_panel("Vitrine_Glass_Top_Main", vx0, vx1, vy0, vy1, vz1 - gt, vz1, m_glass, m_glass_edge, "Z")
    add_glass_panel("Vitrine_Glass_Top_Return", rvx0, rvx1, vy1, rvy1, vz1 - gt, vz1, m_glass, m_glass_edge, "Z")

    # Minimal champagne stainless corner clips at front corners
    clip_s = 0.022
    for clx in (vx0 + 0.01, vx1 - 0.01):
        for clz in (vz0 + 0.01, vz1 - 0.01):
            add_box(
                f"Vitrine_Clip_{clx:.2f}_{clz:.2f}",
                clx - clip_s * 0.5,
                clx + clip_s * 0.5,
                vy0 - 0.002,
                vy0 + gt + 0.006,
                clz - clip_s * 0.5,
                clz + clip_s * 0.5,
                m_champ,
            )

    # --- D. Main vitrine: 6 trays x 6 plump golden-brown croissants (2 rows x 3 cols) ---
    rng = random.Random(2026)
    tray_centers_x = [-1.55, -1.07, -0.59, -0.11, 0.37, 0.85]
    tray_w = 0.42
    tray_d = 0.50
    tray_h = 0.015
    tray_y = -0.37

    for t_idx, tx in enumerate(tray_centers_x, start=1):
        add_box(
            f"Vitrine_Main_Tray_{t_idx}",
            tx - tray_w * 0.5,
            tx + tray_w * 0.5,
            tray_y - tray_d * 0.5,
            tray_y + tray_d * 0.5,
            vz0,
            vz0 + tray_h,
            m_stand,
            bevel_amt=0.0015,
        )
        cols = 3
        rows = 2
        for r_i in range(rows):
            for c_i in range(cols):
                fx = (tx - 0.115) + c_i * 0.115 + rng.uniform(-0.004, 0.004)
                fy = (tray_y - 0.095) + r_i * 0.190 + rng.uniform(-0.004, 0.004)
                cr_obj = bpy.data.objects.new(
                    f"Vitrine_Main_Croissant_T{t_idx}_{r_i}_{c_i}",
                    croissant_mesh,
                )
                cr_obj.location = (fx, fy, vz0 + tray_h)
                cr_obj.rotation_euler = (0.0, 0.0, math.radians(90.0 + rng.uniform(-25.0, 25.0)))
                sc = rng.uniform(0.96, 1.04)
                cr_obj.scale = (sc, sc, sc)
                bpy.context.collection.objects.link(cr_obj)

    # --- E. Return wing vitrine: 2 trays x 6 plump golden-brown croissants (3 rows x 2 cols) ---
    r_tray_x = 0.5 * (rvx0 + rvx1)  # -1.565
    r_tray_centers_y = [0.26, 0.72]
    r_tray_w = 0.50
    r_tray_d = 0.38

    for rt_idx, rty in enumerate(r_tray_centers_y, start=1):
        add_box(
            f"Vitrine_Return_Tray_{rt_idx}",
            r_tray_x - r_tray_w * 0.5,
            r_tray_x + r_tray_w * 0.5,
            rty - r_tray_d * 0.5,
            rty + r_tray_d * 0.5,
            vz0,
            vz0 + tray_h,
            m_stand,
            bevel_amt=0.0015,
        )
        cols = 2
        rows = 3
        for r_i in range(rows):
            for c_i in range(cols):
                fx = (r_tray_x - 0.095) + c_i * 0.190 + rng.uniform(-0.004, 0.004)
                fy = (rty - 0.106) + r_i * 0.106 + rng.uniform(-0.003, 0.003)
                cr_obj = bpy.data.objects.new(
                    f"Vitrine_Return_Croissant_T{rt_idx}_{r_i}_{c_i}",
                    croissant_mesh,
                )
                cr_obj.location = (fx, fy, vz0 + tray_h)
                cr_obj.rotation_euler = (0.0, 0.0, math.radians(rng.uniform(-25.0, 25.0)))
                sc = rng.uniform(0.96, 1.04)
                cr_obj.scale = (sc, sc, sc)
                bpy.context.collection.objects.link(cr_obj)

    # --- F. Two stone pedestal cake stands on the right side of the main counter ---
    stands = [
        ("Stand_Tall", 1.36, -0.44, 0.165, 0.145),
        ("Stand_Low", 1.68, -0.28, 0.105, 0.125),
    ]
    for s_name, sx, sy, sh, sr in stands:
        add_cylinder(f"Vitrine_{s_name}_Base", sx, sy, vz0, vz0 + 0.015, sr * 0.55, 28, m_stand)
        add_cylinder(f"Vitrine_{s_name}_Stem", sx, sy, vz0 + 0.015, vz0 + sh - 0.018, sr * 0.22, 24, m_stand)
        add_cylinder(f"Vitrine_{s_name}_Top", sx, sy, vz0 + sh - 0.018, vz0 + sh, sr, 36, m_stand)

        for k_i, off_x in enumerate((-0.054, 0.054), start=1):
            cr_obj = bpy.data.objects.new(f"Vitrine_{s_name}_Croissant_{k_i}", croissant_mesh)
            cr_obj.location = (sx + off_x, sy + rng.uniform(-0.008, 0.008), vz0 + sh)
            cr_obj.rotation_euler = (0.0, 0.0, math.radians(90.0 + rng.uniform(-25.0, 25.0)))
            sc = rng.uniform(0.95, 1.02)
            cr_obj.scale = (sc, sc, sc)
            bpy.context.collection.objects.link(cr_obj)

    log_stage("L型中央洞石柜台与玻璃展示柜完成")



def add_ceramic_bowl(name: str, cx: float, cy: float, z0: float, r_bot: float, r_top: float, h: float, mat: bpy.types.Material):
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=24,
        radius1=r_bot,
        radius2=r_top,
        depth=h,
    )
    cz = z0 + h * 0.5
    for v in bm.verts:
        v.co.x += cx
        v.co.y += cy
        v.co.z += cz
    for f in bm.faces:
        f.smooth = True
    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.data.materials.append(mat)
    bpy.context.collection.objects.link(obj)
    return obj


def add_fluted_glass_pane(
    name: str,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    mat_fluted: bpy.types.Material,
    n_reeds: int = 18,
):
    """Create a vertically reeded (fluted) glass pane along Y-Z with front face at x0."""
    bm = bmesh.new()
    dy = (y1 - y0) / n_reeds
    reed_depth = (x1 - x0) * 0.55
    x_back = x1
    x_base = x0 + reed_depth
    verts_front = []
    verts_back = []
    sub_per_reed = 4
    total_y = n_reeds * sub_per_reed

    for k in range(total_y + 1):
        y = y0 + (y1 - y0) * (k / total_y)
        phase = (k % sub_per_reed) / sub_per_reed
        bulge = math.sin(math.pi * phase)
        xf = x_base - reed_depth * bulge
        vf_b = bm.verts.new((xf, y, z0))
        vf_t = bm.verts.new((xf, y, z1))
        vb_b = bm.verts.new((x_back, y, z0))
        vb_t = bm.verts.new((x_back, y, z1))
        verts_front.append((vf_b, vf_t))
        verts_back.append((vb_b, vb_t))

    for k in range(total_y):
        f0b, f0t = verts_front[k]
        f1b, f1t = verts_front[k + 1]
        b0b, b0t = verts_back[k]
        b1b, b1t = verts_back[k + 1]
        ff = bm.faces.new([f0b, f1b, f1t, f0t])
        ff.smooth = True
        fb = bm.faces.new([b0b, b0t, b1t, b1b])
        fb.smooth = False
        bm.faces.new([f0t, f1t, b1t, b0t])
        bm.faces.new([b0b, b1b, f1b, f0b])

    bm.faces.new([verts_front[0][0], verts_front[0][1], verts_back[0][1], verts_back[0][0]])
    bm.faces.new([verts_front[-1][1], verts_front[-1][0], verts_back[-1][0], verts_back[-1][1]])

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.data.materials.append(mat_fluted)
    bpy.context.collection.objects.link(obj)
    return obj


def build_right_wall_cabinets(cab_mats: dict) -> None:
    """
    Full-height walnut wall cabinetry along right wall (x = 2.90, y = -1.65 .. 2.35, 4.00m long):
    - Lower cabinets (z = 0.00..0.90, depth 0.60m -> x = 2.30..2.90) with walnut doors, drawer bank & marble countertop
    - Calacatta marble backsplash (z = 0.90..1.52, x = 2.875..2.90)
    - Open walnut cubby niche (z = 1.52..1.78, depth 0.35m -> x = 2.55..2.90) with stacked ceramic bowls/plates & warm LED
    - Upper walnut cabinets with fluted-glass doors (z = 1.78..2.64, depth 0.35m -> x = 2.55..2.90), interior shelves,
      white ceramic tableware, and warm interior/under-cabinet LED lighting.
    """
    m_wal = cab_mats["walnut"]
    m_flut = cab_mats["fluted"]
    m_marb = cab_mats["marble"]
    m_cer = cab_mats["ceramic"]
    m_led = cab_mats["led"]
    m_kick = cab_mats["kick"]

    y_start = -1.65
    y_end = 2.35
    n_bays = 5
    bay_w = (y_end - y_start) / n_bays  # 0.80m per bay
    x_wall = 2.90

    # --- A. Lower base cabinets (depth 0.60m, z = 0.00..0.90) ---
    lx0 = x_wall - 0.60  # 2.30
    add_box("Cab_Lower_Kick", lx0 + 0.05, x_wall, y_start, y_end, 0.0, 0.06, m_kick)
    add_box("Cab_Lower_Carcass", lx0 + 0.02, x_wall, y_start, y_end, 0.06, 0.865, m_wal)

    door_t = 0.020
    gap = 0.004
    for b_idx in range(n_bays):
        by0 = y_start + b_idx * bay_w
        by1 = by0 + bay_w
        if b_idx == 1:
            # 4-drawer bank in bay 2
            dh = (0.865 - 0.06) / 4.0
            for d_i in range(4):
                dz0 = 0.06 + d_i * dh + gap * 0.5
                dz1 = 0.06 + (d_i + 1) * dh - gap * 0.5
                add_box(
                    f"Cab_Lower_Drawer_{b_idx+1}_{d_i+1}",
                    lx0,
                    lx0 + door_t,
                    by0 + gap * 0.5,
                    by1 - gap * 0.5,
                    dz0,
                    dz1,
                    m_wal,
                    bevel_amt=0.0015,
                )
        else:
            ym = 0.5 * (by0 + by1)
            add_box(
                f"Cab_Lower_Door_{b_idx+1}A",
                lx0,
                lx0 + door_t,
                by0 + gap * 0.5,
                ym - gap * 0.5,
                0.06,
                0.862,
                m_wal,
                bevel_amt=0.0015,
            )
            add_box(
                f"Cab_Lower_Door_{b_idx+1}B",
                lx0,
                lx0 + door_t,
                ym + gap * 0.5,
                by1 - gap * 0.5,
                0.06,
                0.862,
                m_wal,
                bevel_amt=0.0015,
            )

    # Marble countertop (z = 0.865..0.90)
    add_box("Cab_Countertop_Marble", lx0 - 0.02, x_wall, y_start - 0.01, y_end + 0.01, 0.865, 0.90, m_marb, bevel_amt=0.002)

    # --- B. Marble backsplash (z = 0.90..1.52) ---
    add_box("Cab_Backsplash_Marble", x_wall - 0.025, x_wall, y_start, y_end, 0.90, 1.52, m_marb)

    # --- C. Upper cabinetry (depth 0.35m -> x = 2.55..2.90, z = 1.52..2.64) ---
    ux0 = x_wall - 0.35  # 2.55
    uz0 = 1.52
    uz_mid = 1.78
    uz1 = 2.64
    panel_t = 0.022

    # Back, bottom, middle divider, top, and vertical bay partitions
    add_box("Cab_Upper_Back", x_wall - 0.02, x_wall, y_start, y_end, uz0, uz1, m_wal)
    add_box("Cab_Upper_Bottom", ux0, x_wall, y_start, y_end, uz0, uz0 + panel_t, m_wal)
    add_box("Cab_Upper_MidDivider", ux0, x_wall, y_start, y_end, uz_mid - panel_t * 0.5, uz_mid + panel_t * 0.5, m_wal)
    add_box("Cab_Upper_Top", ux0, x_wall, y_start, y_end, uz1 - panel_t, uz1, m_wal)

    for p_idx in range(n_bays + 1):
        py = y_start + p_idx * bay_w
        add_box(f"Cab_Upper_Div_{p_idx+1}", ux0, x_wall, py - panel_t * 0.5, py + panel_t * 0.5, uz0, uz1, m_wal)

    # Two interior shelves inside the fluted-glass section
    shelf_zs = [2.06, 2.34]
    for s_idx, sz in enumerate(shelf_zs, start=1):
        add_box(f"Cab_Upper_Shelf_{s_idx}", ux0 + 0.03, x_wall - 0.02, y_start + panel_t, y_end - panel_t, sz - 0.010, sz + 0.010, m_wal)

    # Under-cabinet & interior warm LED strips
    add_box("Cab_LED_Under", ux0 + 0.03, ux0 + 0.055, y_start + 0.04, y_end - 0.04, uz0 - 0.008, uz0, m_led)
    add_box("Cab_LED_Cubby", ux0 + 0.03, ux0 + 0.05, y_start + 0.04, y_end - 0.04, uz_mid - panel_t * 0.5 - 0.008, uz_mid - panel_t * 0.5, m_led)
    add_box("Cab_LED_Upper", ux0 + 0.04, ux0 + 0.06, y_start + 0.04, y_end - 0.04, uz1 - panel_t - 0.008, uz1 - panel_t, m_led)

    # Warm area lights to cast genuine golden glow on backsplash & through fluted glass
    under_light_data = bpy.data.lights.new(name="Cab_Under_LED_Light", type="AREA")
    under_light_data.shape = "RECTANGLE"
    under_light_data.size = 0.06
    under_light_data.size_y = 3.80
    under_light_data.color = (1.0, 0.72, 0.36)
    under_light_data.energy = 26.0
    under_light_obj = bpy.data.objects.new(name="Cab_Under_LED_Light", object_data=under_light_data)
    bpy.context.collection.objects.link(under_light_obj)
    under_light_obj.location = (ux0 + 0.14, 0.5 * (y_start + y_end), uz0 - 0.02)

    upper_light_data = bpy.data.lights.new(name="Cab_Upper_LED_Light", type="AREA")
    upper_light_data.shape = "RECTANGLE"
    upper_light_data.size = 0.06
    upper_light_data.size_y = 3.80
    upper_light_data.color = (1.0, 0.72, 0.36)
    upper_light_data.energy = 18.0
    upper_light_obj = bpy.data.objects.new(name="Cab_Upper_LED_Light", object_data=upper_light_data)
    bpy.context.collection.objects.link(upper_light_obj)
    upper_light_obj.location = (ux0 + 0.14, 0.5 * (y_start + y_end), uz1 - 0.04)

    # --- D. Fluted-glass doors (2 doors per bay, z = 1.79..2.62) ---
    frame_w = 0.036
    door_x0 = ux0 - 0.020
    door_x1 = ux0
    dz0 = uz_mid + panel_t * 0.5 + 0.002
    dz1 = uz1 - panel_t - 0.002

    for b_idx in range(n_bays):
        by0 = y_start + b_idx * bay_w + panel_t * 0.5
        by1 = y_start + (b_idx + 1) * bay_w - panel_t * 0.5
        ym = 0.5 * (by0 + by1)
        for d_tag, (dy0, dy1) in (("A", (by0 + 0.002, ym - 0.002)), ("B", (ym + 0.002, by1 - 0.002))):
            add_box(f"Cab_Door_{b_idx+1}{d_tag}_Stile_L", door_x0, door_x1, dy0, dy0 + frame_w, dz0, dz1, m_wal)
            add_box(f"Cab_Door_{b_idx+1}{d_tag}_Stile_R", door_x0, door_x1, dy1 - frame_w, dy1, dz0, dz1, m_wal)
            add_box(f"Cab_Door_{b_idx+1}{d_tag}_Rail_Bot", door_x0, door_x1, dy0 + frame_w, dy1 - frame_w, dz0, dz0 + frame_w, m_wal)
            add_box(f"Cab_Door_{b_idx+1}{d_tag}_Rail_Top", door_x0, door_x1, dy0 + frame_w, dy1 - frame_w, dz1 - frame_w, dz1, m_wal)
            add_fluted_glass_pane(
                f"Cab_Door_{b_idx+1}{d_tag}_FlutedGlass",
                door_x0 + 0.005,
                door_x1 - 0.005,
                dy0 + frame_w,
                dy1 - frame_w,
                dz0 + frame_w,
                dz1 - frame_w,
                m_flut,
                n_reeds=16,
            )

    # --- E. Ceramic tableware (bowls, stacked plates, cups) in cubbies & behind fluted glass ---
    for b_idx in range(n_bays):
        by_c = y_start + (b_idx + 0.5) * bay_w
        # Open cubby tableware (z = uz0 + panel_t)
        cubby_z = uz0 + panel_t
        for s_off in (-0.18, 0.0, 0.18):
            if b_idx % 2 == 0:
                # Stack of 3 bowls
                for st_i in range(3):
                    add_ceramic_bowl(
                        f"Cab_Cubby_Bowl_{b_idx+1}_{s_off:.2f}_{st_i}",
                        ux0 + 0.16,
                        by_c + s_off,
                        cubby_z + st_i * 0.024,
                        0.042,
                        0.068,
                        0.048,
                        m_cer,
                    )
            else:
                # Stack of 4 plates
                for pl_i in range(4):
                    add_ceramic_bowl(
                        f"Cab_Cubby_Plate_{b_idx+1}_{s_off:.2f}_{pl_i}",
                        ux0 + 0.17,
                        by_c + s_off,
                        cubby_z + pl_i * 0.015,
                        0.075,
                        0.105,
                        0.018,
                        m_cer,
                    )

        # Upper shelf tableware behind fluted glass
        for sh_idx, sh_z in enumerate((uz_mid + panel_t * 0.5, 2.07, 2.35), start=1):
            for s_off in (-0.17, 0.17):
                for st_i in range(3):
                    add_ceramic_bowl(
                        f"Cab_Upper_Ware_{b_idx+1}_S{sh_idx}_{s_off:.2f}_{st_i}",
                        ux0 + 0.16,
                        by_c + s_off,
                        sh_z + st_i * 0.025,
                        0.048,
                        0.078,
                        0.045,
                        m_cer,
                    )

    # Small ceramic dish on marble countertop
    add_ceramic_bowl("Cab_Counter_Bowl", lx0 + 0.25, 1.35, 0.90, 0.055, 0.080, 0.042, m_cer)
    add_ceramic_bowl("Cab_Counter_Jar_1", lx0 + 0.22, -0.45, 0.90, 0.055, 0.055, 0.17, m_flut)
    add_ceramic_bowl("Cab_Counter_Jar_2", lx0 + 0.24, -0.22, 0.90, 0.050, 0.050, 0.14, m_flut)

    log_stage("右墙胡桃木吊柜、长虹玻璃、餐具与灯带完成")



def add_rolling_pin(
    name: str,
    cx: float,
    cy: float,
    z_table: float,
    yaw_deg: float,
    mat_wood: bpy.types.Material,
) -> None:
    """Create a horizontal wooden rolling pin resting on the marble countertop."""
    barrel_r = 0.027
    barrel_len = 0.26
    handle_r = 0.014
    handle_len = 0.085
    cz = z_table + barrel_r

    def make_cyl_part(part_name: str, x_off: float, r: float, length: float):
        bm = bmesh.new()
        bmesh.ops.create_cone(
            bm,
            cap_ends=True,
            cap_tris=False,
            segments=24,
            radius1=r,
            radius2=r,
            depth=length,
        )
        # Rotate cylinder from Z-axis to local X-axis
        rot_y = Matrix.Rotation(math.radians(90.0), 3, "Y")
        rot_z = Matrix.Rotation(math.radians(yaw_deg), 3, "Z")
        for v in bm.verts:
            co = rot_y @ v.co
            co.x += x_off
            co = rot_z @ co
            v.co = Vector((cx + co.x, cy + co.y, cz + co.z))
        for f in bm.faces:
            f.smooth = True
        mesh = bpy.data.meshes.new(f"{part_name}_Mesh")
        bm.to_mesh(mesh)
        bm.free()
        obj = bpy.data.objects.new(part_name, mesh)
        obj.data.materials.append(mat_wood)
        bpy.context.collection.objects.link(obj)

    make_cyl_part(f"{name}_Barrel", 0.0, barrel_r, barrel_len)
    make_cyl_part(f"{name}_Handle_L", -(barrel_len * 0.5 + handle_len * 0.5), handle_r, handle_len)
    make_cyl_part(f"{name}_Handle_R", (barrel_len * 0.5 + handle_len * 0.5), handle_r, handle_len)


def build_rear_prep_table(cab_mats: dict, prep_mats: dict) -> None:
    """
    Rear prep table between the L-shaped counter and the 3-deck oven:
    - Centered at (0.60, 1.55), width 1.70m (x: -0.25..1.45), depth 0.80m (y: 1.15..1.95), height 0.90m
    - Clears left return wing (x <= -1.10), oven (y >= 2.00), cooling racks (y >= 2.40), and right cabinets (x >= 2.30)
    - Walnut base cabinet with recessed kickboard + subtle fine-veined white marble top + 2 wooden rolling pins
    """
    cx, cy = 0.60, 1.55
    w, d, h = 1.70, 0.80, 0.90
    x0, x1 = cx - w * 0.5, cx + w * 0.5  # -0.25 .. 1.45
    y0, y1 = cy - d * 0.5, cy + d * 0.5  #  1.15 .. 1.95

    m_wal = cab_mats["walnut"]
    m_kick = cab_mats["kick"]
    m_marb = prep_mats["marble"]
    m_pin = prep_mats["rolling_pin"]

    # Recessed kickboard (z = 0.00..0.06)
    add_box("PrepTable_Kick", x0 + 0.05, x1 - 0.05, y0 + 0.05, y1 - 0.05, 0.0, 0.06, m_kick)

    # Walnut carcass (z = 0.06..0.855)
    add_box("PrepTable_Carcass", x0 + 0.02, x1 - 0.02, y0 + 0.02, y1 - 0.02, 0.06, 0.855, m_wal)

    # Front & back vertical walnut doors (4 bays along X)
    n_doors = 4
    dw = w / n_doors
    gap = 0.004
    door_t = 0.020
    for i in range(n_doors):
        dx0 = x0 + i * dw + gap * 0.5
        dx1 = x0 + (i + 1) * dw - gap * 0.5
        add_box(f"PrepTable_Door_F_{i+1}", dx0, dx1, y0, y0 + door_t, 0.06, 0.852, m_wal, bevel_amt=0.0015)
        add_box(f"PrepTable_Door_B_{i+1}", dx0, dx1, y1 - door_t, y1, 0.06, 0.852, m_wal, bevel_amt=0.0015)

    # Subtle fine-veined white marble countertop (z = 0.855..0.90)
    add_box(
        "PrepTable_Marble_Top",
        x0 - 0.02,
        x1 + 0.02,
        y0 - 0.02,
        y1 + 0.02,
        0.855,
        h,
        m_marb,
        bevel_amt=0.002,
    )

    # Two horizontal wooden rolling pins at left & right ends of the marble top
    add_rolling_pin("PrepTable_RollingPin_L", x0 + 0.34, cy - 0.06, h, 8.0, m_pin)
    add_rolling_pin("PrepTable_RollingPin_R", x1 - 0.34, cy + 0.04, h, -10.0, m_pin)

    log_stage("后墙胡桃木大理石备餐台与擀面杖完成")



def add_cylinder_pendant(
    name: str,
    cx: float,
    cy: float,
    z_bot: float,
    height: float,
    radius: float,
    pendant_mats: dict,
) -> None:
    """Create a cylindrical brushed-brass pendant light with black ceiling cord and glowing bottom bulb."""
    z_top = z_bot + height
    z_ceil = 3.40

    # Ceiling canopy
    add_cylinder(f"{name}_Canopy", cx, cy, z_ceil - 0.015, z_ceil, 0.032, 24, pendant_mats["brass"])
    # Black suspension cord
    add_cylinder(f"{name}_Cord", cx, cy, z_top, z_ceil - 0.015, 0.004, 12, pendant_mats["cord"])
    # Brass cylinder body
    add_cylinder(f"{name}_Body", cx, cy, z_bot + 0.008, z_top, radius, 32, pendant_mats["brass"])
    # Warm emissive bulb diffuser disk at the bottom opening
    add_cylinder(f"{name}_Bulb", cx, cy, z_bot, z_bot + 0.012, radius * 0.84, 24, pendant_mats["bulb"])

    # Soft warm short-range point light (no shadow) to cast a gentle pool on the counter below
    pt_data = bpy.data.lights.new(name=f"{name}_PointLight", type="POINT")
    pt_data.color = (1.0, 0.72, 0.34)
    pt_data.energy = 16.0
    pt_data.use_shadow = False
    pt_data.shadow_soft_size = 0.06
    pt_data.use_custom_distance = True
    pt_data.cutoff_distance = 1.6
    pt_obj = bpy.data.objects.new(name=f"{name}_PointLight", object_data=pt_data)
    pt_obj.location = (cx, cy, z_bot - 0.03)
    bpy.context.collection.objects.link(pt_obj)


def add_cone_pendant(
    name: str,
    cx: float,
    cy: float,
    z_bot: float,
    height: float,
    r_bot: float,
    r_top: float,
    pendant_mats: dict,
) -> None:
    """Create an open-bottom spun-brass conical pendant shade with black cord and warm inner bulb."""
    z_top = z_bot + height
    z_ceil = 3.40

    add_cylinder(f"{name}_Canopy", cx, cy, z_ceil - 0.015, z_ceil, 0.036, 24, pendant_mats["brass"])
    add_cylinder(f"{name}_Cord", cx, cy, z_top + 0.03, z_ceil - 0.015, 0.004, 12, pendant_mats["cord"])
    add_cylinder(f"{name}_Neck", cx, cy, z_top, z_top + 0.032, r_top, 24, pendant_mats["brass"])

    # Open-bottom conical shade using Solidify modifier for realistic thin spun-metal rim
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=False,
        cap_tris=False,
        segments=40,
        radius1=r_bot,
        radius2=r_top,
        depth=height,
    )
    cz = z_bot + height * 0.5
    for v in bm.verts:
        v.co.x += cx
        v.co.y += cy
        v.co.z += cz
    for f in bm.faces:
        f.smooth = True
    mesh = bpy.data.meshes.new(f"{name}_Shade_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    shade_obj = bpy.data.objects.new(f"{name}_Shade", mesh)
    shade_obj.data.materials.append(pendant_mats["brass"])
    bpy.context.collection.objects.link(shade_obj)

    sol = shade_obj.modifiers.new(name="Solidify", type="SOLIDIFY")
    sol.thickness = 0.004
    sol.offset = 0.0

    # Glowing warm bulb sphere inside the cone
    bm_b = bmesh.new()
    bmesh.ops.create_uvsphere(bm_b, u_segments=20, v_segments=12, radius=0.032)
    for v in bm_b.verts:
        v.co.x += cx
        v.co.y += cy
        v.co.z += z_bot + 0.055
    for f in bm_b.faces:
        f.smooth = True
    mesh_b = bpy.data.meshes.new(f"{name}_Bulb_Mesh")
    bm_b.to_mesh(mesh_b)
    bm_b.free()
    bulb_obj = bpy.data.objects.new(f"{name}_Bulb", mesh_b)
    bulb_obj.data.materials.append(pendant_mats["bulb"])
    bpy.context.collection.objects.link(bulb_obj)

    # Brighter warm short-range point light (no shadow) under the conical pendant shade
    pt_data = bpy.data.lights.new(name=f"{name}_PointLight", type="POINT")
    pt_data.color = (1.0, 0.72, 0.34)
    pt_data.energy = 36.0
    pt_data.use_shadow = False
    pt_data.shadow_soft_size = 0.10
    pt_data.use_custom_distance = True
    pt_data.cutoff_distance = 1.7
    pt_obj = bpy.data.objects.new(name=f"{name}_PointLight", object_data=pt_data)
    pt_obj.location = (cx, cy, z_bot - 0.03)
    bpy.context.collection.objects.link(pt_obj)


def build_brass_pendants(pendant_mats: dict) -> None:
    """
    6 ceiling-hung brushed-brass pendant lights above the counter/aisle (y ~ 0.35..0.45):
    - Left 3: 2 long cylinders (h=0.35m, d=0.09m, staggered z_bot=2.55 & 2.35) + 1 short cylinder (h=0.18m, z_bot=2.20)
    - Center 1: 1 long cylinder (h=0.35m, d=0.09m, z_bot=2.45)
    - Right 2: 1 conical brass shade (h=0.25m, d=0.30m, z_bot=2.50) + 1 long cylinder (h=0.35m, d=0.09m, z_bot=2.45)
    """
    cyl_specs = [
        ("Pendant_Left_1_Long", -1.60, 0.40, 2.55, 0.35, 0.045),
        ("Pendant_Left_2_Long", -1.10, 0.35, 2.35, 0.35, 0.045),
        ("Pendant_Left_3_Short", -0.70, 0.45, 2.20, 0.18, 0.045),
        ("Pendant_Center_Long", 0.20, 0.40, 2.45, 0.35, 0.045),
        ("Pendant_Right_2_Long", 1.80, 0.38, 2.45, 0.35, 0.045),
    ]
    for p_name, px, py, pz_bot, ph, pr in cyl_specs:
        add_cylinder_pendant(p_name, px, py, pz_bot, ph, pr, pendant_mats)

    add_cone_pendant("Pendant_Right_1_Cone", 1.30, 0.40, 2.50, 0.25, 0.15, 0.028, pendant_mats)

    log_stage("6盏黄铜吊灯完成")




def build_range_hood(hood_mats: dict) -> None:
    """
    Dark matte-gray commercial exhaust hood mounted high above the 3-deck oven:
    - Width 1.70m (x: -0.25..1.45, centered at x=0.60), depth 0.60m (y: 2.30..2.90), height 0.35m (z: 2.75..3.10)
    - Central exhaust duct rising from z=3.10 to ceiling z=3.40
    - Thin warm emissive LED strip along the underside (no extra light objects)
    """
    m_metal = hood_mats["metal"]
    m_led = hood_mats["led"]

    x0, x1 = -0.25, 1.45
    y0, y1 = 2.30, 2.90
    z0, z1 = 2.75, 3.10
    cx = 0.5 * (x0 + x1)  # 0.60

    # Main hood canopy box with subtle bevel
    add_box("RangeHood_Canopy", x0, x1, y0, y1, z0, z1, m_metal, bevel_amt=0.004)
    # Recessed lower baffle trim rim
    add_box("RangeHood_Rim_Front", x0 + 0.02, x1 - 0.02, y0 + 0.02, y0 + 0.05, z0 - 0.012, z0, m_metal)
    # Wall-mount rear duct / chimney to ceiling (z = 3.10..3.40)
    add_box("RangeHood_Chimney", cx - 0.24, cx + 0.24, y0 + 0.28, y1 + 0.10, z1, 3.40, m_metal)
    # Thin warm emissive LED strip under the front edge of the hood
    add_box("RangeHood_Warm_LED_Strip", x0 + 0.12, x1 - 0.12, y0 + 0.06, y0 + 0.085, z0 - 0.006, z0 + 0.002, m_led)

    log_stage("层炉上方深色抽油烟机完成")


def setup_lighting() -> None:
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
    w_bg.inputs["Strength"].default_value = 0.15
    wlinks.new(w_bg.outputs["Background"], w_out.inputs["Surface"])

    sun_data = bpy.data.lights.new(name="Sun_Key", type="SUN")
    sun_data.color = (1.0, 0.66, 0.34)
    sun_data.energy = 13.0
    sun_data.angle = math.radians(0.5)

    sun_obj = bpy.data.objects.new(name="Sun_Key", object_data=sun_data)
    bpy.context.collection.objects.link(sun_obj)
    sun_obj.location = (-6.0, -2.0, 4.0)

    elev = math.radians(22.5)
    azim = math.radians(19.0)
    sun_dir = Vector((
        math.cos(elev) * math.cos(azim),
        math.cos(elev) * math.sin(azim),
        -math.sin(elev),
    )).normalized()
    sun_obj.rotation_euler = sun_dir.to_track_quat("-Z", "Y").to_euler()

    fill_data = bpy.data.lights.new(name="Fill_Warm_Bounce", type="AREA")
    fill_data.shape = "RECTANGLE"
    fill_data.size = 6.0
    fill_data.size_y = 2.8
    fill_data.color = (1.0, 0.90, 0.78)
    fill_data.energy = 6.0
    fill_obj = bpy.data.objects.new(name="Fill_Warm_Bounce", object_data=fill_data)
    bpy.context.collection.objects.link(fill_obj)
    fill_obj.location = (0.5, -3.6, 1.7)
    fill_dir = (Vector((0.0, 1.0, 1.5)) - fill_obj.location).normalized()
    fill_obj.rotation_euler = fill_dir.to_track_quat("-Z", "Y").to_euler()

    log_stage("灯光与世界环境完成")


def setup_camera() -> None:
    cam_data = bpy.data.cameras.new(name="Main_Camera")
    cam_data.lens = 28.0
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.05
    cam_data.clip_end = 100.0

    cam_obj = bpy.data.objects.new(name="Main_Camera", object_data=cam_data)
    bpy.context.collection.objects.link(cam_obj)

    cam_pos = Vector((-0.12, -5.76, 1.66))
    target_pos = Vector((-0.12, 0.5, 1.0))
    cam_obj.location = cam_pos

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
    scene.cycles.samples = 256
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.015
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 8
    scene.cycles.transparent_max_bounces = 8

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

    scene.render.resolution_x = 3840
    scene.render.resolution_y = 2160
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"

    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium Contrast"
    except Exception:
        scene.view_settings.view_transform = "Filmic"
        scene.view_settings.look = "Medium Contrast"
    scene.view_settings.exposure = -0.2

    script_dir = os.path.dirname(os.path.abspath(__file__))
    out_path = os.path.join(script_dir, "render-stage-lighting-v14-4k.png")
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
    mat_skylight = create_skylight_panel_material()
    oven_mats = create_oven_materials()
    rack_mats = create_rack_materials()
    counter_mats = create_counter_materials()
    cab_mats = create_cabinet_materials()
    prep_mats = create_preptable_materials()
    pendant_mats = create_pendant_materials()
    hood_mats = create_range_hood_materials()
    street_mats = create_street_materials()
    log_stage("材质创建完成")

    croissant_mesh = create_croissant_mesh(rack_mats["croissant"])

    build_herringbone_floor(mat_oak, mat_subfloor)
    win_spans = build_walls_and_ceiling(mat_wall, mat_baseboard)
    build_left_windows(win_spans, mat_frame, mat_glass, mat_skylight)
    build_exterior_streetscape(street_mats)
    build_three_deck_oven(oven_mats, croissant_mesh)
    build_cooling_racks(rack_mats, croissant_mesh)
    build_central_counter(counter_mats, croissant_mesh)
    build_right_wall_cabinets(cab_mats)
    build_rear_prep_table(cab_mats, prep_mats)
    build_brass_pendants(pendant_mats)
    build_range_hood(hood_mats)

    setup_lighting()
    setup_camera()
    configure_render_and_run()
    log_stage("DONE")


if __name__ == "__main__":
    main()