import re

def build_prompt_text(q_item, views, mode="direct"):
    """
    views: 当前传入给模型的视图列表，例如 ["front", "side", "top"] 或 ["front"]
    mode: 
      - "direct": 直接输出答案（你现在的模式）
      - "instruct_cot": 强引导非推理模型进行 CoT
      - "thinking": 适配原生推理模型 (如 Qwen3-Thinking)
    """
    question = q_item["question"]
    q_type = q_item["type"]
    
    # 1. 场景整体总述 (Scene General Description)
    # 告知模型物理世界的规则，减少幻觉
    scene_context = (
        "Context: You are analyzing a 3D scene with geometric objects (cubes, spheres, cylinders) "
        "placed on a ground plane or stacked into towers. Objects come in two sizes (large, small) "
        "and various colors (blue, green, red, yellow, purple, brown, gray, cyan). "
    )

    # 2. 视角说明 (View Context)
    if len(views) == 1:
        view_desc = f"You are provided with ONLY ONE image: the {views[0]} view of the scene."
    else:
        # 严格定义三视图的顺序，防止模型搞混
        view_desc = (
            f"You are provided with {len(views)} images in order: "
            f"1. Front View, 2. Side View, 3. Top View. "
            "You must integrate information from all views to reason about the 3D layout."
        )

    # 3. 任务特定引导 (Task-Specific Guidance) & 定义
    guidance = ""
    
    # --- 1. 全局计数 (all_view_count) ---
    if q_type == "all_view_count":
        # 简化引导，强调“去重”和“独立个体”，不预设遮挡，只要求综合判断
        guidance = "Task: Identify and count all distinct physical objects present in the 3D scene by integrating information from all provided views."

    # --- 2. 单视角可见计数 (view_count) ---
    elif "_view_count" in q_type:
        # 增加对 VISIBLE 的精准定义：即在当前图像中至少有一个像素未被遮挡
        guidance = (
            f"Task: Count only the objects VISIBLE in this {views[0]} view. "
            f"An object is 'visible' if it has pixels > 0 shown in this specific image. "
            f"Do not count objects that are completely occluded from this perspective."
        )
    
    # --- 3. 隐藏物体计数 (hidden_count) ---
    elif "hidden_count" in q_type:
        view_name = q_type.split('_')[0]
        # 强调“存在但不可见”的补集逻辑
        guidance = (
            f"Task: Count objects that exist in the scene but are COMPLETELY HIDDEN (0 pixels visible) "
            f"in the {view_name} view. Use other views to confirm their existence."
        )

    # --- 4. 遮挡指代 (occluded_ref) ---
    elif "occluded_ref" in q_type:
        # 1. 明确遮挡逻辑 2. 限制输出内容 3. 提供属性候选池
        guidance = (
            "Task: Identify the target object partially or mostly hidden behind another 'blocker' object. "
            "Based on the question, output ONLY the specific attribute requested (e.g., its color or shape). "
            "Possible colors: [blue, green, red, yellow, purple, brown, gray, cyan]. "
            "Possible shapes: [cube, sphere, cylinder]."
        )

    # --- 5. 空间关系 (spatial_relation) ---
    elif "spatial_relation" in q_type:
        # 统一左/右、前/后、上/下的定义标准
        spatial_definition = (
            "Spatial Definition:\n"
            "- Left/Right (X-axis): Relative to the front camera view. 'Left' means a larger X value, 'Right' means a smaller X value.\n"
            "- In front of/Behind (Y-axis/Depth): 'In front of' means closer to the front camera (larger Y value), 'Behind' means further away (smaller Y value).\n"
            "- Above/Below (Z-axis): 'Above' means a higher vertical position (larger Z value), 'Below' means a lower position closer to the ground (smaller Z value)."
        )
        if "_x" in q_type:
            choice = "Choice: 'left' or 'right'"
        elif "_y" in q_type:
            choice = "Choice: 'in front of' or 'behind'"
        elif "_z" in q_type:
            choice = "Choice: 'above' or 'below'"
        guidance = f"Task: Compare the relative positions of two unique objects in 3D space. {spatial_definition}\n{choice}."

    # --- 6. 塔高度 (tower_height_max) ---
    elif "tower_height_max" in q_type:
        # 强调是“物体数量”而非物理高度，明确“塔”是垂直堆叠的集合
        guidance = (
            "Task: Identify all vertical stacks (towers). Find the stack containing the GREATEST NUMBER of objects "
            "and state that maximum count. A stack is defined as objects placed directly on top of one another."
        )

    # --- 7. 塔列表 (tower_height_list) ---
    elif "tower_height_list" in q_type:
        # 强调识别出每一个独立的塔
        guidance = (
            "Task: Identify all vertical stacks (towers) in the scene. Count how many objects "
            "are in each individual tower. Output the counts as a list of integers. "
            "An object on the ground that has nothing on top of it is considered a tower of height 1."
        )
    # --- 8. 塔个数 (top_tower_count) ---
    elif "top_tower_count" in q_type:
        # 强调“底座”的概念
        guidance = (
            "Task: Count the total number of vertical stacks (towers) in the scene. "
            "Each stack is counted as one 'tower' regardless of its height. "
            "An object on the ground that has nothing on top of it is considered a tower of height 1."
        )

    # 4. 根据模式动态生成结尾约束
    if mode == "direct":
        constraint = (
            "Constraint: Directly output the answer inside <answer> tags. No reasoning. "
            "Example: <answer>3</answer> or <answer>behind</answer>."
        )
    
    elif mode == "instruct_cot":
        constraint = (
            "Constraint: Please think step-by-step to analyze the spatial layout and occlusions. "
            "Verify your reasoning across all provided views before concluding. "
            "Structure your response as:\n"
            "Thinking: [Analyze the objects and their relative positions...]\n"
            "Final Answer: <answer>your_final_answer</answer> (e.g., <answer>3</answer> or <answer>behind</answer>)"
        )

    elif mode == "thinking":
        constraint = (
            "Please reason deeply about this 3D spatial task. "
            "Carefully check each camera view to resolve occlusions or ambiguities. "
            "Finally, provide your answer strictly inside <answer> tags.\n\n"
            "Example: After your deep reasoning, ensure the final answer is formatted as: "
            "The final answer is <answer>3</answer> or <answer>behind</answer>."
        )
        
    else:
        raise ValueError(f"Unknown mode: {mode}")

    # 5. 组合最终 Prompt
    full_prompt = (
        f"{scene_context}\n\n"
        f"{view_desc}\n\n"
        f"{guidance}\n\n"
        f"Question: {question}\n\n"
        f"{constraint}"
    )
    
    return full_prompt



def extract_answer(text):
    """
    增强版提取：
    1. 优先寻找最后一对 <answer> 标签（防止思考过程中出现样板标签）
    2. 如果找不到标签，尝试找 Final Answer 关键字
    """
    # 寻找最后一组 <answer> 标签
    all_matches = re.findall(r"<answer>(.*?)</answer>", text, re.IGNORECASE | re.DOTALL)
    if all_matches:
        # 取最后一个匹配项，因为模型有时会在思考里复述例子，最后才是真答案
        ans = all_matches[-1].strip().lower()
        # 去掉末尾的句号
        return ans.rstrip('.')
    
    # 兜底：如果没标签但有 Final Answer:
    if "final answer:" in text.lower():
        ans = text.lower().split("final answer:")[-1].strip()
        return ans.rstrip('.')

    return text.strip().lower()
