import base64
import os
import time
from openai import OpenAI
from .base import BaseModel
from utils import build_prompt_text, extract_answer

class Model(BaseModel):
    def __init__(self, cfg):
        super().__init__(cfg)
        api_key = os.path.expandvars(str(cfg.get('api_key', '')))
        base_url = os.path.expandvars(str(cfg.get('base_url', ''))).strip()
        if not api_key or api_key == '${TRIVIEW_API_KEY}':
            raise ValueError("Missing API key. Set TRIVIEW_API_KEY or api_config.api_key.")
        if not base_url.startswith(('https://', 'http://')):
            raise ValueError("Set TRIVIEW_API_BASE_URL or api_config.base_url to an HTTP(S) endpoint.")
        self.timeout = float(cfg.get('timeout', 90.0))
        self.client = OpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=self.timeout
        )
        self.model_name = cfg['model_name']
        self.local_img_dir = os.path.expandvars(str(cfg.get('local_img_dir', '')))
        self.prompt_mode = cfg.get('prompt_mode', 'instruct_cot')
        self.max_tokens = int(cfg.get('max_tokens', 512))

    def encode_image(self, image_path):
        with open(image_path, "rb") as image_file:
            return base64.b64encode(image_file.read()).decode('utf-8')

    def infer(self, level_name, scene_id, q_item, views):
        prompt = build_prompt_text(q_item, views, self.prompt_mode)
        content = [{"type": "text", "text": prompt}]
        
        for v in views:
            img_path = os.path.abspath(os.path.join(self.local_img_dir, level_name, f"{scene_id}_{v}_camera.png"))
            if not os.path.exists(img_path):
                print(f"Error: Image not found at {img_path}")
                continue
            
            base64_image = self.encode_image(img_path)
            content.append({
                "type": "image_url",
                "image_url": {
                    "url": f"data:image/png;base64,{base64_image}",
                    "detail": "high"
                }
            })

        # 带有重试机制的请求
        max_retries = 3
        for attempt in range(max_retries):
            try:
                resp = self.client.chat.completions.create(
                    model=self.model_name,
                    messages=[{"role": "user", "content": content}],
                    temperature=0.0,
                    seed=42,
                    max_tokens=self.max_tokens,
                    top_p=1.0,  # 保持默认即可
                    presence_penalty=0.0,
                    frequency_penalty=0.0
                )
                raw = resp.choices[0].message.content or ""
                prompt_tokens = getattr(getattr(resp, "usage", None), "prompt_tokens", None)
                if prompt_tokens is not None:
                    print(f"Usage: {prompt_tokens} tokens", flush=True)
                return extract_answer(raw), raw
            except Exception as e:
                if attempt < max_retries - 1:
                    print(f"请求超时或出错，正在进行第 {attempt + 1} 次重试... 错误: {e}")
                    time.sleep(2)
                else:
                    print(f"已达到最大重试次数，场景 {scene_id} 失败。")
                    return "error", str(e)
