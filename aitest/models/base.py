class BaseModel:
    def __init__(self, cfg):
        self.cfg = cfg
    
    def infer(self, level_name, scene_id, q_item, views):
        """
        子类必须实现此方法
        返回: (str: 提取后的答案, str: 原始回答内容)
        """
        raise NotImplementedError