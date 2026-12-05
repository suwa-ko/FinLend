"""注册验证码。实发模式由阿里云生成和核验验证码。"""

from collections import deque
from functools import lru_cache
import logging
from threading import Lock
from time import monotonic

from alibabacloud_dypnsapi20170525.client import Client
from alibabacloud_dypnsapi20170525.models import (
    CheckSmsVerifyCodeRequest,
    SendSmsVerifyCodeRequest,
)
from alibabacloud_tea_openapi.models import Config
from alibabacloud_tea_util.models import RuntimeOptions
from fastapi import HTTPException
from Tea.exceptions import TeaException, UnretryableException

from app.core import config

DEMO_CODE = "888888"
RESEND_INTERVAL = 60
_RATE_ERRORS = {"FREQUENCY_FAIL", "biz.FREQUENCY", "BUSINESS_LIMIT_CONTROL", "isv.BUSINESS_LIMIT_CONTROL"}
_INVALID_CODE_MESSAGE = "验证码错误或已失效，请重新获取"
_log = logging.getLogger(__name__)
_attempts: deque[tuple[float, str]] = deque()
_attempts_lock = Lock()


@lru_cache
def _ali_client() -> Client:
    return Client(Config(
        access_key_id=config.SMS_ACCESS_KEY_ID,
        access_key_secret=config.SMS_ACCESS_KEY_SECRET,
        endpoint="dypnsapi.aliyuncs.com",
    ))


def require_available():
    if config.SMS_MODE == "demo":
        return
    if config.SMS_MODE != "aliyun" or not all((
        config.SMS_SIGN_NAME, config.SMS_ACCESS_KEY_ID, config.SMS_ACCESS_KEY_SECRET,
    )):
        raise HTTPException(503, "短信注册暂未开通")


def _limit_send(ip: str):
    with _attempts_lock:
        now = monotonic()
        while _attempts and _attempts[0][0] <= now - 3600:
            _attempts.popleft()
        recent_for_ip = sum(at > now - 600 and source == ip for at, source in _attempts)
        if len(_attempts) >= 30 or recent_for_ip >= 5:
            raise HTTPException(429, "验证码请求过于频繁，请稍后再试")
        _attempts.append((now, ip))


def _provider_error(code: str | None) -> HTTPException:
    if code in _RATE_ERRORS:
        return HTTPException(429, "验证码请求过于频繁，请稍后再试")
    if code == "isv.ValidateFail":
        return HTTPException(422, _INVALID_CODE_MESSAGE)
    _log.warning("SMS provider request failed (%s)", code or "transport")
    return HTTPException(503, "短信服务暂不可用，请稍后再试")


def send_code(phone: str, ip: str) -> dict:
    if config.SMS_MODE == "demo":
        return {"is_mock": True, "code": DEMO_CODE, "retry_after": RESEND_INTERVAL}

    require_available()
    _limit_send(ip)
    request = SendSmsVerifyCodeRequest(
        phone_number=phone,
        country_code="86",
        sign_name=config.SMS_SIGN_NAME,
        template_code=config.SMS_TEMPLATE_CODE,
        template_param='{"code":"##code##","min":"5"}',
        code_type=1,
        code_length=6,
        valid_time=300,
        interval=RESEND_INTERVAL,
        return_verify_code=False,
    )
    try:
        body = _ali_client().send_sms_verify_code_with_options(
            request, RuntimeOptions(connect_timeout=3000, read_timeout=5000, autoretry=False),
        ).body
    except TeaException as exc:
        raise _provider_error(exc.code) from None
    except UnretryableException:
        raise _provider_error(None) from None
    if body.code != "OK" or not body.success:
        raise _provider_error(body.code)
    return {"retry_after": RESEND_INTERVAL}


def verify_code(phone: str, code: str):
    if config.SMS_MODE == "demo":
        if code != DEMO_CODE:
            raise HTTPException(422, "验证码错误")
        return

    require_available()
    request = CheckSmsVerifyCodeRequest(phone_number=phone, country_code="86", verify_code=code)
    try:
        body = _ali_client().check_sms_verify_code_with_options(
            request, RuntimeOptions(connect_timeout=3000, read_timeout=5000, autoretry=False),
        ).body
    except TeaException as exc:
        raise _provider_error(exc.code) from None
    except UnretryableException:
        raise _provider_error(None) from None
    if body.code != "OK" or not body.success:
        raise _provider_error(body.code)
    if not body.model or body.model.verify_result != "PASS":
        raise HTTPException(422, _INVALID_CODE_MESSAGE)
