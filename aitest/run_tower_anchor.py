"""Evaluate tower reconstruction using footprints identified in the top view.

The model estimates tower heights from all three views. The runner converts
those estimates into answers for the configured question types.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml


LEVEL_MAP = {
    "LowCount_LowOcclusion": "1",
    "LowCount_HighOcclusion": "2",
    "HighCount_LowOcclusion": "3",
    "HighCount_HighOcclusion": "4",
}
LEVEL_ORDER = {name: idx for idx, name in enumerate(LEVEL_MAP, start=1)}
TARGET_TYPES = {"tower_height_list", "all_view_count"}


def load_dataset(qa_json: str) -> list[dict[str, Any]]:
    base_dir = Path(qa_json)
    if base_dir.is_file():
        return json.loads(base_dir.read_text(encoding="utf-8"))
    if not base_dir.exists():
        base_dir = Path(os.path.dirname(qa_json))

    full_data: list[dict[str, Any]] = []
    for _, level_id in LEVEL_MAP.items():
        qa_path = base_dir / f"qa_dataset_{level_id}.json"
        if qa_path.exists():
            full_data.extend(json.loads(qa_path.read_text(encoding="utf-8")))
    return full_data


def image_path(img_dir: str, level_name: str, scene_id: int, view: str) -> Path:
    return Path(img_dir) / level_name / f"{scene_id}_{view}_camera.png"


def encode_image(path: Path) -> str:
    with path.open("rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def extract_json_object(text: str) -> str:
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL | re.IGNORECASE)
    if fence:
        text = fence.group(1).strip()
    if text.startswith("{") and text.endswith("}"):
        return text
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return text


def parse_json_lenient(text: str) -> dict[str, Any]:
    candidate = extract_json_object(text)
    try:
        value = json.loads(candidate)
        return value if isinstance(value, dict) else {}
    except json.JSONDecodeError:
        return {}


def nums(value: object) -> list[int]:
    return [int(n) for n in re.findall(r"-?\d+", str(value)) if int(n) >= 0]


def normalize_height_list(value: object) -> list[int]:
    if isinstance(value, list):
        parsed: list[int] = []
        for item in value:
            try:
                number = int(item)
            except (TypeError, ValueError):
                continue
            if number >= 0:
                parsed.append(number)
        return sorted(parsed, reverse=True)
    return sorted(nums(value), reverse=True)


def build_anchor_prompt(compact: bool = False) -> str:
    if compact:
        return """You are given ONLY the top orthographic view of a synthetic 3D scene.

Task: count and locate tower footprints.

Rules:
- A tower is one ground footprint.
- A single unstacked ground object is also a tower of height 1.
- Do not estimate heights.
- Output compact JSON only.

Return ONLY this valid JSON:
{
  "tower_count": 0,
  "anchors": [
    {"tid": "T1", "pos": ["left|center|right", "front|middle|back"]}
  ]
}"""

    return """You are given ONLY the top orthographic view of a synthetic 3D scene.

Goal: anchor tower footprints, not heights.

Scene rules:
- Objects are cubes, spheres, or cylinders.
- Colors are blue, green, red, yellow, purple, brown, gray, cyan.
- Sizes are small or large.
- A tower is one ground footprint.
- A single unstacked ground object is also a tower of height 1.
- From the top view, each distinct visible footprint/top object usually corresponds to one tower anchor.
- Do not estimate full heights in this step.

Return ONLY valid JSON. No markdown, no explanation.

Schema:
{
  "tower_count": 0,
  "anchors": [
    {
      "tid": "T1",
      "top_position": {"x": "left|center|right", "y": "front|middle|back"},
      "top_object": {"color": "unknown", "shape": "unknown", "size": "unknown"},
      "nearby_or_overlapping": [],
      "confidence": 0.0
    }
  ],
  "uncertain": []
}"""


def build_height_prompt(anchor_json: str, compact: bool = False, mid: bool = False) -> str:
    if compact:
        return f"""You are given three orthographic views in this order: front, side, top.

Task: estimate the tower-height list from the top-view anchors.

Rules:
- A tower is one ground footprint.
- A single unstacked object is a tower of height 1.
- Use the top anchors as the fixed tower set.
- Do NOT output evidence or prose.
- Do NOT create extra towers unless the top anchors clearly missed a separate footprint.
- height_list must contain one integer height per final tower, sorted from tallest to shortest.
- total_objects must equal sum(height_list).

Top-view tower anchors:
{anchor_json}

