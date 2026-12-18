"""HappyWan Standard / Prime — RunningHub OpenAPI api-545792530, api-545792531."""
import re

MAX_SECONDS = 45
MAX_IMAGES = 50
MAX_VIDEOS = 10
MAX_AUDIOS = 10
MAX_REF_SECONDS = 45  # 音频、视频各自合计


def is_happywan(model: str) -> bool:
    """RH 的 alibaba/happywan-{standard,prime}/… 以及模型显示名。"""
    return bool(re.search(r"(?<![a-z0-9])happy[-_ .]?wan(?![a-z0-9])", model or "", re.I))


def rh_prompt(prompt: str) -> str:
    """只在提交副本上把团队素材锚点换成 RH 各模态独立编号，保留对白原文。"""
    labels = {"image": "图", "video": "视频", "audio": "音频"}

    def replace(match):
        if match[1] is not None:
            return f'“{match[1]}”'
        return labels[match[2].lower()] + match[3]

    return re.sub(r'[“"]?\{([^{}\n]+)\}[”"]?|\[(image|video|audio)\s*(\d+)\]', replace, prompt, flags=re.I)
