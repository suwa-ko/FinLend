# FinLend 安卓借款端

本地签名产物生成在 `build/`，文件名含版本号。线上提供[下载页](https://loan.xn--pss13c6b559adjzlkg.online/android/)和[扫码二维码](https://loan.xn--pss13c6b559adjzlkg.online/android/download-qr.png)。

- 包名 `cn.finlend.demo`，最低 Android 8.0（API 26）。手机需要支持当前 Vue 构建的 Android System WebView。
- 通过上方下载页安装当前签名版。也可连接已授权的设备，用 `adb install -r <最新版 APK 路径>` 覆盖安装。
- 登录页或「我的」可点「检查更新」。首次通过 App 安装更新时，按系统提示授权并确认安装。
- APP 内置借款端页面，业务请求连接 `https://loan.电子科技大学.online`。审批与放款在同一套系统的 Web 管理端操作。请使用课程演示数据。
- 刷新令牌以 Android Keystore 的 AES-GCM 密钥加密保存。借款表单草稿与凭证分别存放。手机进入后台时暂停未读数轮询。

## Windows 构建

准备 JDK、Android SDK Platform 35、Android SDK Build-Tools 35 和前端依赖。签名密码通过环境变量 `FINLEND_ANDROID_KEY_PASSWORD` 提供。覆盖安装必须沿用同一个签名密钥。请单独保管密钥和密码。

```powershell
.\build.ps1 -PlatformJar <android.jar> -BuildTools <build-tools-目录> -Jdk <JDK-目录> -KeyStore <PKCS12-文件>
```

构建脚本也接受 `-ApiOrigin`，用于指定其他 HTTPS 测试环境。Android 构建独立于普通 Web 构建。

## 发布新版

递增 `AndroidManifest.xml` 中的 `versionCode`，更新 `versionName`，沿用原密钥构建并校验 APK 签名。安装 Python 的 `qrcode[pil]` 依赖后运行 `python prepare-release.py`。将新版 APK、下载页和二维码发布到 VPS 的 `~/finlend-preview/android/`，最后切换 `latest.json`。验证新版可下载后，可将历史 APK 移出公开目录，留作回滚。服务端通过 `release_routes.py` 提供公开文件。

App 从 `/android/latest.json` 读取最新版本，仅接受版本号更高且 SHA-256、包名与签名证书均匹配的 APK。

## 已验证范围

已通过 APK v2、v3 签名校验。使用模拟手机尺寸的 Edge、测试替身凭证存储及独立 SQLite 后端，跑通登录、刷新恢复、试算、申请、Web 审批、签约、Web 放款和提前结清。1,200 元放款生成三期计划，结清后余额回到 5,000 元。

当前未检测到安卓真机或模拟器。APK 安装启动、系统图片选择、Keystore 持久化和前后台切换行为仍待设备验收。
