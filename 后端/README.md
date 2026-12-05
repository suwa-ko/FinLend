# 模拟借贷平台（高校课程设计 Demo）

> **免责声明**：本项目仅用于高校课程设计教学演示，所有数据均为模拟生成。
> 不涉及真实支付、真实征信、真实身份证或银行卡信息，也不做任何真实资金划转。

## 技术栈

FastAPI + SQLAlchemy 2.0 + Alembic + SQLite + JWT + pytest（单体应用，不用 Docker / Redis）

## 目录结构

```
loan_platform/
├── app/
│   ├── main.py              程序入口，uvicorn 启动的就是它
│   ├── api/                 每个模块一个文件，接口都写在这里
│   │   └── health.py        健康检查（自检用）
│   ├── core/
│   │   ├── config.py        所有配置：数据库地址、JWT 密钥、令牌有效期…
│   │   └── database.py      数据库连接 + 会话 + Base
│   └── models/              数据表模型（第 2 步开始往里加）
├── alembic/                 数据库迁移脚本
│   ├── env.py               Alembic 的干活逻辑（不用改）
│   └── versions/            每次生成的迁移文件都在这
├── tests/                   pytest 测试
├── alembic.ini              迁移工具配置
├── pytest.ini               pytest 配置
├── requirements.txt         依赖清单
└── loan.db                  SQLite 数据库文件（自动生成，已在 .gitignore 里）

## 第一次运行（PowerShell）

```powershell
# 1) 进项目目录
Set-Location 后端

# 2) 建虚拟环境（只做一次）。用 3.14 更稳，3.15 太新，个别依赖可能还没出安装包
py -3.14 -m venv .venv

# 3) 激活虚拟环境（每次开新终端都要做）
.\.venv\Scripts\Activate.ps1

# 4) 装依赖（第一次、或 requirements.txt 改过之后要做）
python -m pip install -r requirements.txt
```

激活成功后，命令行前面会出现 `(.venv)` 字样。如果报「禁止运行脚本」，见下面“常见报错”。

## 日常运行

```powershell
# 应用数据库迁移并导入演示数据
python -m alembic upgrade head
python -m scripts.seed

# 启动本地演示服务（改代码会自动重启）
$env:FINLEND_SMS_MODE = 'demo'
python -m uvicorn app.main:app --reload

# 跑测试
python -m pytest