Return ONLY this compact valid JSON:
{{
  "height_list": [1],
  "total_objects": 1,
  "uncertain_count": 0
}}"""

    if mid:
        return f"""You are given three orthographic views in this order: front, side, top.

Task: estimate the height of every tower anchored from the top view.

Rules:
- A tower is one ground footprint.
- A single unstacked object is a tower of height 1.
- Use the top anchors as the fixed tower set.
- For each tower, output a short bottom-to-top object signature using color+shape only.
- Do NOT write prose explanations or long evidence.
- Do NOT create extra towers unless the top anchors clearly missed a separate footprint.
- height_list must contain all tower heights sorted from tallest to shortest.
- total_objects must equal sum(height_list).

Top-view tower anchors:
{anchor_json}

Return ONLY valid JSON in this schema:
{{
  "tower_heights": [
    ["T1", 2, ["blue cube", "gray sphere"]],
    ["T2", 1, ["red sphere"]]
  ],
  "height_list": [2, 1],
  "total_objects": 3,
  "uncertain": []
}}"""

    return f"""You are given three orthographic views in this order: front, side, top.

Task: estimate the height of every tower anchored from the top view.

Use this coarse-to-fine procedure:
1. Treat the top-view anchors below as candidate ground footprints.
2. For each anchor, match its x/y position to evidence in front and side views.
3. Estimate how many objects are vertically stacked at that footprint.
4. A single unstacked object is a tower of height 1.
5. Do not create extra towers unless there is clear evidence of a separate ground footprint.
6. If two views conflict, choose the height best supported by front/side vertical evidence and record the conflict.

Top-view tower anchors:
{anchor_json}

Return ONLY valid JSON. No markdown, no explanation.

