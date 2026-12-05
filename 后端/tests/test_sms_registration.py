from collections import deque
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from Tea.exceptions import TeaException

from app.core import config
from app.services import sms

PHONE = "13800001234"
SIGNUP = {"username": "sms_student", "password": "test-pass-123", "phone": PHONE}


@pytest.fixture
def provider(client, monkeypatch):
    monkeypatch.setattr(config, "SMS_MODE", "aliyun")
    monkeypatch.setattr(config, "SMS_SIGN_NAME", "测试签名")
    monkeypatch.setattr(config, "SMS_ACCESS_KEY_ID", "offline-id")
    monkeypatch.setattr(config, "SMS_ACCESS_KEY_SECRET", "offline-secret")
    monkeypatch.setattr(sms, "_attempts", deque())
    cloud = Mock()
    monkeypatch.setattr(sms, "_ali_client", lambda: cloud)
    return cloud


def test_sends_random_code_without_disclosing_it(client, provider):
    provider.send_sms_verify_code_with_options.return_value.body = SimpleNamespace(
        code="OK", success=True, model=SimpleNamespace(verify_code="246810"),
    )
    response = client.post("/api/v1/auth/code", json={"phone": PHONE})
    assert response.status_code == 200
    assert response.json()["data"] == {"retry_after": 60}
    request, runtime = provider.send_sms_verify_code_with_options.call_args.args
    assert request.phone_number == PHONE
    assert request.template_param == '{"code":"##code##","min":"5"}'
    assert request.return_verify_code is False
    assert request.code_length == 6
    assert runtime.autoretry is False


def test_rate_limits_before_making_another_paid_request(client, provider):
    provider.send_sms_verify_code_with_options.return_value.body = SimpleNamespace(
        code="OK", success=True,
    )
    for number in range(5):
        assert client.post("/api/v1/auth/code", json={"phone": f"1380000000{number}"}).status_code == 200
    assert client.post("/api/v1/auth/code", json={"phone": PHONE}).status_code == 429
    assert provider.send_sms_verify_code_with_options.call_count == 5


@pytest.mark.parametrize("code", ["FREQUENCY_FAIL", "biz.FREQUENCY", "isv.BUSINESS_LIMIT_CONTROL"])
def test_provider_frequency_error_is_handled(client, provider, code):
    provider.send_sms_verify_code_with_options.side_effect = TeaException({
        "code": code, "message": "provider details",
    })
    response = client.post("/api/v1/auth/code", json={"phone": PHONE})
    assert response.status_code == 429
    assert "provider details" not in response.text


def test_provider_validation_error_is_handled(client, provider):
    provider.check_sms_verify_code_with_options.side_effect = TeaException({
        "code": "isv.ValidateFail", "message": "provider details",
    })
    response = client.post("/api/v1/auth/register", json={**SIGNUP, "code": "246810"})
    assert response.status_code == 422
    assert "验证码错误或已失效" in response.json()["message"]


def test_register_requires_provider_pass(client, provider):
    check = provider.check_sms_verify_code_with_options
    check.return_value.body = SimpleNamespace(
        code="OK", success=True, model=SimpleNamespace(verify_result="UNKNOWN"),
    )
    assert client.post("/api/auth/register", json=SIGNUP).status_code == 410
    assert client.post("/api/v1/auth/register", json={**SIGNUP, "code": "888888"}).status_code == 422

    check.return_value.body.model.verify_result = "PASS"
    assert client.post("/api/v1/auth/register", json={**SIGNUP, "code": "246810"}).status_code == 201
    request, _ = check.call_args.args
    assert (request.phone_number, request.verify_code) == (PHONE, "246810")
    session = client.post("/api/auth/login", json=SIGNUP).json()
    response = client.put(
        "/api/users/me/profile",
        json={"phone": "13800009876"},
        headers={"Authorization": f"Bearer {session['access_token']}"},
    )
    assert response.status_code == 403


def test_missing_sms_configuration_leaves_registration_closed(client, monkeypatch):
    monkeypatch.setattr(config, "SMS_MODE", "aliyun")
    monkeypatch.setattr(config, "SMS_SIGN_NAME", "")
    assert client.post("/api/v1/auth/code", json={"phone": PHONE}).status_code == 503
    assert client.post("/api/v1/auth/register", json={**SIGNUP, "code": "888888"}).status_code == 503
    assert client.post("/api/auth/register", json=SIGNUP).status_code == 410