# 生成迁移脚本（第 2 步开始用到）
alembic revision --autogenerate -m "说明这次改了什么"
```

启动后打开浏览器：

- <http://127.0.0.1:8000/docs> —— 自动生成的接口文档，可以直接点按钮试
- <http://127.0.0.1:8000/health> —— 服务自检

## 短信注册

Web 和安卓先通过 `POST /api/v1/auth/captcha` 获取本地滑块拼图，再把手机号、挑战 ID 和拼块位置一并提交给 `POST /api/v1/auth/code`。挑战与手机号绑定，120 秒内可提交一次。滑块状态和发码限额保存在后端进程内，部署时使用单个 Uvicorn worker。

用户收到短信后通过 `POST /api/v1/auth/register` 提交注册。实发模式使用阿里云短信认证服务（PNVS）生成并核验 6 位数字验证码，5 分钟有效，手机号间隔 60 秒可重发。发码接口每个 IP 10 分钟最多提交 5 次，整体每小时最多提交 30 次。

在 VPS 上安装 `requirements.txt` 中的依赖，并把以下变量设置到后端服务的环境里。使用 systemd 时，可将变量写入权限为 `600` 的环境文件，再通过服务的 `EnvironmentFile=` 引用该文件。

```dotenv
FINLEND_SMS_MODE=aliyun
FINLEND_SMS_SIGN_NAME="控制台中测试通过的赠送签名"
FINLEND_SMS_TEMPLATE_CODE=100001
ALIBABA_CLOUD_ACCESS_KEY_ID=RAM用户的AccessKeyID
ALIBABA_CLOUD_ACCESS_KEY_SECRET=RAM用户的AccessKeySecret
```

RAM 用户仅需 `dypns:SendSmsVerifyCode` 和 `dypns:CheckSmsVerifyCode` 权限。AccessKey 只放在服务端。将后端与含滑块的 Web 构建、安卓安装包配套发布。旧版 APK 的注册用户需先更新才能获取注册短信。

未配置模式时，短信注册保持关闭，既有账号仍可登录。`demo` 模式用于本地演示和自动测试，其注册验证码固定为 `888888`。旧的 `/api/auth/register` 及直接编辑手机号的接口仅在 `demo` 模式允许相应操作。

## 调接口的小工具（强烈建议用）

PowerShell 5.1 有两个老毛病：返回的中文变乱码、报错时不显示 HTTP 状态码。
`scripts/api.ps1` 解决了这两个。每开一个新窗口，先跑这 4 行：

```powershell
cd C:\Users\25658\Documents\deepseek-harness\default-workspace\loan_platform
Set-ExecutionPolicy Bypass -Scope Process -Force
.\.venv\Scripts\Activate.ps1
. .\scripts\api.ps1
```

之后就能这样调接口（中文正常、报错带状态码）：

```powershell
$login = Api "/api/auth/login" -Method POST -Json '{"username":"alice","password":"123456"}'
$h = @{ Authorization = "Bearer $($login.access_token)" }
Api "/api/auth/me" -Headers $h
```

## 常见报错

**1. 加载 .ps1 时报「未对文件进行数字签名」或「在此系统上禁止运行脚本」**

Windows 的执行策略太严，不许跑未签名的脚本。只给当前窗口放宽（不改系统设置、不需要管理员）：

```powershell
Set-ExecutionPolicy Bypass -Scope Process -Force
```

然后重新执行那条 `. .\scripts\api.ps1` 即可。每开一个新窗口都要跑一次。

如果提示「由组策略控制」，说明是学校统一限制，改用这行绕过文件执行：

```powershell
iex (Get-Content .\scripts\api.ps1 -Raw)
```

**2. `无法加载文件 ...Activate.ps1，因为在此系统上禁止运行脚本`**

同上，先跑 `Set-ExecutionPolicy Bypass -Scope Process -Force`。
不想碰执行策略的话，也可以完全不激活虚拟环境，直接用全路径：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

**3. `'python' 不是内部或外部命令`**

说明 Python 没装好或者没加进 PATH。先试 `py --version`。

**4. 端口 8000 被占用（`Address already in use`）**

说明上一个服务没关。换端口启动：

```powershell
python -m uvicorn app.main:app --reload --port 8001
```

## 数据库迁移（Alembic）怎么用

改完 `app/models/` 里的表结构后，都是这两条命令，顺序不能反：

```powershell
# 1) 对比「代码里写的表」和「数据库里真实的表」，生成一份迁移脚本
alembic revision --autogenerate -m "create users table"

