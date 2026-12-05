"""一键自检：把主要功能跑一遍，逐项打 OK / FAIL。

用法（两步）：

    1) 先启动服务（窗口 A）:
       python -m uvicorn app.main:app --reload

    2) 另开一个窗口（窗口 B）跑自检:
       python -m scripts.self_check

它会依次检查：服务存活、三个账号登录、当前用户、产品列表、资料、实名状态、
信用分、未读消息、管理端权限（含 403 拦截）、黑名单状态。

【只读设计】这个脚本不会修改你的演示数据：
    不注册、不注销、不拉黑、不发消息、不标记已读。
    唯一副作用是每登录一次会新增一条 refresh_tokens 记录（这是正常的）。

【为什么用 ASCII 的 OK / FAIL 而不是 ✅ / ❌】
    Windows 中文控制台的编码是 GBK，打不出 ✅ 这种符号，会直接抛 UnicodeEncodeError。
    这种细节在中文 Windows 上很容易踩，所以这里刻意全用 ASCII。
"""

import sys

import httpx

BASE_URL = "http://127.0.0.1:8000"

# 演示账号（和 scripts/seed.py 保持一致）
ADMIN = ("admin", "123456")
BORROWER = ("stu001", "123456")
BLOCKED = ("stu005", "123456")

results: list[tuple[str, bool, str]] = []


def check(name: str):
    """装饰器：把一个函数当成一条检查项来跑。"""

    def wrapper(func):
        try:
            detail = func()
            print(f"  OK    {name:<34} {detail or ''}")
            results.append((name, True, detail or ""))
        except AssertionError as exc:
            print(f"  FAIL  {name:<34} {exc}")
            results.append((name, False, str(exc)))
        except Exception as exc:  # noqa: BLE001
            print(f"  FAIL  {name:<34} {type(exc).__name__}: {exc}")
            results.append((name, False, f"{type(exc).__name__}: {exc}"))
        return func

    return wrapper


