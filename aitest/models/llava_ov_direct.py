import torch
from transformers import LlavaOnevisionForConditionalGeneration, AutoProcessor
from PIL import Image
import os
from .base import BaseModel
from utils import build_prompt_text, extract_answer

class Model(BaseModel):
    def __init__(self, cfg):
        super().__init__(cfg)
        print(f"Loading LLaVA-OneVision Model from: {cfg['model_path']}...")
        
        self.model = LlavaOnevisionForConditionalGeneration.from_pretrained(
            cfg['model_path'],
            torch_dtype=torch.bfloat16,
            device_map="auto",
            attn_implementation="flash_attention_2"
        ).eval()
        
        self.processor = AutoProcessor.from_pretrained(cfg['model_path'])
        self.img_dir = cfg['img_dir']

    def infer(self, level_name, scene_id, q_item, views):
        prompt = build_prompt_text(q_item, views, mode="direct")
        
        content = []
        raw_images = []
        
        # 1. 准备图片数据
        for v in views:
            path = os.path.abspath(os.path.join(self.img_dir, f"{level_name}", f"{scene_id}_{v}_camera.png"))
            if os.path.exists(path):
                # LLaVA 需要直接传入 PIL 对象
                raw_images.append(Image.open(path).convert("RGB"))
                # 每一个图像对应一个 <image> 占位符
                content.append({"type": "image"})
        
        if not raw_images:
            print(f"Warning: No images found for {scene_id}")
            # 如果没图，至少保留文本部分
        
        # 2. 拼接文本
        content.append({"type": "text", "text": prompt})
        
        # 3. 使用 Chat Template
        messages = [{"role": "user", "content": content}]
        # LLaVA OneVision 必须指定 add_generation_prompt=True
        input_text = self.processor.apply_chat_template(messages, add_generation_prompt=True)
        
        # 4. 准备 Inputs
        # 注意：images 传入的是一个列表 [PIL1, PIL2, ...]
        inputs = self.processor(
            text=input_text, 
            images=raw_images, 
            return_tensors="pt"
        ).to(self.model.device, torch.bfloat16)

        # 5. 生成结果
        with torch.no_grad():
            generated_ids = self.model.generate(
                **inputs,
                max_new_tokens=128,
                do_sample=False,
                num_beams=1
            )

        # 6. 解码（只截取生成的部分）
        input_len = inputs.input_ids.shape[1]
        output_text = self.processor.decode(generated_ids[0][input_len:], skip_special_tokens=True)
        
        return extract_answer(output_text), output_text