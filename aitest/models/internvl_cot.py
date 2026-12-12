import torch
import os
import torchvision.transforms as T
from PIL import Image
from torchvision.transforms.functional import InterpolationMode
from transformers import AutoModel, AutoTokenizer
from .base import BaseModel
from utils import build_prompt_text, extract_answer

class Model(BaseModel):
    def __init__(self, cfg):
        super().__init__(cfg)
        path = cfg['model_path']
        print(f"🚀 [InternVL Env] Loading InternVL from: {path}")
        
        self.model = AutoModel.from_pretrained(
            path, torch_dtype=torch.bfloat16, low_cpu_mem_usage=True,
            trust_remote_code=True, device_map="auto", attn_implementation="flash_attention_2").eval()
            
        self.tokenizer = AutoTokenizer.from_pretrained(
            path, trust_remote_code=True, use_fast=False)

        
        self.img_size = 448
        self.img_dir = cfg['img_dir']
        self.transform = self.build_transform(input_size=self.img_size)

    def build_transform(self, input_size):
        MEAN, STD = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)
        return T.Compose([
            T.Lambda(lambda img: img.convert('RGB') if img.mode != 'RGB' else img),
            T.Resize((input_size, input_size), interpolation=InterpolationMode.BICUBIC),
            T.ToTensor(),
            T.Normalize(mean=MEAN, std=STD)
        ])

    def find_closest_aspect_ratio(self, aspect_ratio, target_ratios, width, height, image_size):
        best_ratio_diff = float('inf')
        best_ratio = (1, 1)
        area = width * height
        for ratio in target_ratios:
            target_aspect_ratio = ratio[0] / ratio[1]
            ratio_diff = abs(aspect_ratio - target_aspect_ratio)
            if ratio_diff < best_ratio_diff:
                best_ratio_diff = ratio_diff
                best_ratio = ratio
            elif ratio_diff == best_ratio_diff:
                if area > 0.5 * image_size * image_size * ratio[0] * ratio[1]:
                    best_ratio = ratio
        return best_ratio

    def dynamic_preprocess(self, image, min_num=1, max_num=12, image_size=448, use_thumbnail=False):
        orig_width, orig_height = image.size
        aspect_ratio = orig_width / orig_height

        # calculate the existing image aspect ratio
        target_ratios = set(
            (i, j) for n in range(min_num, max_num + 1) for i in range(1, n + 1) for j in range(1, n + 1) if
            i * j <= max_num and i * j >= min_num)
        target_ratios = sorted(target_ratios, key=lambda x: x[0] * x[1])

        # find the closest aspect ratio to the target
        target_aspect_ratio = self.find_closest_aspect_ratio(
            aspect_ratio, target_ratios, orig_width, orig_height, image_size)

        # calculate the target width and height
        target_width = image_size * target_aspect_ratio[0]
        target_height = image_size * target_aspect_ratio[1]
        blocks = target_aspect_ratio[0] * target_aspect_ratio[1]

        # resize the image
        resized_img = image.resize((target_width, target_height))
        processed_images = []
        for i in range(blocks):
            box = (
                (i % (target_width // image_size)) * image_size,
                (i // (target_width // image_size)) * image_size,
                ((i % (target_width // image_size)) + 1) * image_size,
                ((i // (target_width // image_size)) + 1) * image_size
            )
            # split the image
            split_img = resized_img.crop(box)
            processed_images.append(split_img)
        assert len(processed_images) == blocks
        if use_thumbnail and len(processed_images) != 1:
            thumbnail_img = image.resize((image_size, image_size))
            processed_images.append(thumbnail_img)
        return processed_images

    def load_image_stack(self, image_path):
        image = Image.open(image_path).convert('RGB')
        tiles = self.dynamic_preprocess(image, image_size=self.img_size, use_thumbnail=True, max_num=12)
        pixel_values = torch.stack([self.transform(tile) for tile in tiles])
        return pixel_values

    def infer(self, level_name, scene_id, q_item, views):
        device = next(self.model.parameters()).device
        all_pixel_values, num_patches_list, image_prefix = [], [], ""

        for i, v in enumerate(views):
            path = os.path.join(self.img_dir, level_name, f"{scene_id}_{v}_camera.png")
            p_vals = self.load_image_stack(path).to(torch.bfloat16).to(device)
            all_pixel_values.append(p_vals)
            num_patches_list.append(p_vals.size(0))
            image_prefix += f"Image-{i+1}: <image>\n"

        combined_pixel_values = torch.cat(all_pixel_values, dim=0)
        raw_question = build_prompt_text(q_item, views, mode="instruct_cot")
        full_prompt = f"{image_prefix}{raw_question}"
        generation_config = dict(max_new_tokens=1024, do_sample=False)
        
        with torch.no_grad():
            response = self.model.chat(
                self.tokenizer, combined_pixel_values, full_prompt, 
                generation_config, num_patches_list=num_patches_list, history=None
            )
        return extract_answer(response), response
