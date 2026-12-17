"""解析笔记复盘的云端地址，让测试和生成使用相同的目标检查。"""

import ipaddress
import os
import re
import socket
from urllib.parse import urlsplit

import httpx


DEEPSEEK = "https://api.deepseek.com"
FAKE_IP_RANGE = ipaddress.ip_network("198.18.0.0/15")
LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
INVALID_ADDRESS = "请使用 HTTPS 公网域名，地址中不要包含账号、密钥、查询参数或片段。"


def normalize_base_url(value: str) -> str:
    """接受服务根地址或完整的对话、模型列表地址，保留 /v1 等路径。"""
    raw = value.strip()
    if re.search(r"[\s\x00-\x1f\x7f\\?#]", raw):
        raise ValueError(INVALID_ADDRESS)
    try:
        parts = urlsplit(raw)
        host, port = parts.hostname or "", parts.port
    except ValueError:
        raise ValueError(INVALID_ADDRESS) from None
    labels = host.split(".")
    if (parts.scheme != "https" or parts.username is not None or parts.netloc.endswith(":")
            or port == 0 or len(host) > 253 or len(labels) < 2 or not labels[-1][0:1].isalpha()
            or not all(LABEL.fullmatch(label) for label in labels)
            or host.endswith((".localhost", ".local", ".internal", ".lan", ".arpa"))
            or host.startswith(("api.deepseek.com.", "api.openai.com."))):
        raise ValueError(INVALID_ADDRESS)
    path = parts.path.rstrip("/")
    if any(segment in (".", "..") for segment in path.split("/")) or re.search(r"%(?:2e|2f|5c)", path, re.I):
        raise ValueError(INVALID_ADDRESS)
    path = re.sub(r"/(?:chat/completions|models)$", "", path).rstrip("/")
    # 多重端点后缀存在歧义，反复规范化会改变路径。拒绝猜测目标地址。
    if path.endswith(("/models", "/chat/completions")):
        raise ValueError(INVALID_ADDRESS)
    authority = host if port in (None, 443) else f"{host}:{port}"
    return f"https://{authority}{path}"


def allowed_bases() -> list[str]:
    """单机使用默认允许公网服务。部署者可显式限制目标。"""
    extra = os.getenv("NOTES_CLOUD_URLS", "")
    if not extra.strip():
        return []
    return [DEEPSEEK, "https://api.openai.com/v1",
            *(normalize_base_url(url) for url in extra.split(",") if url.strip())]


def _public_address(raw: str) -> bool:
    address = ipaddress.ip_address(raw)
    if address.version == 4:
        # 仅在使用可信 Fake-IP 代理的部署中开启。URL 自身仍须为域名。
        if address in FAKE_IP_RANGE:
            return os.getenv("NOTES_FAKE_IP") == "1"
    elif (address.ipv4_mapped or address.sixtofour or address.teredo
          or address not in ipaddress.ip_network("2000::/3")):
        return False
    return address.is_global and not address.is_multicast and not address.is_reserved


def resolve_cloud_target(base_url: str) -> tuple[httpx.URL, str, str]:
    """先检查所有解析结果，再固定连接地址。Host 与 TLS 证书校验仍使用原域名。"""
    url = httpx.URL(base_url)
    try:
        results = socket.getaddrinfo(url.host, url.port or 443, type=socket.SOCK_STREAM)
    except OSError:
        raise ValueError("无法解析接口域名，请检查地址或网络。") from None
    addresses = [entry[4][0] for entry in results]
    if not addresses or not all(_public_address(ip) for ip in addresses):
        raise ValueError("接口域名解析到了非公网地址，请检查域名或本机代理设置。")
    # 优先 IPv4，避免只有 IPv4 出口的容器选中 IPv6。
    address = next((ip for ip in addresses if ":" not in ip), addresses[0])
    return url.copy_with(host=address), url.netloc.decode("ascii"), url.host
