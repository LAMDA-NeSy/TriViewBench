import json
import os
import random

class QAGenerator:
    def __init__(self, metadata_path, seed=42):
        # 设置随机种子以保证可复现性
        random.seed(seed)
        with open(metadata_path, 'r') as f:
            self.all_data = json.load(f)
        self.levels_data = self.all_data.get("levels", {})

    def find_primary_blocker(self, target_id, cam_name, vis_stats, objects):
        """
        找到在特定视角下遮挡 target_id 的主要物体，且遮挡者必须足够清晰。
        """
        target_stat = vis_stats[cam_name][target_id]
        target_bbox = target_stat["bbox"]
        target_dist = target_stat["distance"]
        
        potential_blockers = []

        for other_id, other_stat in vis_stats[cam_name].items():
            if other_id == target_id:
                continue
            
            # 遮挡者比目标更靠近相机，距离差须超过 0.1，可见比例须至少为 60%。
            if other_stat["distance"] >= target_dist - 0.1 or other_stat["visibility_ratio"] < 0.6:
                continue
                
            # 2. BBox 重叠检查
            other_bbox = other_stat["bbox"]
            y_min = max(target_bbox[0], other_bbox[0])
            x_min = max(target_bbox[1], other_bbox[1])
            y_max = min(target_bbox[2], other_bbox[2])
            x_max = min(target_bbox[3], other_bbox[3])
            
            if y_max > y_min and x_max > x_min:
                overlap_area = (y_max - y_min) * (x_max - x_min)
                potential_blockers.append({
                    "id": other_id,
                    "overlap": overlap_area
                })

        if not potential_blockers:
            return None

        # 按重叠面积排序，选最显著的遮挡者
        potential_blockers.sort(key=lambda x: x["overlap"], reverse=True)
        best_id = potential_blockers[0]["id"]
        return next(o for o in objects if o["name"] == best_id)

    def generate_questions(self, scene, level_id):
        questions = []
        objects = scene["objects"]
        all_view_count = len(objects)
        vis_stats = scene["visibility_stats"]

        # --- 1. 计数类 (全视图, 单视图) ---
        # 1.1 全视图
        questions.append({
            "type": "all_view_count",
            "question": "How many objects are there in the scene in total, considering all views?",
            "answer": str(all_view_count),
            "logic": "Ground truth from objects list."
        })
        # 1.2 单视图
        # 1.2.1 top_view
        unique_towers = set(obj.get("tower_id") for obj in objects)
        tower_count = len(unique_towers)
        questions.append({
            "type": "top_tower_count",
            "question": "Looking only at the top, how many separate towers can you see?",
            "answer": str(tower_count),
            "logic": "Each unique tower_id represents a base on the ground."
        })

        # 1.2.2 front/side_view
        for cam_name in ["front_camera", "side_camera"]:
            # 动态生成view_label
            view_label = cam_name.replace('_camera', '').replace('_', ' ')
            visible_count = sum(1 for k, v in vis_stats[cam_name].items() if v["is_visible"])
            hidden_count = all_view_count - visible_count
            
            # --- 2. 单视图信息不全：不可见 / 高遮挡 ---
            # A. 提问可见数量 (单视图感知)
            questions.append({
                "type": f"{view_label.replace(' ', '_')}_view_count", 
                "question": f"Looking only at the {view_label}, how many objects can you see?",
                "answer": str(visible_count),
                "logic": f"Visible pixels > 0 in {cam_name}."
            })

            # B. 提问隐藏数量 (多视图推理)
            # 只有当难度Level 2 & 4时才提问
            if level_id in [2, 4]:
                keep_q = False
                if hidden_count == 0:
                    # 无完全隐藏物体时，Level 2 保留 10%，Level 4 保留 20%。
                    if level_id == 4:
                        if random.random() < 0.2:
                            keep_q = True
                    elif level_id == 2:
                        if random.random() < 0.1:
                            keep_q = True
                elif hidden_count == 1:
                    # 恰好一个物体完全隐藏时，保留 40%。
                    if random.random() < 0.4:
                        keep_q = True
                elif hidden_count >= 2:
                    # 两个及以上物体完全隐藏时，保留全部。
                    keep_q = True

                if keep_q:
                    questions.append({
                        "type": f"{view_label.replace(' ', '_')}_hidden_count",
                        "question": f"Based on all views, how many objects are completely hidden in the {view_label}?",
                        "answer": str(hidden_count),
                        "logic": f"Total({all_view_count}) - Visible({visible_count}) = {hidden_count}"
                    })
                
            # C. 考察重度遮挡（低可见度但非隐藏）的物体属性 (Level 2 & 4)
            if level_id in [2, 4]:
                for obj_id, stat in vis_stats[cam_name].items():
                    if 0.0 < stat["visibility_ratio"] < 0.30:
                        # 查找遮挡者
                        blocker = self.find_primary_blocker(obj_id, cam_name, vis_stats, objects)
                        if blocker:
                            target_info = next(o for o in objects if o["name"] == obj_id)
                            
                            # 构造高级指代描述
                            # 组合属性：例如 "large purple cylinder"
                            blocker_desc = f"{blocker['size_name']} {blocker['color_name']} {blocker['shape']}"
                            
                            attr_type = random.choice(["color_name", "shape"])
                            attr_label = "color" if "color" in attr_type else "shape"
                            
                            questions.append({
                                "type": f"{view_label.replace(' ', '_')}_occluded_ref",
                                "question": f"In the {view_label}, what is the {attr_label} of the object partially visible behind the {blocker_desc}?",
                                "answer": target_info[attr_type],
                                "logic": f"Blocked by {blocker['name']}."
                            })
                            break  # 每个视角最多生成一道遮挡指代题。

        # --- 3. 跨塔且唯一的空间关系 (Spatial Relation - Unique Objects) ---
        if len(objects) >= 2:
            # 统计每种 [颜色+形状] 出现的次数，确保指代唯一
            appearance_counts = {}
            for obj in objects:
                key = f"{obj['color_name']}_{obj['shape']}"
                appearance_counts[key] = appearance_counts.get(key, 0) + 1
            
            unique_objects = [
                obj for obj in objects 
                if appearance_counts[f"{obj['color_name']}_{obj['shape']}"] == 1
            ]

            # 3.1 X/Y关系判断
            # 从唯一的物体中寻找来自不同 Tower 的配对
            potential_xy_pairs = []
            for i in range(len(unique_objects)):
                for j in range(i + 1, len(unique_objects)):
                    o1, o2 = unique_objects[i], unique_objects[j]
                    if o1.get("tower_id") != o2.get("tower_id"):
                        potential_xy_pairs.append((o1, o2))

            if potential_xy_pairs:
                # 随机选一对，但要检查它在哪个轴上是可用的
                o1, o2 = random.choice(potential_xy_pairs)
                if random.random() > 0.5:
                    o1, o2 = o2, o1 # 随机交换顺序，确保 left/right 趋向 1:1
                # 筛选哪些轴是有效的
                valid_axes = []
                if abs(o1["position"][0] - o2["position"][0]) > 0.1:
                    valid_axes.append("x")
                if abs(o1["position"][1] - o2["position"][1]) > 0.1:
                    valid_axes.append("y")

                if valid_axes:
                    # 只从有明显差异的轴里选
                    axis = random.choice(valid_axes)
                    
                    if axis == "x":
                        relation = "left" if o1["position"][0] > o2["position"][0] else "right"
                        rel_text = "to the left or right of"
                        q_type = "spatial_relation_x"
                    else:
                        relation = "in front of" if o1["position"][1] > o2["position"][1] else "behind"
                        rel_text = "in front of or behind"
                        q_type = "spatial_relation_y"

                    questions.append({
                        "type": q_type,
                        "question": f"In the 3D space, is the {o1['color_name']} {o1['shape']} {rel_text} the {o2['color_name']} {o2['shape']}?",
                        "answer": relation,
                        "logic": f"Axis {axis} valid difference. Unique objs in diff towers."
                    })

            # 3.2 Z关系判断
            potential_z_pairs = []
            for i in range(len(unique_objects)):
                for j in range(i + 1, len(unique_objects)):
                    o1, o2 = unique_objects[i], unique_objects[j]
                    # 必须在同一个塔里，且 Z 轴有明显差异
                    if o1.get("tower_id") == o2.get("tower_id") and abs(o1["position"][2] - o2["position"][2]) > 0.1:
                        potential_z_pairs.append((o1, o2))
            
            if potential_z_pairs:
                o1, o2 = random.choice(potential_z_pairs)
                if random.random() > 0.5:
                    target_obj, ref_obj = o1, o2
                else:
                    target_obj, ref_obj = o2, o1
                relation = "above" if target_obj["position"][2] > ref_obj["position"][2] else "below"
                
                questions.append({
                    "type": "spatial_relation_z",
                    "question": f"In the 3D space, is the {target_obj['color_name']} {target_obj['shape']} above or below the {ref_obj['color_name']} {ref_obj['shape']}?",
                    "answer": relation,
                    "logic": "Within-tower comparison on Z-axis (stacking)."
                })

        # --- 4. 塔高推理 ---
        tower_map = {}
        for o in objects:
            tid = o.get("tower_id", 0)
            tower_map.setdefault(tid, []).append(o)
        
        # 计算最大高度
        all_heights = sorted([len(v) for v in tower_map.values()], reverse=True)
        max_h = all_heights[0] if all_heights else 0
        
        questions.append({
            "type": "tower_height_list",
            "question": "Please list the number of objects in each tower, sorted from tallest to shortest. For example: [3, 2, 1].",
            "answer": str(all_heights),
            "logic": f"Towers sizes are {all_heights}. Sorted descending."
        })

        if max_h > 1 and len(tower_map) > 1:
            questions.append({
                "type": "tower_height_max",
                "question": "What is the maximum number of objects stacked in a single tower?",
                "answer": str(max_h),
                "logic": f"Found {len(tower_map)} towers, the tallest one has {max_h} objects."
            })
        return questions

    def run(self, output_file, stats_file):
        final_qa_data = []
        stats = {
            "total_scenes": 0,
            "total_questions": 0,
            "level_distribution": {},
            "type_distribution": {}
        }
        
        for level_name, scenes in self.levels_data.items():
            stats["level_distribution"][level_name] = {"scene_count": 0, "question_count": 0}
            
            for scene in scenes:
                if scene["level_id"] == 4 and len(scene["objects"]) < 6:
                    continue
                qa_pairs = self.generate_questions(scene, scene["level_id"])
                q_count = len(qa_pairs)
                
                # 更新统计字典
                stats["total_scenes"] += 1
                stats["total_questions"] += q_count
                stats["level_distribution"][level_name]["scene_count"] += 1
                stats["level_distribution"][level_name]["question_count"] += q_count
                
                for q in qa_pairs:
                    q_type = q["type"]
                    stats["type_distribution"][q_type] = stats["type_distribution"].get(q_type, 0) + 1
                
                final_qa_data.append({
                    "scene_id": scene["scene_id"],
                    "level_id": scene["level_id"],
                    "level_name": level_name,
                    "images": scene.get("images", {}), 
                    "question_count": q_count,
                    "qa_pairs": qa_pairs
                })

        # 存储主 QA 文件
        with open(output_file, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(final_qa_data, f, indent=2, ensure_ascii=False)
            
        # 存储统计信息文件
        with open(stats_file, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(stats, f, indent=4, ensure_ascii=False)

        print(f"Dataset saved to {output_file}")
        print(f"Statistics saved to {stats_file}")

if __name__ == "__main__":
    # 配置基础路径
    BASE_DIR = "project/output/lowhigh"
    QA_DIR = "project/qa"
    os.makedirs(QA_DIR, exist_ok=True)

    # 一键运行 1, 2, 3, 4
    for i in [1, 2, 3, 4]:
        metadata_path = f"{BASE_DIR}/full_benchmark_metadata_{i}.json"
        output_qa_path = f"{QA_DIR}/qa_dataset_{i}.json"
        stats_path = f"{QA_DIR}/dataset_stats_{i}.json"

        if os.path.exists(metadata_path):
            print(f"\n>>> Processing Level {i}...")
            # 这里的 seed=42 保证了结果的可重复性
            generator = QAGenerator(metadata_path, seed=42)
            generator.run(output_qa_path, stats_path)
            print(f"Level {i} completed. QA saved to {output_qa_path}")
        else:
            print(f"Warning: Metadata file not found for Level {i} at {metadata_path}")

    print("\nAll levels processed successfully!")

