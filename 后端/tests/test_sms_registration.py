from collections import deque
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from Tea.exceptions import TeaException

from app.core import config
from app.services import slider, sms

PHONE = "13800001234"
SIGNUP = {"username": "sms_student", "password": "test-pass-123", "phone": PHONE}


@pytest.fixture(autouse=True)
def reset_challenges(monkeypatch):
    monkeypatch.setattr(slider, "_pending", {})
    monkeypatch.setattr(slider, "_issued", deque())


def challenge_payload(client, phone=PHONE):
    response = client.post("/api/v1/auth/captcha", json={"phone": phone})
    assert response.status_code == 200
    puzzle = response.json()["data"]
    return {
        "phone": phone,
        "challenge_id": puzzle["id"],
        "offset": slider._pending[puzzle["id"]].x,
    }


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
    response = client.post("/api/v1/auth/code", json=challenge_payload(client))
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
        payload = challenge_payload(client, f"1380000000{number}")
        assert client.post("/api/v1/auth/code", json=payload).status_code == 200
    assert client.post("/api/v1/auth/code", json=challenge_payload(client)).status_code == 429
    assert provider.send_sms_verify_code_with_options.call_count == 5


@pytest.mark.parametrize("code", ["FREQUENCY_FAIL", "biz.FREQUENCY", "isv.BUSINESS_LIMIT_CONTROL"])
def test_provider_frequency_error_is_handled(client, provider, code):
    provider.send_sms_verify_code_with_options.side_effect = TeaException({
        "code": code, "message": "provider details",
    })
    response = client.post("/api/v1/auth/code", json=challenge_payload(client))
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
    assert client.post("/api/v1/auth/captcha", json={"phone": PHONE}).status_code == 503
    assert client.post("/api/v1/auth/register", json={**SIGNUP, "code": "888888"}).status_code == 503
    assert client.post("/api/auth/register", json=SIGNUP).status_code == 410


def test_challenge_returns_images_without_the_answer(client):
    response = client.post("/api/v1/auth/captcha", json={"phone": PHONE})
    assert response.status_code == 200
    assert set(response.json()["data"]) == {"id", "background", "piece", "width", "height", "piece_size", "top"}
    assert response.json()["data"]["background"].startswith("data:image/png;base64,")
    assert response.json()["data"]["piece"].startswith("data:image/png;base64,")


@pytest.mark.parametrize("change", [{"offset": 0}, {"phone": "13800009876"}])
def test_wrong_puzzle_consumes_challenge_without_sending(client, provider, change):
    payload = challenge_payload(client)
    assert client.post("/api/v1/auth/code", json={"phone": PHONE}).status_code == 422
    assert client.post("/api/v1/auth/code", json={**payload, **change}).status_code == 422
    assert client.post("/api/v1/auth/code", json=payload).status_code == 422
    provider.send_sms_verify_code_with_options.assert_not_called()


def test_challenge_is_single_use_even_after_success(client, provider):
    provider.send_sms_verify_code_with_options.return_value.body = SimpleNamespace(code="OK", success=True)
    payload = challenge_payload(client)
    assert client.post("/api/v1/auth/code", json=payload).status_code == 200
    assert client.post("/api/v1/auth/code", json=payload).status_code == 422
    provider.send_sms_verify_code_with_options.assert_called_once()


def test_expired_challenge_never_sends_sms(client, provider, monkeypatch):
    monkeypatch.setattr(slider, "monotonic", lambda: 1000)
    payload = challenge_payload(client)
    monkeypatch.setattr(slider, "monotonic", lambda: 1000 + slider.LIFETIME)
    assert client.post("/api/v1/auth/code", json=payload).status_code == 422
    provider.send_sms_verify_code_with_options.assert_not_called()