Schema:
{{
  "towers": [
    {{
      "tid": "T1",
      "height": 1,
      "top_position": {{"x": "left|center|right", "y": "front|middle|back"}},
      "evidence": {{
        "top": "short evidence",
        "front": "short evidence",
        "side": "short evidence"
      }},
      "confidence": 0.0
    }}
  ],
  "height_list": [],
  "total_objects": 0,
  "uncertain": []
}}"""


class APIBackend:
    def __init__(self, cfg: dict[str, Any]):
        from openai import OpenAI

        api_key = os.path.expandvars(str(cfg.get("api_key", "")))
        base_url = os.path.expandvars(str(cfg.get("base_url", ""))).strip()
        if not api_key or api_key == "${TRIVIEW_API_KEY}":
            raise ValueError("Missing API key. Set TRIVIEW_API_KEY or api_config.api_key.")
        if not base_url.startswith(("https://", "http://")):
            raise ValueError("Set TRIVIEW_API_BASE_URL or api_config.base_url to an HTTP(S) endpoint.")
        self.client = OpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=float(cfg.get("timeout", 90)),
        )
        self.model_name = cfg["model_name"]
        self.anchor_max_tokens = int(cfg.get("anchor_max_tokens", 700))
        self.height_max_tokens = int(cfg.get("height_max_tokens", 1200))
        self.compact_anchor_output = bool(cfg.get("compact_anchor_output", False))
        self.compact_height_output = bool(cfg.get("compact_height_output", False))
        self.mid_height_output = bool(cfg.get("mid_height_output", False))
        self.retries = int(cfg.get("retries", 3))

    def call(self, prompt: str, images: list[Path], max_tokens: int) -> str:
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        for path in images:
            content.append(
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/png;base64,{encode_image(path)}",
                        "detail": "high",
                    },
                }
            )

        for attempt in range(self.retries):
            try:
                resp = self.client.chat.completions.create(
                    model=self.model_name,
                    messages=[{"role": "user", "content": content}],
                    temperature=0.0,
                    seed=42,
                    max_tokens=max_tokens,
                    top_p=1.0,
                )
                return resp.choices[0].message.content or ""
            except Exception as exc:
                if attempt == self.retries - 1:
                    raise
                print(f"[retry] API error: {exc}", flush=True)
                time.sleep(2)
        raise RuntimeError("unreachable")

    def anchor(self, top_image: Path) -> str:
        return self.call(
            build_anchor_prompt(compact=self.compact_anchor_output),
            [top_image],
            self.anchor_max_tokens,
        )

    def heights(self, anchor_json: str, images: list[Path]) -> str:
        return self.call(
            build_height_prompt(
                anchor_json,
                compact=self.compact_height_output,
                mid=self.mid_height_output,
            ),
            images,
            self.height_max_tokens,
        )


class LocalQwenBackend:
    def __init__(self, cfg: dict[str, Any]):
        import torch
        from qwen_vl_utils import process_vision_info
        from transformers import AutoModelForImageTextToText, AutoProcessor

        self.torch = torch
        self.process_vision_info = process_vision_info
        self.model_path = os.path.expandvars(str(cfg["model_path"]))
        self.anchor_max_tokens = int(cfg.get("anchor_max_tokens", 700))
        self.height_max_tokens = int(cfg.get("height_max_tokens", 1200))
        self.compact_anchor_output = bool(cfg.get("compact_anchor_output", False))
        self.compact_height_output = bool(cfg.get("compact_height_output", False))
        self.mid_height_output = bool(cfg.get("mid_height_output", False))

        print(f"Loading Local Qwen from: {self.model_path}", flush=True)
        self.model = AutoModelForImageTextToText.from_pretrained(
            self.model_path,
            dtype=torch.bfloat16,
            device_map="auto",
            trust_remote_code=True,
            attn_implementation=cfg.get("attn_implementation", "flash_attention_2"),
        ).eval()
        self.processor = AutoProcessor.from_pretrained(
            self.model_path,
            use_fast=False,
            trust_remote_code=True,
        )
        print("Local Qwen model and processor ready.", flush=True)

    def call(self, prompt: str, images: list[Path], max_tokens: int) -> str:
        content: list[dict[str, Any]] = []
        for path in images:
            content.append({"type": "image", "image": f"file://{path.resolve()}"})
        content.append({"type": "text", "text": prompt})

        messages = [{"role": "user", "content": content}]
        text = self.processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        image_inputs, video_inputs = self.process_vision_info(messages)
        inputs = self.processor(
            text=[text],
            images=image_inputs,
            videos=video_inputs,
            padding=True,
            return_tensors="pt",
        ).to(self.model.device)

        with self.torch.no_grad():
            generated_ids = self.model.generate(
                **inputs,
                max_new_tokens=max_tokens,
                do_sample=False,
                num_beams=1,
            )

        return self.processor.batch_decode(
            [out_ids[len(in_ids):] for in_ids, out_ids in zip(inputs.input_ids, generated_ids)],
            skip_special_tokens=True,
            clean_up_tokenization_spaces=False,
        )[0]

    def anchor(self, top_image: Path) -> str:
        return self.call(
            build_anchor_prompt(compact=self.compact_anchor_output),
            [top_image],
            self.anchor_max_tokens,
        )

    def heights(self, anchor_json: str, images: list[Path]) -> str:
        return self.call(
            build_height_prompt(
                anchor_json,
                compact=self.compact_height_output,
                mid=self.mid_height_output,
            ),
            images,
            self.height_max_tokens,
        )


class LocalInternVLBackend:
    def __init__(self, cfg: dict[str, Any]):
        import torch
        import torchvision.transforms as T
        from PIL import Image
        from torchvision.transforms.functional import InterpolationMode
        from transformers import AutoModel, AutoTokenizer

        self.torch = torch
        self.Image = Image
        self.model_path = os.path.expandvars(str(cfg["model_path"]))
        self.anchor_max_tokens = int(cfg.get("anchor_max_tokens", 700))
        self.height_max_tokens = int(cfg.get("height_max_tokens", 1200))
        self.compact_anchor_output = bool(cfg.get("compact_anchor_output", False))
        self.compact_height_output = bool(cfg.get("compact_height_output", False))
        self.mid_height_output = bool(cfg.get("mid_height_output", False))
        self.img_size = int(cfg.get("img_size", 448))

        mean, std = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)
        self.transform = T.Compose(
            [
                T.Lambda(lambda img: img.convert("RGB") if img.mode != "RGB" else img),
                T.Resize((self.img_size, self.img_size), interpolation=InterpolationMode.BICUBIC),
                T.ToTensor(),
                T.Normalize(mean=mean, std=std),
            ]
        )

        print(f"Loading Local InternVL from: {self.model_path}", flush=True)
        self.model = AutoModel.from_pretrained(
            self.model_path,
            torch_dtype=torch.bfloat16,
            low_cpu_mem_usage=True,
            trust_remote_code=True,
            device_map="auto",
            attn_implementation=cfg.get("attn_implementation", "flash_attention_2"),
        ).eval()
        self.tokenizer = AutoTokenizer.from_pretrained(
            self.model_path,
            trust_remote_code=True,
            use_fast=False,
        )
        print("Local InternVL model and tokenizer ready.", flush=True)

    def find_closest_aspect_ratio(self, aspect_ratio, target_ratios, width, height):
        best_ratio_diff = float("inf")
        best_ratio = (1, 1)
        area = width * height
        for ratio in target_ratios:
            target_aspect_ratio = ratio[0] / ratio[1]
            ratio_diff = abs(aspect_ratio - target_aspect_ratio)
            if ratio_diff < best_ratio_diff:
                best_ratio_diff = ratio_diff
                best_ratio = ratio
            elif ratio_diff == best_ratio_diff:
                if area > 0.5 * self.img_size * self.img_size * ratio[0] * ratio[1]:
                    best_ratio = ratio
        return best_ratio

    def dynamic_preprocess(self, image, min_num=1, max_num=12, use_thumbnail=True):
        orig_width, orig_height = image.size
        aspect_ratio = orig_width / orig_height
        target_ratios = set(
            (i, j)
            for n in range(min_num, max_num + 1)
            for i in range(1, n + 1)
            for j in range(1, n + 1)
            if min_num <= i * j <= max_num
        )
        target_ratios = sorted(target_ratios, key=lambda x: x[0] * x[1])
        target_aspect_ratio = self.find_closest_aspect_ratio(
            aspect_ratio, target_ratios, orig_width, orig_height
        )
        target_width = self.img_size * target_aspect_ratio[0]
        target_height = self.img_size * target_aspect_ratio[1]
        blocks = target_aspect_ratio[0] * target_aspect_ratio[1]
        resized_img = image.resize((target_width, target_height))
        processed_images = []
        for i in range(blocks):
            box = (
                (i % (target_width // self.img_size)) * self.img_size,
                (i // (target_width // self.img_size)) * self.img_size,
                ((i % (target_width // self.img_size)) + 1) * self.img_size,
                ((i // (target_width // self.img_size)) + 1) * self.img_size,
            )
            processed_images.append(resized_img.crop(box))
        if use_thumbnail and len(processed_images) != 1:
            processed_images.append(image.resize((self.img_size, self.img_size)))
        return processed_images

    def load_image_stack(self, image_path: Path):
        image = self.Image.open(image_path).convert("RGB")
        tiles = self.dynamic_preprocess(image, use_thumbnail=True, max_num=12)
        return self.torch.stack([self.transform(tile) for tile in tiles])

    def call(self, prompt: str, images: list[Path], max_tokens: int) -> str:
        device = next(self.model.parameters()).device
        all_pixel_values, num_patches_list, image_prefix = [], [], ""
        for idx, path in enumerate(images, start=1):
            pixel_values = self.load_image_stack(path).to(self.torch.bfloat16).to(device)
            all_pixel_values.append(pixel_values)
            num_patches_list.append(pixel_values.size(0))
            image_prefix += f"Image-{idx}: <image>\n"

        combined_pixel_values = self.torch.cat(all_pixel_values, dim=0)
        full_prompt = f"{image_prefix}{prompt}"
        generation_config = {"max_new_tokens": max_tokens, "do_sample": False}
        with self.torch.no_grad():
            return self.model.chat(
                self.tokenizer,
                combined_pixel_values,
                full_prompt,
                generation_config,
                num_patches_list=num_patches_list,
                history=None,
            )

    def anchor(self, top_image: Path) -> str:
        return self.call(
            build_anchor_prompt(compact=self.compact_anchor_output),
            [top_image],
            self.anchor_max_tokens,
        )

    def heights(self, anchor_json: str, images: list[Path]) -> str:
        return self.call(
            build_height_prompt(
                anchor_json,
                compact=self.compact_height_output,
                mid=self.mid_height_output,
            ),
            images,
            self.height_max_tokens,
        )


def build_backend(cfg: dict[str, Any]) -> APIBackend | LocalQwenBackend | LocalInternVLBackend:
    if cfg["mode"] == "api":
        return APIBackend(cfg["api_config"])
    if cfg["mode"] == "local":
        local_cfg = cfg["local_config"]
        model_type = local_cfg.get("model_type", "qwen")
        if model_type == "qwen":
            return LocalQwenBackend(local_cfg)
        if model_type in {"internvl", "internvl_direct"}:
            return LocalInternVLBackend(local_cfg)
        raise ValueError(
            "run_tower_anchor.py local mode supports model_type: qwen, internvl, internvl_direct; "
            f"got {model_type}"
        )
    raise ValueError("run_tower_anchor.py supports mode: api or local")


def configured_target_types(cfg: dict[str, Any]) -> set[str]:
    values = cfg.get("target_types", sorted(TARGET_TYPES))
    if isinstance(values, str):
        values = [values]
    target_types = set(values)
    unsupported = target_types - TARGET_TYPES
    if unsupported:
        raise ValueError(f"Unsupported target_types: {sorted(unsupported)}. Supported: {sorted(TARGET_TYPES)}")
    if not target_types:
        raise ValueError("target_types cannot be empty.")
    return target_types


def output_filename(cfg: dict[str, Any], rank: int) -> Path:
    if cfg["mode"] == "api":
        model_name = cfg["api_config"]["model_name"]
    else:
        model_name = Path(cfg["local_config"]["model_path"]).name
    base = Path(cfg["output_path"])
    return base.with_name(f"{base.stem}_{model_name}_rank{rank}{base.suffix}")


def cache_paths(cache_dir: Path, level: str, scene_id: int) -> tuple[Path, Path]:
    scene_dir = cache_dir / level / str(scene_id)
    return scene_dir / "anchors.json", scene_dir / "heights.json"


def get_or_build_reconstruction(
    backend: APIBackend,
    cache_dir: Path,
    img_dir: str,
    level: str,
    scene_id: int,
) -> dict[str, Any]:
    anchor_path, height_path = cache_paths(cache_dir, level, scene_id)
    if height_path.exists():
        return json.loads(height_path.read_text(encoding="utf-8"))

    anchor_path.parent.mkdir(parents=True, exist_ok=True)
    if anchor_path.exists():
        anchor_payload = json.loads(anchor_path.read_text(encoding="utf-8"))
        anchor_json = anchor_payload["anchor_json"]
    else:
        print(f"[anchor] {level}/{scene_id}", flush=True)
        top_image = image_path(img_dir, level, scene_id, "top")
        raw_anchor = backend.anchor(top_image)
        anchor_json = extract_json_object(raw_anchor)
        anchor_payload = {
            "level": level,
            "scene_id": scene_id,
            "anchor_json": anchor_json,
            "raw_response": raw_anchor,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        anchor_path.write_text(json.dumps(anchor_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"[height] {level}/{scene_id}", flush=True)
    images = [image_path(img_dir, level, scene_id, view) for view in ["front", "side", "top"]]
    raw_height = backend.heights(anchor_json, images)
    height_json = extract_json_object(raw_height)
    parsed = parse_json_lenient(height_json)
    height_list = normalize_height_list(parsed.get("height_list"))
    if not height_list:
        height_list = normalize_height_list([tower.get("height") for tower in parsed.get("towers", []) if isinstance(tower, dict)])
    total_objects = sum(height_list)
    payload = {
        "level": level,
        "scene_id": scene_id,
        "anchor_json": anchor_json,
        "height_json": height_json,
        "parsed_height": parsed,
        "height_list": height_list,
        "total_objects": total_objects,
        "raw_response": raw_height,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    height_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return payload


def prediction_for(q_type: str, reconstruction: dict[str, Any]) -> str:
    height_list = normalize_height_list(reconstruction.get("height_list"))
    if q_type == "tower_height_list":
        return json.dumps(height_list)
    if q_type == "all_view_count":
        return str(sum(height_list))
    raise ValueError(f"Unsupported q_type: {q_type}")


def is_correct(pred: str, gt: str, q_type: str) -> bool:
    if q_type == "tower_height_list":
        return normalize_height_list(pred) == normalize_height_list(gt)
    return pred.strip().lower() == gt.strip().lower()


def rebuild_summary(details: list[dict[str, Any]]) -> dict[str, Any]:
    stats = defaultdict(lambda: defaultdict(lambda: {"correct": 0, "total": 0}))
    for row in details:
        bucket = stats[row["level"]][row["type"]]
        bucket["total"] += 1
        if row["correct"]:
            bucket["correct"] += 1

    summary = {"overall": {"correct": 0, "total": 0, "accuracy": 0}, "levels": {}}
    for level in sorted(stats, key=lambda item: LEVEL_ORDER.get(item, 99)):
        level_correct = sum(value["correct"] for value in stats[level].values())
        level_total = sum(value["total"] for value in stats[level].values())
        summary["levels"][level] = {
            "level_accuracy": level_correct / level_total if level_total else 0,
            "type_breakdown": {
                q_type: {
                    "acc": value["correct"] / value["total"] if value["total"] else 0,
                    "count": f"{value['correct']}/{value['total']}",
                }
                for q_type, value in sorted(stats[level].items())
            },
        }
        summary["overall"]["correct"] += level_correct
        summary["overall"]["total"] += level_total
    if summary["overall"]["total"]:
        summary["overall"]["accuracy"] = summary["overall"]["correct"] / summary["overall"]["total"]
    return summary


def save_result(
    output: Path,
    cfg: dict[str, Any],
    details: list[dict[str, Any]],
    final: bool,
    target_types: set[str],
) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "config_used": {
            "mode": cfg["mode"],
            "method": "top_anchored_tower_reconstruction",
            "target_types": sorted(target_types),
            "is_final": final,
            "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        },
        "summary": rebuild_summary(details),
        "details": details,
    }
    output.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--rank", type=int, default=0)
    parser.add_argument("--world_size", type=int, default=1)
    parser.add_argument("--limit_scenes", type=int, default=0)
    args = parser.parse_args()

    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    target_types = configured_target_types(cfg)
    backend = build_backend(cfg)
    img_dir = (
        cfg.get("api_config", {}).get("local_img_dir")
        or cfg.get("local_config", {}).get("img_dir")
        or cfg.get("img_dir")
    )
    if not img_dir:
        raise ValueError("Set api_config.local_img_dir or img_dir.")

    all_data = load_dataset(cfg["qa_json"])
    per_rank = len(all_data) // args.world_size
    start = args.rank * per_rank
    end = len(all_data) if args.rank == args.world_size - 1 else (args.rank + 1) * per_rank
    rank_data = all_data[start:end]
    if args.limit_scenes:
        rank_data = rank_data[: args.limit_scenes]

    output = output_filename(cfg, args.rank)
    details: list[dict[str, Any]] = []
    completed = set()
    if cfg.get("resume", True) and output.exists():
        old = json.loads(output.read_text(encoding="utf-8"))
        details = old.get("details", [])
        completed = {(row["level"], row["scene_id"], row["type"], row["question"]) for row in details}
        print(f"[resume] {output} has {len(details)} completed QA", flush=True)

    cache_dir = Path(cfg.get("cache_dir", "local_runs/cache/top_anchored"))
    save_step = int(cfg.get("save_step", 1))
    print(f"[rank {args.rank}/{args.world_size}] scenes={len(rank_data)} output={output}", flush=True)

    for scene_idx, item in enumerate(rank_data, start=1):
        level = item["level_name"]
        scene_id = int(item["scene_id"])
        target_qas = [q for q in item.get("qa_pairs", []) if q["type"] in target_types]
        if not target_qas:
            continue
        print(f"[rank {args.rank}] scene {scene_idx}/{len(rank_data)} {level}/{scene_id}", flush=True)
        reconstruction: dict[str, Any] | None = None

        for q_item in target_qas:
            key = (level, scene_id, q_item["type"], q_item["question"])
            if key in completed:
                continue
            if reconstruction is None:
                try:
                    reconstruction = get_or_build_reconstruction(backend, cache_dir, img_dir, level, scene_id)
                except Exception as exc:
                    reconstruction = {"error": str(exc), "height_list": []}
            pred = prediction_for(q_item["type"], reconstruction)
            gt = str(q_item["answer"]).lower()
            correct = is_correct(pred, gt, q_item["type"])
            print(f"[rank {args.rank}]   {q_item['type']} pred={pred} gt={gt} correct={correct}", flush=True)
            details.append(
                {
                    "scene_id": scene_id,
                    "level": level,
                    "type": q_item["type"],
                    "question": q_item["question"],
                    "prediction": pred,
                    "gt": gt,
                    "correct": correct,
                    "raw_response": reconstruction.get("raw_response", ""),
                    "tower_anchor": reconstruction.get("anchor_json", ""),
                    "tower_reconstruction": reconstruction.get("height_json", ""),
                    "height_list": reconstruction.get("height_list", []),
                    "total_objects": reconstruction.get("total_objects", 0),
                }
            )

        if scene_idx % save_step == 0:
            save_result(output, cfg, details, final=False, target_types=target_types)
            print(f"[rank {args.rank}] checkpoint saved after scene {scene_idx}", flush=True)

    save_result(output, cfg, details, final=True, target_types=target_types)
    print(f"[rank {args.rank}] saved {output}", flush=True)


if __name__ == "__main__":
    main()
