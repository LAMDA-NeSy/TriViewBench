import importlib

def get_model_engine(mode, cfg):
    if mode == 'api':
        # 加载 API 类
        module = importlib.import_module(".openai_api", package="models")
        return module.Model(cfg)
    else:
        # 根据 model_type 动态加载对应的 py 文件
        model_type = cfg.get('model_type')
        try:
            module = importlib.import_module(f".{model_type}", package="models")
            return module.Model(cfg)
        except ImportError:
            raise ValueError(f"找不到模型插件: models/{model_type}.py")
