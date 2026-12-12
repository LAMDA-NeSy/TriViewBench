import torch
from transformers import AutoModelForImageTextToText, AutoProcessor
from qwen_vl_utils import process_vision_info
from .base import BaseModel
from utils import build_prompt_text, extract_answer
import os

class Model(BaseModel):  # 统一命名为 Model 方便动态加载
    def __init__(self, cfg):
        super().__init__(cfg)
        print(f"Loading Local Model from: {cfg['model_path']}...")
        self.model = AutoModelForImageTextToText.from_pretrained(
            cfg['model_path'], 
            dtype=torch.bfloat16, 
            device_map="auto",
            trust_remote_code=True,
            attn_implementation="flash_attention_2"
        ).eval()
        self.processor = AutoProcessor.from_pretrained(
            cfg['model_path'], 
            use_fast=False,
            trust_remote_code=True
        )
        self.img_dir = cfg['img_dir']

    def infer(self, level_name, scene_id, q_item, views):
        prompt = build_prompt_text(q_item, views, mode="direct")
        content = []
        for v in views:
            path = os.path.abspath(os.path.join(self.img_dir, f"{level_name}", f"{scene_id}_{v}_camera.png"))
            if os.path.exists(path):
                content.append({"type": "image", "image": f"file://{path}"})
        if not content:
            print(f"Warning: No images found for {scene_id}")
            
        content.append({"type": "text", "text": prompt})
        
        messages = [{"role": "user", "content": content}]
        text = self.processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        image_inputs, video_inputs = process_vision_info(messages)
        inputs = self.processor(text=[text], images=image_inputs, videos=video_inputs, padding=True, return_tensors="pt").to(self.model.device)
        
        with torch.no_grad():
            generated_ids = self.model.generate(
                **inputs, 
                max_new_tokens=128,
                do_sample=False,
                num_beams=1
            )

        output_text = self.processor.batch_decode(
            [g[len(i):] for i, g in zip(inputs.input_ids, generated_ids)], 
            skip_special_tokens=True, 
            clean_up_tokenization_spaces=False
        )[0]
        return extract_answer(output_text), output_text