from models import get_model_engine
import os, json, re, yaml
from tqdm import tqdm
from collections import defaultdict
from datetime import datetime

class Evaluator:
    def __init__(self, config_path, model_type):
        with open(config_path, 'r', encoding='utf-8') as f:
            self.cfg = yaml.safe_load(f)
        if self.cfg['mode'] == "local" and model_type:
            self.cfg['local_config']['model_type'] = model_type
        
        # 统一的引擎获取方式
        engine_cfg = self.cfg['api_config'] if self.cfg['mode'] == 'api' else self.cfg['local_config']
        self.engine = get_model_engine(self.cfg['mode'], engine_cfg)

        self.stats = defaultdict(lambda: defaultdict(lambda: {"correct": 0, "total": 0}))
        
        # 3. 定义层级名称与文件编号的映射
        level_map = {
            "LowCount_LowOcclusion": "1",
            "LowCount_HighOcclusion": "2",
            "HighCount_LowOcclusion": "3",
            "HighCount_HighOcclusion": "4"
        }
        
        self.all_qa_data = []
        base_dir = os.path.dirname(self.cfg['qa_json']) 
        
        print(f"Scanning for datasets in {base_dir}...")

        for lv_name, num in level_map.items():
            # 这里的路径构造为：base_dir/qa_dataset_{num}.json
            qa_path = os.path.join(base_dir, f"qa_dataset_{num}.json")
            
            if os.path.exists(qa_path):
                with open(qa_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.all_qa_data.extend(data)
                print(f"✅ Loaded Level: {lv_name} (from qa_dataset_{num}.json)")
        print(f"Total scenes loaded: {len(self.all_qa_data)}")

    def run(self):

        def is_list_correct(pred_str, gt_str):
            try:
                # 1. 使用正则提取出所有的数字
                import re
                pred_nums = [int(n) for n in re.findall(r'\d+', pred_str)]
                gt_nums = [int(n) for n in re.findall(r'\d+', gt_str)]
                
                # 2. 如果长度都不一样，肯定错
                if len(pred_nums) != len(gt_nums):
                    return False
                    
                # 忽略塔高列表的排列顺序。
                return sorted(pred_nums, reverse=True) == sorted(gt_nums, reverse=True)
            except:
                return False
            
        if not self.all_qa_data:
            print("No data loaded. Please check your file paths.")
            return

        detailed_results = []
        print(f"Starting evaluation in {self.cfg['mode']} mode...")

        for i, item in enumerate(tqdm(self.all_qa_data, desc="Processing Scenes")):
            scene_id = item["scene_id"]
            level_name = item["level_name"]
            
            for q_item in item["qa_pairs"]:
                q_type = q_item["type"]
                
                # 视图选择逻辑
                if q_type == "front_view_count" or q_type == "side_view_count":
                    views = [q_type.split("_")[0]]  # 只给一张图
                elif q_type == "top_tower_count":
                    views = ["top"]
                else:
                    views = ["front", "side", "top"] # 给全景图

                pred, raw = self.engine.infer(level_name, scene_id, q_item, views)
                gt = str(q_item["answer"]).lower()
                if q_type == "tower_height_list":
                    is_correct = is_list_correct(pred, gt)
                else:
                    # 普通题型：去空格后比对
                    is_correct = (pred == gt)

                # 更新统计
                self.stats[level_name][q_type]["total"] += 1
                if is_correct:
                    self.stats[level_name][q_type]["correct"] += 1

                detailed_results.append({
                    "scene_id": scene_id,
                    "level": level_name,
                    "type": q_type,
                    "question": q_item["question"],
                    "prediction": pred,
                    "gt": gt,
                    "correct": is_correct,
                    "raw_response": raw
                })

        self.save_all_to_file(detailed_results)

    def save_all_to_file(self, detailed_results):
        """计算统计数据并保存为包含模型名和时间的 JSON 文件"""
        # 1. 获取模型名称
        model_type = None
        if self.cfg['mode'] == 'api':
            model_name = self.cfg['api_config']['model_name']
        else:
            # 从本地路径中提取文件夹名作为模型名
            model_name = os.path.basename(self.cfg['local_config']['model_path'].rstrip('/'))
            model_type = self.cfg['local_config']['model_type']
        
        # 2. 生成时间戳 (格式: 20240520_143005)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # 3. 构造新的文件名
        # 假设原路径是 "results.json"，新路径会变成 "results_Qwen2.5-VL-7B_20240520_143005.json"
        base_path = self.cfg['output_path']
        name_part, ext_part = os.path.splitext(base_path)
        if model_type:
            final_filename = f"{name_part}_{model_type}_{model_name}_{timestamp}{ext_part}"
        else:
            final_filename = f"{name_part}_{model_name}_{timestamp}{ext_part}"

        summary = {
            "overall": {"correct": 0, "total": 0, "accuracy": 0},
            "levels": {}
        }

        for lv, types in self.stats.items():
            lv_correct = sum(t["correct"] for t in types.values())
            lv_total = sum(t["total"] for t in types.values())
            
            summary["levels"][lv] = {
                "level_accuracy": lv_correct / lv_total if lv_total > 0 else 0,
                "type_breakdown": {
                    t_name: {
                        "acc": t_val["correct"] / t_val["total"],
                        "count": f"{t_val['correct']}/{t_val['total']}"
                    } for t_name, t_val in types.items()
                }
            }
            summary["overall"]["correct"] += lv_correct
            summary["overall"]["total"] += lv_total

        if summary["overall"]["total"] > 0:
            summary["overall"]["accuracy"] = summary["overall"]["correct"] / summary["overall"]["total"]

        final_output = {
            "config_used": {
                "mode": self.cfg['mode'],
                "model": model_name,
                "timestamp": timestamp,
                "qa_source": self.cfg['qa_json']
            },
            "summary": summary,
            "details": detailed_results
        }

        os.makedirs(os.path.dirname(final_filename) or '.', exist_ok=True)
        with open(final_filename, 'w', encoding='utf-8') as f:
            json.dump(final_output, f, indent=2, ensure_ascii=False)

        print(f"\n[Evaluation Complete]")
        print(f"Overall Accuracy: {summary['overall']['accuracy']*100:.2f}%")
        print(f"Detailed report saved to: {final_filename}")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--model_type", type=str, help="Override model_type in config")
    args = parser.parse_args()
    
    Evaluator(args.config, args.model_type).run()
