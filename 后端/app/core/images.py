"""图片文件的小工具：判断「是不是真图片」、用什么随机名存盘。

为什么不能只看后缀名：
    把 virus.exe 改名成 photo.png，后缀就成了 png，但它当然不是图片。
    所以要看文件开头的几个「魔数字节」（magic bytes）——这是文件格式的指纹，
    改后缀改不掉它。

注意：这是课程 demo 级别的校验，只看文件头，不真正解码图片内容。
要做到工业级，得用 Pillow 真正打开一次（Image.open），
但那要多装一个依赖，课程演示没必要。
"""

import uuid
from pathlib import Path

# 两种最常见格式开头的「指纹」
JPEG_MAGIC = b"\xff\xd8\xff"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def detect_image_type(data: bytes) -> str | None:
    """根据文件头判断图片类型，认不出来返回 None。

    返回 "jpg" / "png" / "webp"，或者 None（不是这三种图片）。
    """
    if data.startswith(JPEG_MAGIC):
        return "jpg"
    if data.startswith(PNG_MAGIC):
        return "png"
    # WEBP 的指纹比较特殊：前 4 个字节是 RIFF，第 8~11 个字节是 WEBP
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def save_image(data: bytes, ext: str, upload_dir: Path) -> str:
    """把图片存到 uploads/ 下面，返回前端可以直接访问的 URL 路径。

    文件名用随机串（uuid），不是用户的原始文件名，好处有三个：
    1. 两个人同时传同名的 a.png，也不会互相覆盖
    2. 别人猜不到文件路径，无法挨个试出你上传目录里的东西
    3. 原始文件名里如果有奇怪字符（比如 ../），也不会影响磁盘路径
    """
    upload_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}.{ext}"
    (upload_dir / filename).write_bytes(data)
    return f"/static/{filename}"
