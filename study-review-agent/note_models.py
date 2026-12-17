"""使用本次请求指定的连接或已保存配置，不读取周报的云端密钥。"""

import os
import re
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator

from cloud_endpoint import DEEPSEEK, allowed_bases, normalize_base_url, resolve_cloud_target
from note_classification import NoteAnalysis, classify_notes
from review_notes import NoteRecord


def default_local_model() -> str:
    return os.getenv("LOCAL_MODEL") or "qwen2.5:7b"


class NoteConnection(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    mode: Literal["local", "cloud"]
    base_url: str = Field(default="", max_length=512)
    model: str = Field(default="", max_length=160)

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        return normalize_base_url(value) if value else ""


class ConnectionErrorMessage(ValueError):
    """只向页面返回本项目定义的消息，不透传第三方错误。"""


def check_connection_input(connection: NoteConnection, authorization: str, *, testing: bool = False) -> None:
    if connection.mode == "local":
        if authorization or connection.base_url:
            raise ConnectionErrorMessage("本地模式不接受云端密钥或地址。")
        return
    if not connection.base_url:
        raise ConnectionErrorMessage("请填写云端接口地址。")
    allowed = allowed_bases()
    if allowed and connection.base_url not in allowed:
        raise ConnectionErrorMessage("部署者限制了云端服务，该地址未获允许。")
    if not re.fullmatch(r"Bearer [!-~]{1,1024}", authorization):
        raise ConnectionErrorMessage("请填写有效的 API Key。")
    if not testing and not connection.model:
        raise ConnectionErrorMessage("请填写云端模型名称。")


def _request(connection: NoteConnection, authorization: str, payload: dict | None = None) -> dict:
    # 先校验完整地址，再使用当前请求的凭据。绝不跟随第三方重定向。
    testing = payload is None
    check_connection_input(connection, authorization, testing=testing)
    headers = {"Authorization": authorization}
    extensions = {}
    if connection.mode == "local":
        url = (os.getenv("LOCAL_BASE_URL") or "http://localhost:11434/v1").rstrip("/")
        headers["Authorization"] = "Bearer ollama"
    else:
        target, host, hostname = resolve_cloud_target(connection.base_url)
        url = str(target).rstrip("/")
        headers["Host"] = host
        extensions["sni_hostname"] = hostname
    try:
        with httpx.Client(headers=headers, follow_redirects=False, trust_env=False,
                          timeout=10.0 if testing else 90.0) as client:
            if testing:
                response = client.get(url + "/models", extensions=extensions)
            else:
                response = client.post(url + "/chat/completions", json=payload, extensions=extensions)
    except httpx.TimeoutException:
        raise ConnectionErrorMessage("模型服务响应超时，请稍后重试。") from None
    except httpx.HTTPError:
        raise ConnectionErrorMessage("无法连接模型服务，请检查网络和服务地址。") from None

    if not response.is_success:
        messages = {
            401: "认证失败，请检查 API Key。",
            402: "账户余额不足，请检查模型服务账户。",
            403: "当前密钥无权访问该服务或模型。",
            404: "服务没有提供模型列表，可直接填写模型名试用。" if testing else "请检查接口地址和模型名。",
            429: "请求频率或用量超限，请稍后重试。",
        }
        raise ConnectionErrorMessage(messages.get(response.status_code, "模型服务拒绝请求，请检查接口和模型兼容性。"))
    try:
        data = response.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise ConnectionErrorMessage("服务没有返回可读取的 JSON。")
    return data


def _reject_key_echo(text: str, authorization: str) -> None:
    # 避免第三方服务误把认证值当作模型名或正文返回给网页。
    key = authorization.removeprefix("Bearer ")
    if key and key in text:
        raise ConnectionErrorMessage("服务返回了敏感信息，已阻止显示。请检查服务地址。")


def list_models(connection: NoteConnection, authorization: str) -> list[str]:
    items = _request(connection, authorization).get("data")
    if not isinstance(items, list):
        raise ConnectionErrorMessage("服务返回的模型列表格式不正确。")
    models = []
    for item in items:
        name = item.get("id") if isinstance(item, dict) else None
        if isinstance(name, str) and 0 < len(name) <= 160 and name not in models:
            _reject_key_echo(name, authorization)
            models.append(name)
    if not models:
        raise ConnectionErrorMessage("没有可用模型，请检查服务权限或已安装的本地模型。")
    return models


def classify_cloud(records: list[NoteRecord], connection: NoteConnection, authorization: str) -> NoteAnalysis:
    def ask(system: str, user: str) -> str:
        payload = {
            "model": connection.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {"type": "json_object"},
        }
        if connection.base_url in (DEEPSEEK, DEEPSEEK + "/v1"):
            payload["thinking"] = {"type": "disabled"}
        data = _request(connection, authorization, payload)
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            text = None
        if not isinstance(text, str) or not text.strip():
            raise ConnectionErrorMessage("云端模型没有返回正文，请检查模型是否支持 JSON 输出。")
        return text

    analysis = classify_notes(records, ask)
    # 先解码 JSON，再检查可能展示的文本，避免转义字符绕过检查。
    for item in [*analysis.completed, *analysis.events]:
        for value in item.model_dump().values():
            if isinstance(value, str):
                _reject_key_echo(value, authorization)
    _reject_key_echo(analysis.next or "", authorization)
    return analysis
