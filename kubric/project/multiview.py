import yaml
import os
import subprocess
import sys
import json
import argparse

def load_config(yaml_path):
    with open(yaml_path, "r") as f:
        return yaml.safe_load(f)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", "-c", required=True)
    parser.add_argument("--levels", type=int, nargs="+", default=[1, 2, 3, 4])
    args = parser.parse_args()

    cfg = load_config(args.config)
    DIFFICULTY_LEVELS = cfg.get("difficulty_levels", {})
    scene_num = cfg.get("scene_num", 1)
    output_base_dir = cfg["output_dir"]
    missing_levels = sorted(set(args.levels) - DIFFICULTY_LEVELS.keys())
    if missing_levels:
        parser.error(f"Missing configuration for levels {missing_levels}.")
    os.makedirs(output_base_dir, exist_ok=True)

    # 1. 循环生成
    for level_id in args.levels:
        level_name = DIFFICULTY_LEVELS[level_id]["name"]
        print(f"\n>>> LEVEL {level_id}: {level_name} <<<")
        
        for i in range(scene_num):
            success = False
            attempt = 0
            while not success and attempt < 20:
                print(f"Scene {i} | Attempt {attempt}...", end=" ")
                result = subprocess.run([
                    sys.executable, "project/generate_single_scene.py",
                    "--scene_id", str(i),
                    "--level", str(level_id),
                    "--config", args.config,
                    "--attempt", str(attempt)
                ], stdout=None, stderr=None) # 设置为 None 表示继承父进程的终端窗口

                if result.returncode == 0:
                    print("SUCCESS")
                    success = True
                elif result.returncode == 2:
                    print("RETRY (Occlusion Mismatch)")
                    attempt += 1
                else:
                    print("FATAL ERROR")
                    print(result.stderr)
                    sys.exit(1)

    # 2. 合并 JSON
    print("\nMerging metadata...")
    all_data = {
        "config": cfg, 
        "levels": {}, 
        "stats": {
            "total_scenes": 0,
            "scenes_per_level": {}
        }
    }

    for level_id in args.levels:
        level_config = DIFFICULTY_LEVELS[level_id]
        level_name = level_config["name"]
        
        level_scenes = []
        for i in range(scene_num):
            path = os.path.join(output_base_dir, level_name, f"scene_{i}.json")
            if os.path.exists(path):
                with open(path, 'r') as f:
                    level_scenes.append(json.load(f))
        
        # 1. 存储场景数据
        all_data["levels"][level_name] = level_scenes
        
        # 2. 统计该 level 的成功数量
        count = len(level_scenes)
        if count == 0:
            raise SystemExit(f"No valid scenes were generated for level {level_id}.")
        all_data["stats"]["scenes_per_level"][level_name] = count
        all_data["stats"]["total_scenes"] += count

    levels_suffix = "".join(map(str, sorted(list(set(args.levels)))))
    filename = f"full_benchmark_metadata_{levels_suffix}.json"
    output_path = os.path.join(output_base_dir, filename)

    # --- 写入总文件 ---
    print(f"\nSaving merged metadata to: {output_path}")
    with open(output_path, 'w') as f:
        json.dump(all_data, f, indent=2)

    print(f"All done! Total scenes generated: {all_data['stats']['total_scenes']}")

if __name__ == "__main__":
    main()
