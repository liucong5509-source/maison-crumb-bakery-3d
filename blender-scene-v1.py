# -*- coding: utf-8 -*-
"""
可颂烘焙间 3D 场景 —— 完整脚本 v1（拼装版）
================================================
把舞台部分（blender-part-stage.py）和家具部分（blender-part-furniture.py）
拼起来建完整场景，再出第一张测试渲染帧。

跑法（AMD 实例，headless）：
    blender -b --python blender-scene-v1.py
输出：同目录 render-v1-test.png（1280×720，Cycles，64 采样）
正式帧参数在文件末尾注释里（1920×1080，256 采样），等测试帧构图验过再开。

注意：
- 两个 part 文件用 exec 载入各自独立的命名空间（不触发它们的 __main__），
  再按顺序调 build_stage()、build_furniture()。
- 场景清理只在这里做一次（part 文件里没有清理，别往 part 里加）。
- 地板 v1 是顺铺木板，人字拼是 v2 项（见 blender-part-stage.py 注释）。

参考图：现代版-正面三刻视角.jpg（2720×1530）
"""

import os
import sys
import bpy

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()


def _load_part(fname):
    """载入一个 part 文件到独立命名空间，返回它的 globals（不触发 __main__）。"""
    path = os.path.join(HERE, fname)
    if not os.path.exists(path):
        raise FileNotFoundError("找不到 part 文件：%s" % path)
    g = {"__name__": fname[:-3].replace("-", "_")}
    with open(path, encoding="utf-8") as f:
        exec(compile(f.read(), path, "exec"), g)
    return g


def _clear_scene():
    """删掉默认的立方体、灯、相机（只做一次）。"""
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    print("[拼装] 场景已清空")


def _setup_render(test=True):
    """渲染设置：Cycles；按 OPTIX → CUDA → HIP 顺序找 GPU，都没有就用 CPU。"""
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    device = "CPU"
    for backend in ("OPTIX", "CUDA", "HIP"):
        try:
            prefs = bpy.context.preferences.addons["cycles"].preferences
            prefs.compute_device_type = backend
            prefs.get_devices()
            found = [d for d in prefs.devices if d.type == backend]
            if found:
                for d in prefs.devices:
                    d.use = (d.type == backend)
                device = "GPU"
                print("[拼装] 渲染设备：GPU（%s：%s）" % (
                    backend, ", ".join(d.name for d in found)))
                break
            print("[拼装] %s：未找到设备" % backend)
        except Exception as e:  # noqa: BLE001 - 该后端不可用就试下一个
            print("[拼装] %s 探测失败（%s）" % (backend, e))
    if device == "CPU":
        print("[拼装] 渲染设备：CPU")
    scene.cycles.device = device
    if test:
        scene.cycles.samples = 64
        scene.render.resolution_x = 1280
        scene.render.resolution_y = 720
        out = os.path.join(HERE, "render-v1-test.png")
    else:
        scene.cycles.samples = 256
        scene.render.resolution_x = 1920
        scene.render.resolution_y = 1080
        out = os.path.join(HERE, "render-v1.png")
    scene.render.filepath = out
    scene.render.image_settings.file_format = "PNG"
    print("[拼装] 渲染设备：%s，输出：%s" % (device, out))
    return out


def main():
    print("[拼装] 开始：现代可颂烘焙间 v1")
    _clear_scene()

    stage = _load_part("blender-part-stage.py")
    furn = _load_part("blender-part-furniture.py")

    print("[拼装] 建舞台……")
    stage["build_stage"]()
    print("[拼装] 建家具……")
    furn["build_furniture"]()

    out = _setup_render(test=True)
    print("[拼装] 开始渲染测试帧……")
    bpy.ops.render.render(write_still=True)
    print("[拼装] 完成：%s" % out)


if __name__ == "__main__":
    main()
