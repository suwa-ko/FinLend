# FinLend

FinLend 是一套模拟借贷系统，包含 Web 借款端、管理端、FastAPI 后端和安卓借款端。支持从贷款试算、申请、审批、签约、模拟放款到还款结清的流程。

## 本地启动

在仓库根目录打开终端，启动后端。

```powershell
Set-Location 后端
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m scripts.seed
$env:FINLEND_SMS_MODE = 'demo'
python -m uvicorn app.main:app
```

从仓库根目录另开一个终端，启动前端。

```powershell
Set-Location 前端
npm ci
npm run dev
```

[借款端](http://127.0.0.1:5173/login)演示账号为 `stu001`，[管理端](http://127.0.0.1:5173/admin/login)演示账号为 `admin`，初始密码均为 `123456`。本地演示注册使用 `888888`。线上短信配置见[后端说明](后端/README.md#短信注册)。

## 项目结构

| 目录 | 内容 |
| --- | --- |
| [前端](前端/) | Vue 借款端与管理端、Mock API 和前端测试 |
| [后端](后端/) | FastAPI 服务、账务与短信注册、SQLite 模型和测试 |
| [数据库迁移](后端/alembic/) | Alembic 迁移历史 |
| [安卓端](安卓端/) | Android WebView、签名构建与应用内更新 |

后端通过 `python -m pytest` 验证，前端通过 `npm test` 和 `npm run check:guard` 验证。部署和联调方式见[后端](后端/README.md)、[前端](前端/README.md)与[安卓构建说明](安卓端/README.md)。
