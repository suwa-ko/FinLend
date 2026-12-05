"""图片上传的测试。

要验证的：
1. 真 PNG 能传上去，返回 /static/xxx.png 这样的 URL
2. 那个 URL 真的能访问到图片内容（前端放 <img src> 就能显示）
3. 假图片（文本改后缀）被拒绝 -> 400
4. 超过 2MB 被拒绝 -> 413
5. 没登录不能传 -> 401
6. 传完之后资料里的 avatar_url 更新了

注意：这些测试会真的往 uploads/ 里写文件，
所以用 clean_uploads 这个 fixture 在测试结束后把新增的文件删掉，不弄脏目录。
"""

import pytest

from app.core.config import MAX_AVATAR_BYTES, UPLOAD_DIR

PASSWORD = "123456"

# 一张真实的 1x1 像素 PNG 图片的字节（够小，但文件头是真的）
PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c6360000002000154a24f6d0000000049454e44ae426082"
)


def _register(client, username="alice"):
    response = client.post(
        "/api/auth/register",
        json={"username": username, "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _login(client, username="alice"):
    response = client.post(
        "/api/auth/login",
        json={"username": username, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def clean_uploads():
    """测试结束后删掉本次新增的图片文件，保持 uploads/ 干净。"""
    before = set(UPLOAD_DIR.glob("*")) if UPLOAD_DIR.exists() else set()
    yield
    after = set(UPLOAD_DIR.glob("*")) if UPLOAD_DIR.exists() else set()
    for path in after - before:
        path.unlink()


def test_upload_requires_login(client):
    response = client.post(
        "/api/users/me/avatar",
        files={"file": ("a.png", PNG_1PX, "image/png")},
    )
    assert response.status_code == 401


def test_upload_png_success(client, clean_uploads):
    _register(client)
    token = _login(client)

    response = client.post(
        "/api/users/me/avatar",
        files={"file": ("avatar.png", PNG_1PX, "image/png")},
        headers=_h(token),
    )
    assert response.status_code == 200

    avatar_url = response.json()["avatar_url"]
    assert avatar_url.startswith("/static/")
    assert avatar_url.endswith(".png")
    # 文件名是随机串，不是我们上传时的 avatar.png
    assert "avatar" not in avatar_url


def test_uploaded_image_can_be_opened(client, clean_uploads):
    """返回的 URL 真的能访问到图片（前端 <img src> 就靠这个）。"""
    _register(client)
    token = _login(client)

    avatar_url = client.post(
        "/api/users/me/avatar",
        files={"file": ("a.png", PNG_1PX, "image/png")},
        headers=_h(token),
    ).json()["avatar_url"]

    response = client.get(avatar_url)
    assert response.status_code == 200
    assert response.content == PNG_1PX


def test_fake_image_rejected(client, clean_uploads):
    """把一个文本文件改名成 .png 传上来 -> 400。

    证明我们看的是文件头，不是后缀名。
    """
    _register(client)
    token = _login(client)

    response = client.post(
        "/api/users/me/avatar",
        files={"file": ("fake.png", b"this is not an image at all", "image/png")},
        headers=_h(token),
    )
    assert response.status_code == 400
    assert "不是一张" in response.json()["detail"]


def test_too_large_image_rejected(client, clean_uploads):
    """超过 2MB -> 413。"""
    _register(client)
    token = _login(client)

    big = PNG_1PX + b"\x00" * (MAX_AVATAR_BYTES + 1)
    response = client.post(
        "/api/users/me/avatar",
        files={"file": ("big.png", big, "image/png")},
        headers=_h(token),
    )
    assert response.status_code == 413


def test_avatar_url_saved_in_profile(client, clean_uploads):
    """传完之后，资料接口里能看到 avatar_url。"""
    _register(client)
    token = _login(client)

    avatar_url = client.post(
        "/api/users/me/avatar",
        files={"file": ("a.png", PNG_1PX, "image/png")},
        headers=_h(token),
    ).json()["avatar_url"]

    profile = client.get("/api/users/me/profile", headers=_h(token)).json()
    assert profile["avatar_url"] == avatar_url
