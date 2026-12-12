import sys
sys.path.insert(0, "/kubric") 

import kubric as kb
from kubric.renderer.blender import Blender as KubricBlender
from kubric.simulator.pybullet import PyBullet as KubricSimulator
from kubric.core import color
from kubric.assets import AssetSource
from pathlib import Path
import json
import numpy as np
from pyquaternion import Quaternion

CLEVR_COLORS = {
    "blue": color.Color(42/255, 75/255, 215/255),
    "brown": color.Color(129/255, 74/255, 25/255),
    "cyan": color.Color(41/255, 208/255, 208/255),
    "gray": color.Color(87/255, 87/255, 87/255),
    "green": color.Color(29/255, 105/255, 20/255),
    "purple": color.Color(129/255, 38/255, 192/255),
    "red": color.Color(173/255, 35/255, 35/255),
    "yellow": color.Color(255/255, 238/255, 51/255),
}

CLEVR_SIZES = {
    "small": 0.7,
    "large": 1.4
}

def load_kubasic_assets(kubasic_dir="/kubric/assets/KuBasic"):
    """加载 KuBasic 资产源（模型库）"""
    manifest_path = Path(kubasic_dir) / "KuBasic.json"
    with open(manifest_path) as f:
        manifest = json.load(f)

    asset_source = AssetSource(
        name="KuBasic",
        data_dir=kubasic_dir,
        assets=manifest["assets"]
    )
    return asset_source

def add_clevr_lights_and_bg(scene, center, dist, intensity_scale=1.5):
    """动态平衡布光"""
    scene.background = kb.Color(1.0, 1.0, 1.0)
    
    # 顶置主光 - 针对俯视图
    sun = kb.DirectionalLight(
        name="sun_top",
        color=kb.Color.from_name("white"),
        shadow_softness=0.3,
        intensity=0.5 * intensity_scale,
        position=(center[0], center[1], dist * 2),
    )
    sun.look_at((center[0], center[1], 0))
    scene += sun
    
    # 正面关键光 - 针对正视图
    front_light = kb.RectAreaLight(
        name="light_front",
        color=kb.Color.from_name("white"),
        intensity=80 * intensity_scale,
        width=2, height=2,
        position=(center[0], center[1] + dist, dist / 2) # Y轴正方向照射
    )
    front_light.look_at((center[0], center[1], 0))
    scene += front_light

    # 侧面关键光 - 针对侧视图
    side_light = kb.RectAreaLight(
        name="light_side",
        color=kb.Color.from_name("white"),
        intensity=80 * intensity_scale,
        width=2, height=2,
        position=(center[0] - dist, center[1], dist / 2) # 光源位于 X 轴负侧
    )
    side_light.look_at((center[0], center[1], 0))
    scene += side_light

    # 背面补偿光 - 消除死黑
    back_light = kb.RectAreaLight(
        name="light_back",
        color=kb.Color.from_name("white"),
        intensity=40 * intensity_scale,
        width=4, height=4,
        position=(dist / 2, - dist / 2, dist / 2) 
    )
    back_light.look_at((center[0], center[1], 0))
    scene += back_light

    # 环境点光源 在中心稍高位置放置一个全向点光源，模拟室内漫反射，进一步淡化对比度
    ambient_fill = kb.PointLight(
        name="ambient_fill",
        color=kb.Color.from_name("white"),
        intensity=15 * intensity_scale,
        position=(0, 0, dist)
    )
    scene += ambient_fill
    
def add_floor(scene, size=4.0, center=(0, 0)):
    """
    放置地面
    :param size: 半长
    :param center:中心点
    """
    floor = kb.Cube(
        name="floor",
        scale=(size, size, 0.05),
        position=(center[0], center[1], -0.05),
        static=True
    )
    scene += floor

