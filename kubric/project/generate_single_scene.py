import sys
import yaml
import numpy as np
import random
import os
import json
import argparse
import kubric as kb
from utils.scene_utils import create_multiview_scene, create_objects, CLEVR_SIZES

def load_config(yaml_path):
    with open(yaml_path, "r") as f:
        return yaml.safe_load(f)

def set_obj_visibility(kb_obj, visible: bool):
    if hasattr(kb_obj, "linked_objects"):
        for blender_obj in kb_obj.linked_objects.values():
            if hasattr(blender_obj, "hide_render"):
                blender_obj.hide_render = not visible
                blender_obj.hide_viewport = not visible

def get_seg_id(scene, asset_name):
    for idx, asset in enumerate(scene.assets, start=1):
        if hasattr(asset, 'name') and asset.name == asset_name:
            return idx
    return None

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scene_id", type=int, required=True)
    parser.add_argument("--level", type=int, required=True, choices=[1, 2, 3, 4])
    parser.add_argument("--config", type=str, required=True)
    parser.add_argument("--attempt", type=int, default=0)
    args = parser.parse_args()

    full_cfg = load_config(args.config)
    base_cfg = full_cfg
    level_specific_cfg = full_cfg.get("difficulty_levels", {}).get(args.level, {})
    cfg = {**base_cfg, **level_specific_cfg}
        
    # 使用 scene_id 和 attempt 共同决定种子
    seed = cfg["seed"] + args.scene_id + args.attempt * 1000
    random.seed(seed)
    np.random.seed(seed)

    # 1. 初始化场景 (每个进程只初始化一次)
    scene, renderer, simulator, assets, cameras, look_at_target = create_multiview_scene(cfg)
    
    # 2. 布局逻辑
    cell_size = cfg["cell_size"]
    grid_size = cfg["grid_size"]
    all_cells = [(i, j) for i in range(-grid_size//2, grid_size//2)
                        for j in range(-grid_size//2 + 1, grid_size//2 + 1)]
    
    min_objs, max_objs = cfg["min_total_objects"], cfg["max_total_objects"]
    total_objects = random.randint(min_objs, max_objs)
    num_towers = random.randint(min(cfg["min_towers"], total_objects), min(cfg["max_total_objects"], total_objects))
    selected_cells = random.sample(all_cells, num_towers)

    tower_heights = [1] * num_towers
    remaining = total_objects - num_towers
    for _ in range(remaining):
        idx = random.randrange(num_towers)
        if tower_heights[idx] < cfg.get("max_tower_height", 5):
            tower_heights[idx] += 1

    # 3. 放置物体
    actual_obj_list = []
    objects_info = []
    obj_count = 0
    for tower_idx, (i, j) in enumerate(selected_cells):
        x, y = i * cell_size, j * cell_size
        current_z = 0.0
        for layer_idx in range(tower_heights[tower_idx]):
            shape = random.choice(cfg["objects"])
            size_name = random.choice(["small", "large"])
            color_name = random.choice(cfg["object_color_options"][shape])
            material_name = random.choice(["rubber", "metal"])
            orientation = "horizontal" if shape == "cylinder" and random.random() < 0.5 else "vertical"
            rotation_angle = np.random.uniform(0, 2 * np.pi)

            half_height = CLEVR_SIZES[size_name] / 2.0
            z_center = current_z + half_height
            obj_name = f"obj_{obj_count}"
            obj = create_objects(
                asset_source=assets, shape=shape, size_name=size_name,
                color_name=color_name, material_name=material_name,
                position=(x, y, z_center), name=obj_name,
                orientation=orientation, rotation_angle=rotation_angle
            )
            scene += obj
            actual_obj_list.append(obj)
            objects_info.append({
                "name": obj_name, 
                "tower_id": tower_idx,
                "z_layer": layer_idx,
                "shape": shape, 
                "size_name": size_name,
                "color_name": color_name,
                "material_name": material_name,
                "position": [round(x, 2), round(y, 2), round(z_center, 2)]
            })
            obj_count += 1
            current_z = z_center + half_height
    name_to_seg_id = {asset.name: i for i, asset in enumerate(scene.assets, start=1) 
                      if hasattr(asset, 'name')}

    # 4. 可见度计算与验证
    visibility_metadata = {}
    rendered_data_list = {}
    
    # 建立 Seg ID 映射 (O(1) 查找)
    name_to_seg_id = {asset.name: i for i, asset in enumerate(scene.assets, start=1) 
                      if hasattr(asset, 'name')}

    # 用于多维度验证的数据结构
    # { "obj_0": [ratio_cam1, ratio_cam2, ratio_cam3], ... }
    obj_visibility_across_views = {obj.name: [] for obj in actual_obj_list}
    all_horizontal_ratios = []

    for camera in cameras:
        scene.camera = camera
        # A. 渲染全景图
        for o in actual_obj_list: set_obj_visibility(o, True)
        full_render_data = renderer.render_still()
        full_seg = full_render_data["segmentation"]
        rendered_data_list[camera.name] = full_render_data
        
        cam_vis_results = {}
        for target_obj in actual_obj_list:
            # B. 渲染单体图
            for o in actual_obj_list: set_obj_visibility(o, False)
            set_obj_visibility(target_obj, True)
            single_seg = renderer.render_still()["segmentation"]
            
            # C. 计算比例
            seg_id = name_to_seg_id.get(target_obj.name)
            if seg_id:
                visible_coords = np.where(full_seg == seg_id)
                vis_px = int(len(visible_coords[0]))
                # 计算 BBox [ymin, xmin, ymax, xmax]
                if vis_px > 0:
                    bbox = [
                        int(np.min(visible_coords[0])), 
                        int(np.min(visible_coords[1])),
                        int(np.max(visible_coords[0])), 
                        int(np.max(visible_coords[1]))
                    ]
                else:
                    bbox = [0, 0, 0, 0]
                
                # 计算理论最大像素 (单体图)
                full_px = int(np.sum(single_seg == seg_id))
                ratio = vis_px / full_px if full_px > 0 else 0.0

                # 计算物体到相机的距离 (用于判断 QA 中的“远近”)
                cam_pos = np.array(camera.position)
                obj_pos = np.array(target_obj.position)
                distance = float(np.linalg.norm(cam_pos - obj_pos))
                
                cam_vis_results[target_obj.name] = {
                    "visible_pixels": vis_px,
                    "full_pixels": full_px,
                    "visibility_ratio": round(ratio, 4),
                    "is_visible": vis_px > 0,
                    "bbox": bbox,
                    "distance": round(distance, 3)
                }

                # 记录水平视角的比例用于难度验证 (排除 top_camera)
                if camera.name in ["front_camera", "side_camera"]:
                    all_horizontal_ratios.append(ratio)
                    obj_visibility_across_views[target_obj.name].append(ratio)
        
        visibility_metadata[camera.name] = cam_vis_results

    # 5. 严格的难度验证逻辑
    worst_obj_best_horizontal = 1.0
    if obj_visibility_across_views:
        # 先取每个物体在两个水平视角中的最大可见比例，再取其中的最小值。
        best_vis_per_obj = [max(ratios) if ratios else 0.0 for ratios in obj_visibility_across_views.values()]
        worst_obj_best_horizontal = min(best_vis_per_obj)

    # 整体水平视角下的绝对最小可见度
    absolute_min_horizontal = min(all_horizontal_ratios) if all_horizontal_ratios else 1.0
    
    is_valid = False
    if cfg["vis_target"] == "high":
        # 低遮挡：每个物体在两个水平视角下的可见比例都至少为 60%。
        if absolute_min_horizontal >= 0.6:
            is_valid = True
    else: 
        # 高遮挡：至少一个物体在一个水平视角下的可见比例低于 30%。
        # 每个物体在至少一个水平视角下的可见比例必须达到 60%。
        if absolute_min_horizontal < 0.30 and worst_obj_best_horizontal >= 0.6:
            is_valid = True

    if not is_valid:
        sys.exit(2)

    # 6. 成功则保存
    output_dir = os.path.join(cfg["output_dir"], cfg["name"])
    os.makedirs(output_dir, exist_ok=True)

    # 保存图片
    for cam_name, data in rendered_data_list.items():
        kb.write_png(data["rgba"], os.path.join(output_dir, f"{args.scene_id}_{cam_name}.png"))

    scene_json_path = os.path.join(output_dir, f"scene_{args.scene_id}.json")
    
    # 动态构建相机信息：从真实的 camera 对象中获取当前位置
    actual_camera_info = {}
    for cam in cameras:
        actual_camera_info[cam.name] = {
            "position": [round(float(p), 2) for p in cam.position],
            "lookat": [round(p, 2) for p in look_at_target], 
            "focal_length": float(cam.focal_length)
        }

    scene_data = {
        "scene_id": args.scene_id,
        "level_id": int(args.level),
        "coordinate_system": {"x": "left", "y": "front", "z": "up"},
        "cameras": actual_camera_info,
        "images": {cam.name: f"{args.scene_id}_{cam.name}.png" for cam in cameras},
        "objects": objects_info,
        "visibility_stats": visibility_metadata,
    }

    with open(scene_json_path, 'w') as f:
        json.dump(scene_data, f, indent=2, default=lambda o: float(o) if isinstance(o, np.floating) else o)

    print(f"Scene {args.scene_id}: Metadata saved to {scene_json_path}.")
    sys.exit(0) # 成功返回 0

if __name__ == "__main__":
    main()