def login(client: httpx.Client, username: str, password: str) -> dict:
    response = client.post(
        "/api/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200, f"登录失败 {response.status_code} {response.text[:120]}"
    return response.json()


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def main() -> int:
    print("=" * 66)
    print("模拟借贷平台 后端自检（只读取数据，不改动演示数据）")
    print(f"目标地址：{BASE_URL}")
    print("=" * 66)
    print("")

    client = httpx.Client(base_url=BASE_URL, timeout=10)

    # ---------- 存登录结果，后面复用 ----------
    sessions: dict[str, dict] = {}

    def get_session(key: str, account: tuple[str, str]) -> dict:
        if key not in sessions:
            sessions[key] = login(client, *account)
        return sessions[key]

    # ---------- 检查项 ----------

    @check("服务存活")
    def _health():
        response = client.get("/health")
        assert response.status_code == 200, f"状态码 {response.status_code}"
        assert response.json().get("status") == "ok", "返回内容不对"
        return "GET /health"
    _health()

    @check("数据库连通")
    def _db():
        response = client.get("/health/db")
        assert response.status_code == 200, f"状态码 {response.status_code}"
        return "GET /health/db"
    _db()

    @check("管理员登录")
    def _admin_login():
        data = get_session("admin", ADMIN)
        assert data["user"]["role"] == "admin", f"角色是 {data['user']['role']}"
        return f"{ADMIN[0]} -> admin"
    _admin_login()

    @check("借款人登录")
    def _borrower_login():
        data = get_session("borrower", BORROWER)
        assert data["user"]["role"] == "borrower", "角色不是借款人"
        return f"{BORROWER[0]} -> borrower"
    _borrower_login()

    @check("令牌可用（/auth/me）")
    def _me():
        token = get_session("borrower", BORROWER)["access_token"]
        response = client.get("/api/auth/me", headers=auth(token))
        assert response.status_code == 200, f"状态码 {response.status_code}"
        assert response.json()["username"] == BORROWER[0], "认错人了"
        return f"识别为 {response.json()['username']}"
    _me()

    @check("无令牌被拒（401）")
    def _no_token():
        response = client.get("/api/auth/me")
        assert response.status_code == 401, f"状态码 {response.status_code}，应为 401"
        return "未带令牌 -> 401"
    _no_token()

    @check("产品列表")
    def _products():
        response = client.get("/api/loan-products")
        assert response.status_code == 200, f"状态码 {response.status_code}"
        items = response.json()
        assert len(items) >= 1, "一个产品都没有，先跑 python -m scripts.seed"
        names = "、".join(p["name"] for p in items[:3])
        return f"{len(items)} 个（{names}{'…' if len(items) > 3 else ''}）"
    _products()

    @check("我的资料")
    def _profile():
        token = get_session("borrower", BORROWER)["access_token"]
        response = client.get("/api/users/me/profile", headers=auth(token))
        assert response.status_code == 200, f"状态码 {response.status_code}"
        body = response.json()
        return f"{body['nickname']} / {body['verify_status']}"
    _profile()

    @check("模拟实名状态")
    def _verified():
        token = get_session("borrower", BORROWER)["access_token"]
        body = client.get("/api/users/me/profile", headers=auth(token)).json()
        assert body["verify_status"] == "verified", f"状态是 {body['verify_status']}"
        assert body["id_card_masked"], "没有掩码"
        return f"已实名，证件号 {body['id_card_masked']}"
    _verified()

    @check("模拟信用分")
    def _credit():
        token = get_session("borrower", BORROWER)["access_token"]
        response = client.get("/api/users/me/credit-score", headers=auth(token))
        assert response.status_code == 200, f"状态码 {response.status_code}"
        body = response.json()
        assert 300 <= body["score"] <= 850, f"分数越界 {body['score']}"
        assert body["breakdown"], "没有算分明细"
        return f"{body['score']} 分 / {body['level_label']}（明细 {len(body['breakdown'])} 项）"
    _credit()

    @check("未读消息数")
    def _unread():
        token = get_session("borrower", BORROWER)["access_token"]
        response = client.get("/api/messages/unread-count", headers=auth(token))
        assert response.status_code == 200, f"状态码 {response.status_code}"
        return f"{response.json()['unread']} 条未读"
    _unread()

    @check("管理端放行（admin）")
    def _admin_ok():
        token = get_session("admin", ADMIN)["access_token"]
        response = client.get("/api/admin/ping", headers=auth(token))
        assert response.status_code == 200, f"状态码 {response.status_code}"
        return response.json()["message"]
    _admin_ok()

    @check("管理端拦截（借款人 403）")
    def _admin_blocked():
        token = get_session("borrower", BORROWER)["access_token"]
        response = client.get("/api/admin/ping", headers=auth(token))
        assert response.status_code == 403, f"状态码 {response.status_code}，应为 403"
        return "借款人 -> 403"
    _admin_blocked()

    @check("黑名单状态")
    def _blacklist():
        """这里【不做】「必须是拉黑状态」的硬性断言。

        因为演示时可能会把 stu005 解除黑名单——那是合法的业务操作，
        自检不该因此判失败。只在它确实被拉黑时，顺便验证原因字段有没有返回。
        """
        token = get_session("blocked", BLOCKED)["access_token"]
        response = client.get("/api/users/me/blacklist-status", headers=auth(token))
        assert response.status_code == 200, f"状态码 {response.status_code}"
        body = response.json()
        if body["is_blacklisted"]:
            assert body["reason"], "被拉黑了但没有返回原因"
            return f"{BLOCKED[0]} 已被拉黑：{body['reason']}"
        return f"{BLOCKED[0]} 当前未拉黑（演示中被解除，跳过）"
    _blacklist()

    @check("黑名单与信用分联动")
    def _blocked_score():
        """同样不硬性要求 300 分：只有当前确实在黑名单里时才校验压分规则。"""
        token = get_session("blocked", BLOCKED)["access_token"]
        status = client.get("/api/users/me/blacklist-status", headers=auth(token)).json()
        body = client.get("/api/users/me/credit-score", headers=auth(token)).json()

        if not status["is_blacklisted"]:
            return f"未拉黑，当前 {body['score']} 分（跳过 300 分校验）"

        assert body["score"] == 300, f"分数是 {body['score']}，在黑名单里应为 300"
        assert body["level"] == "poor", f"等级是 {body['level']}"
        return "300 分 / 较差（一票否决生效）"
    _blocked_score()

    client.close()

    # ---------- 汇总 ----------
    passed = sum(1 for _, ok, _ in results if ok)
    failed = len(results) - passed

    print("")
    print("=" * 66)
    print(f"结果：{passed} 项通过 / {failed} 项失败（共 {len(results)} 项）")
    print("=" * 66)

    if failed:
        print("")
        print("失败的项目：")
        for name, ok, detail in results:
            if not ok:
                print(f"  - {name}: {detail}")
        print("")
        print("常见原因：")
        print("  1. 脚本是新加的，但服务还是旧的 -> 重启 uvicorn")
        print("  2. 库里没有演示数据 -> python -m scripts.seed")
        print("  3. 演示数据被改动过（改了密码、删了数据）-> python -m scripts.seed 补齐")
        return 1

    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except httpx.ConnectError:
        print("")
        print(f"连不上 {BASE_URL}")
        print("请先启动服务：python -m uvicorn app.main:app --reload")
        sys.exit(1)