def get_material(color, material="rubber"):
    """
    创建 CLEVR 风格材质
    :param color: 颜色名（如 "red"）
    :param material: "rubber" 或 "metal"
    """
    color_val = CLEVR_COLORS[color]

    if material == "rubber":
        return kb.PrincipledBSDFMaterial(
            color=color_val,
            roughness=0.6,
            metallic=0.0,
            specular=0.25,   # 橡胶表面柔和高光
            ior=1.25         # 低折射率（更哑光）
        )
    elif material == "metal":
        return kb.PrincipledBSDFMaterial(
            color=color_val,
            roughness=0.2,
            metallic=1.0,    # 纯金属反射
            specular=0.5,    # 对金属几乎无影响，但保持一致
            ior=2.5          # 金属高折射率
        )
    else:
        raise ValueError(f"Unknown material_type: {material}")

def create_objects(asset_source, shape, size_name, color_name, material_name, position, name,
                   orientation="vertical", rotation_angle=None):
    """
    创建一个物体cube/sphere/cylinder，圆柱支持水平放置。
    """
    size_val = CLEVR_SIZES[size_name]
    material = get_material(color_name, material_name)

    # 水平绕z轴旋转
    if rotation_angle is None:
        rotation_angle = np.random.uniform(0, 2 * np.pi)

    z_rotation_q = Quaternion(axis=[0, 0, 1], angle=rotation_angle)

    if shape == "cube":
        obj = asset_source.create("cube", name=name, scale=size_val, position=position, material=material)
        obj.quaternion = z_rotation_q
    elif shape == "sphere":
        obj = kb.Sphere(name=name, scale=size_val/2, position=position, material=material)
        # Sphere 外观旋转不变，但仍设置 quaternion 保持一致性
        obj.quaternion = z_rotation_q
    elif shape == "cylinder":
        obj = asset_source.create("cylinder", name=name, scale=size_val, position=position, material=material)
        if orientation == "horizontal":
            base_q = Quaternion(axis=[1, 0, 0], angle=np.pi / 2)
        elif orientation == "vertical":
            base_q = Quaternion()
        else:
            raise ValueError(f"Invalid orientation: {orientation}")
        obj.quaternion = base_q * z_rotation_q
    else:
        raise ValueError(f"Unknown shape: {shape}")
    obj.shape_name = shape
    obj.color_name = color_name
    obj.size_name = size_name
    obj.material_name = material_name
    obj.orientation = orientation
    obj.rotation_angle = rotation_angle
    return obj

def can_support(shape, orientation):
    """判断该物体是否能支撑其他物体"""
    if shape == "sphere":
        return False
    if shape == "cylinder" and orientation == "horizontal":
        return False
    return True

def create_multiview_scene(cfg):
    scene = kb.Scene(resolution=cfg["resolution"])
    renderer = KubricBlender(scene)
    simulator = KubricSimulator(scene)
    assets = load_kubasic_assets()
    grid_size = cfg["grid_size"]
    cell_size = cfg["cell_size"]
    dist = grid_size * cell_size
    width = grid_size * cell_size / 2.0
    if grid_size % 2 == 1:
        center=(0, 0)
    else:
        center=(-cell_size / 2.0, cell_size / 2.0)
    add_floor(scene, size=width, center=center)
    add_clevr_lights_and_bg(scene, center=center, dist=dist)

    # --- 创建多个相机 ---
    look_at_target = (float(center[0]), float(center[1]), float(CLEVR_SIZES["large"]))
    cameras = [] # 存储相机对象的列表
    for cam_cfg in cfg["cameras"]: # 遍历配置文件中的 cameras 列表
        name = cam_cfg["name"]
        # 根据相机名称动态计算位置
        if name == "front_camera":
            pos = (center[0], center[1] + dist, dist / 2)
        elif name == "side_camera":
            pos = (center[0] - dist, center[1], dist / 2)
        elif name == "top_camera":
            pos = (center[0], center[1], dist * 1.2)
        else:
            pos = tuple(cam_cfg["position"]) # 备选

        camera = kb.PerspectiveCamera(
            name=name,
            focal_length=cam_cfg["focal"],
            position=pos,
            look_at=look_at_target
        )
        scene += camera
        cameras.append(camera)
    return scene, renderer, simulator, assets, cameras, look_at_target # 返回相机列表
