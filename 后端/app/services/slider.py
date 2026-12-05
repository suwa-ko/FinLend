"""Local, single-use puzzle challenges for requesting a registration SMS."""

from base64 import b64encode
from collections import deque
from io import BytesIO
from random import Random
from secrets import randbits, randbelow, token_urlsafe
from threading import Lock
from time import monotonic
from typing import NamedTuple

from fastapi import HTTPException
from PIL import Image, ImageDraw

WIDTH = 320
HEIGHT = 144
PIECE = 48
LIFETIME = 120
TOLERANCE = 5


class Challenge(NamedTuple):
    phone: str
    x: int
    expires_at: float


_pending: dict[str, Challenge] = {}
_issued: deque[tuple[float, str]] = deque()
_lock = Lock()


def _png(image: Image.Image) -> str:
    with BytesIO() as output:
        image.save(output, "PNG")
        return "data:image/png;base64," + b64encode(output.getvalue()).decode("ascii")


def _render(x: int, y: int) -> tuple[str, str]:
    random = Random(randbits(64))
    colors = ("#12357d", "#426ac3", "#4b91d4", "#43b3b2", "#92cbe0", "#f6c868", "#e78c68")
    background = Image.new("RGB", (WIDTH, HEIGHT), "#173668")
    draw = ImageDraw.Draw(background, "RGBA")
    for _ in range(28):
        left = random.randrange(-60, WIDTH)
        top = random.randrange(-48, HEIGHT)
        size = random.randrange(28, 120)
        draw.ellipse((left, top, left + size, top + size), fill=random.choice(colors) + "bd")
    for _ in range(14):
        left = random.randrange(-50, WIDTH)
        top = random.randrange(HEIGHT)
        draw.line((left, top, left + 62, top - 32), fill="#ffffff90", width=random.randrange(1, 5))

    mask = Image.new("L", (PIECE, PIECE))
    shape = ImageDraw.Draw(mask)
    shape.rectangle((4, 12, 41, 43), fill=255)
    shape.ellipse((14, 3, 31, 21), fill=255)
    shape.ellipse((34, 20, 48, 34), fill=0)
    crop = background.crop((x, y, x + PIECE, y + PIECE))
    piece = crop.convert("RGBA")
    piece.putalpha(mask)
    shade = Image.blend(crop, Image.new("RGB", crop.size, "#091631"), 0.7)
    background.paste(shade, (x, y), mask)
    return _png(background), _png(piece)


def issue(phone: str, ip: str) -> dict:
    with _lock:
        now = monotonic()
        while _issued and _issued[0][0] <= now - 60:
            _issued.popleft()
        if len(_issued) >= 120 or sum(source == ip for _, source in _issued) >= 12:
            raise HTTPException(429, "滑块验证请求过于频繁，请稍后再试")
        _issued.append((now, ip))
        for key in [key for key, value in _pending.items() if value.expires_at <= now]:
            del _pending[key]
        challenge_id = token_urlsafe(24)
        x = 64 + randbelow(WIDTH - PIECE - 75)
        _pending[challenge_id] = Challenge(phone, x, now + LIFETIME)

    y = 14 + randbelow(HEIGHT - PIECE - 28)
    background, piece = _render(x, y)
    return {
        "id": challenge_id,
        "background": background,
        "piece": piece,
        "width": WIDTH,
        "height": HEIGHT,
        "piece_size": PIECE,
        "top": y,
    }


def consume(phone: str, challenge_id: str, offset: int):
    with _lock:
        challenge = _pending.pop(challenge_id, None)
    if (
        challenge is None or challenge.phone != phone or challenge.expires_at <= monotonic()
        or abs(challenge.x - offset) > TOLERANCE
    ):
        raise HTTPException(422, "拼图未对齐或已失效，请换一张重试")