# 2) 把这份脚本真正执行到数据库上
alembic upgrade head
```

第一条**只生成文件**（放进 `alembic/versions/`），不动数据库；第二条才真的改表。
所以光跑第一条，`/docs` 用起来会报「no such table」，别慌，跑完第二条就好。

如果提示 `alembic 不是内部或外部命令`，说明虚拟环境没激活，或者改用：

```powershell
python -m alembic upgrade head
```

## 怎么造一个管理员账号

注册接口注册出来的一律是普通借款人（`borrower`）。要把某个账号变成管理员，用这个脚本：

```powershell
# 先用 /docs 或接口注册 alice，再执行：
python -m scripts.make_admin alice
```

输出 `已把 alice 提升为管理员。` 就成了。之后这个账号登录，就能访问 `/api/admin/` 下的接口。
权限是实时生效的，不用重新登录。

## 金额和利率的单位（调接口前必看）

金融系统里**不能用浮点数存钱**（`0.1 + 0.2 != 0.3`，累加会漂移），所以本项目全部用整数：

| 概念 | 存储单位 | 例子 |
|---|---|---|
| 金额 | **分**（1 元 = 100 分） | 100.50 元 → `10050` |
| 利率 | **基点 bp**（1 bp = 0.01%） | 12.34% → `1234` |

前端显示时自己换算：`元 = 分 / 100`，`百分比 = 基点 / 100`。
接口只收整数，传小数会被 422 拒绝。

## 生成演示数据（seed）

```powershell
python -m scripts.seed
```

会创建：1 个管理员（`admin`）、5 个借款人（`stu001`~`stu005`，其中 `stu005` 已被拉黑）、
5 个贷款产品、站内消息、每人一条信用评分。**所有演示账号密码都是 `123456`**。

脚本是**幂等**的：重复执行不会重复插入，已存在的会打印「跳过」。

想从零开始（会删掉你自己手动注册的账号）：

```powershell
Remove-Item loan.db
alembic upgrade head
python -m scripts.seed
```

## 接口文档

启动服务后打开 [OpenAPI 交互文档](http://127.0.0.1:8000/docs)，查看端点、请求参数和响应结构。

## 本地测试

```powershell
python -m pytest
python -m scripts.self_check     # 在服务启动并导入演示数据后执行
```

## 给账务模块同学的交接说明

下面两个函数已经写好，**直接在 Python 代码里 import 用，不用调 HTTP 接口**：

```python
from app.services.blacklist import is_blacklisted
from app.services.message import create_message

# 1. 判断黑名单（返回 True/False，不抛异常）
if is_blacklisted(user.id):
    raise HTTPException(status_code=403, detail="你在黑名单里，暂时不能借款")

# 2. 发站内消息。放款等业务应传入当前 db，由调用方统一提交。
create_message(
    user.id,
    "approval",
    "借款申请已通过",
    f"你的借款申请 #{application_id} 已通过审核，请尽快签约。",
)
```

| 函数 | 位置 | 行为 |
|---|---|---|
| `is_blacklisted(user_id, db=None)` | `app/services/blacklist.py` | 返回 `bool`，不抛异常（黑名单是业务状态，不是错误） |
| `create_message(user_id, type, title, content, db=None)` | `app/services/message.py` | 返回 `Message`。传入 db 时由调用方提交。 |
| `recalculate_credit_score(user_id, db=None)` | `app/services/credit.py` | 返回 `CreditScore` 记录，内部已 commit |

`type` 建议用这三个值：`system`（系统通知）、`approval`（审批结果）、`repayment`（还款提醒）。

## 模块进度

- [x] 1. 项目骨架：配置、数据库连接、迁移工具、健康检查、第一个测试
- [x] 2. 用户表 + 注册接口（含第一个 Alembic 迁移）
- [x] 3. 登录 + JWT 令牌（含「必须登录才能访问」的依赖 `get_current_user`）
- [x] 4. 会话续期 + 退出（长票 refresh_token、一次性轮换、退出作废）
- [x] 5. 角色权限（`require_admin` 依赖 + 管理端接口 + `make_admin` 脚本）
- [x] 6. 用户资料 + 模拟实名（证件号只留后 4 位，拒绝真实身份证格式）
- [x] 7. 测试图片上传（随机文件名、文件头校验、2MB 限制、静态目录）
- [x] 8. 贷款产品（管理端增改下架 + 借款人端只看上架的）
- [x] 9. 黑名单（管理端拉黑/解除 + 预留 `is_blacklisted()` 给账务模块）
- [x] 10. 站内消息（管理端发消息/群发 + 预留 `create_message()` 给账务模块）
- [x] 11. 模拟信用评分（规则引擎 + 算分明细 + 预留 `recalculate_credit_score()`）
- [x] 12. seed 假数据（幂等，一条命令造出 8 个账号 + 5 个产品 + 消息 + 评分）
- [x] 附加：修改密码（`PUT /api/users/me/password`，改完作废所有登录会话）
