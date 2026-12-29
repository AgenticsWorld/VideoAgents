"""RunningHub Kling 4.5 Preview 多图参考，接口 2136110560203849730。"""
import re

ENDPOINT = "kling-v4.5-preview/reference-to-video"
MAX_IMAGES = 9
MIN_SECONDS, MAX_SECONDS = 3, 45


def is_reference(model: str) -> bool:
    """只匹配 RH 多图参考端点，避免将首尾帧或文生视频当作多图参考。"""
    mid = (model or "").strip().lower().strip("/")
    return mid.removeprefix("openapi/v2/") == ENDPOINT


def rh_prompt(prompt: str, count: int) -> str:
    """提交前转换项目素材锚点，保护冻结台词，检查每张图均有对应引用。"""
    if not 1 <= count <= MAX_IMAGES:
        raise RuntimeError(f"RH Kling 4.5 多图参考需要 1–{MAX_IMAGES} 张图片，收到 {count} 张")
    seen = set()

    def replace(match):
        if match[1] is not None:
            return f'“{match[1]}”'
        n = int(match[2] or match[3])
        if not 1 <= n <= count:
            raise RuntimeError(f"RH Kling 4.5 引用了 @image_{n}，本次只传入 {count} 张参考图")
        seen.add(n)
        return f"@image_{n}"

    text = re.sub(r'[“"]?\{([^{}\n]+)\}[”"]?|\[image\s*(\d+)\]|@image[_ ]*(\d+)',
                  replace, prompt or "", flags=re.I)
    missing = [f"@image_{n}" for n in range(1, count + 1) if n not in seen]
    if missing:
        raise RuntimeError("RH Kling 4.5 提示词须逐张引用参考图，缺少 " + "、".join(missing))
    return text
