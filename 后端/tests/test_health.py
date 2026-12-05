"""第 1 个测试：健康检查。

pytest 的两条规矩（记住这两条就不会写错）：
1. 文件名要以 test_ 开头，pytest 才会去找它。
2. 函数名也要以 test_ 开头，pytest 才会执行它。
不带 test_ 前缀的函数会被直接忽略，不会报错，也不会有提示，很容易漏。
"""

from fastapi.testclient import TestClient

from app.main import app

# TestClient 会直接调用 app，不用真的启动服务器，所以测试跑得很快
client = TestClient(app)


def test_health_ok():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_health_db_ok():
    response = client.get("/health/db")
    assert response.status_code == 200
    assert response.json()["db"] == "ok"
