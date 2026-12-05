"""Stage the signed APK, download page, QR code and version metadata."""

import base64
import hashlib
import json
import re
import shutil
from pathlib import Path
from xml.etree import ElementTree

import qrcode

ROOT = Path(__file__).parent
PUBLIC_URL = "https://loan.xn--pss13c6b559adjzlkg.online/android/"
ANDROID_NS = "{http://schemas.android.com/apk/res/android}"
manifest = ElementTree.parse(ROOT / "AndroidManifest.xml").getroot()
version = manifest.attrib[f"{ANDROID_NS}versionName"]
if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
    raise ValueError("Expected a numeric release version.")
filename = f"FinLend-{version}.apk"
apk = ROOT / "build" / filename
out = ROOT / "build" / "android-download"
out.mkdir(parents=True, exist_ok=True)
shutil.copyfile(apk, out / filename)
(out / "latest.json").write_text(
    json.dumps(
        {
            "versionName": version,
            "versionCode": int(manifest.attrib[f"{ANDROID_NS}versionCode"]),
            "apk": filename,
            "sha256": hashlib.sha256(apk.read_bytes()).hexdigest(),
        },
        indent=2,
    ) + "\n",
    encoding="utf-8",
)
qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=12, border=4)
qr.add_data(PUBLIC_URL)
qr.make(fit=True)
qr.make_image(fill_color="black", back_color="white").save(out / "download-qr.png")
brand_icon = ROOT.parent / "前端" / "src" / "assets" / "finlend-icon.png"
icon_url = "data:image/png;base64," + base64.b64encode(brand_icon.read_bytes()).decode("ascii")
(out / "index.html").write_text(
    """<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>下载 FinLend 安卓端</title>
<link rel="icon" type="image/png" href="__ICON__">
<style>
* { box-sizing: border-box; }
body { margin: 0; min-height: 100vh; display: grid; place-items: center;
  padding: 24px; background: #edf3fa; color: #0e2343; font-family: system-ui,sans-serif; }
main { width: min(100%, 31rem); padding: clamp(22px,6vw,40px); background: white;
  border: 1px solid #cddbed; border-radius: 24px; text-align: center; }
h1 { margin: 0 0 6px; font-size: clamp(26px, 7vw, 36px); }
p { line-height: 1.55; color: #405775; }
.brand-icon { display: block; margin: 0 auto 14px; border-radius: 22%; }
.qr { display: block; width: min(234px,100%); height: auto; margin: 16px auto; }
.download { display: inline-block; padding: 13px 24px; border-radius: 10px;
  background: #1755c3; color: white; font-weight: 700; text-decoration: none; }
.download:focus-visible { outline: 3px solid #273e63; outline-offset: 4px; }
</style>
<main>
  <img class="brand-icon" src="__ICON__" width="64" height="64" alt="">
  <h1>FinLend 安卓端</h1>
  <p>版本 __VERSION__ · Android 8.0 或更新版本</p>
  <img class="qr" src="/android/download-qr.png" alt="FinLend 安卓下载页二维码">
  <a class="download" href="/android/__APK__">下载 APK</a>
  <p>用安卓手机扫码打开本页。安装后可在 App 内点击「检查更新」。</p>
</main>
</html>
""".replace("__VERSION__", version).replace("__APK__", filename).replace("__ICON__", icon_url),
    encoding="utf-8",
)
print(out)
