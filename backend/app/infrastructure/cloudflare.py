"""Trusted proxy configuration from Cloudflare published IP ranges and internal proxies.

This module provides the trusted proxy CIDR list used to determine whether
X-Forwarded-For, X-Real-IP, and CF-Connecting-IP headers should be trusted.

SECURITY:
- Never trust arbitrary X-Forwarded-For or CF-Connecting-IP from untrusted clients.
- Only parse these headers when the immediate peer connection originates from a known
  Cloudflare edge IP address or an explicitly configured internal reverse proxy / load balancer.
- In multi-tier topologies (e.g. Internet -> Cloudflare -> Ingress/ALB -> FastAPI), configure
  `TRUSTED_PROXY_CIDRS` to include the ingress/ALB subnet so upstream Cloudflare headers
  are processed safely.
"""

import ipaddress
import os

from fastapi import Request

# Official Cloudflare IPv4 and IPv6 published ranges
CLOUDFLARE_IPV4_RANGES = [
    "173.245.48.0/20",
    "103.91.0.0/16",
    "141.101.64.0/18",
    "108.162.192.0/18",
    "190.96.0.0/16",
    "198.41.128.0/17",
]

CLOUDFLARE_IPV6_RANGES = [
    "2400:cb00::/32",
    "2606:4700::/32",
    "2803:f800::/32",
    "2405:b500::/32",
    "2405:8100::/32",
    "2a06:98c0::/29",
    "2c0f:f240::/32",
]

# Combined CIDR list - both IPv4 and IPv6
TRUSTED_PROXY_CIDRS = CLOUDFLARE_IPV4_RANGES + CLOUDFLARE_IPV6_RANGES


def get_trusted_cidrs() -> list[str]:
    """Get active trusted CIDRs, allowing environment override/extension."""
    env_cidrs = os.environ.get("TRUSTED_PROXY_CIDRS")
    if env_cidrs:
        extra = [c.strip() for c in env_cidrs.split(",") if c.strip()]
        return TRUSTED_PROXY_CIDRS + extra
    return TRUSTED_PROXY_CIDRS


def is_trusted_proxy(client_host: str, cidrs: list[str] | None = None) -> bool:
    """Check if a client connection comes from a trusted Cloudflare proxy."""
    if not client_host:
        return False
    try:
        client_ip = ipaddress.ip_address(client_host)
    except ValueError:
        return False

    ranges = cidrs if cidrs is not None else get_trusted_cidrs()
    for cidr_str in ranges:
        try:
            network = ipaddress.ip_network(cidr_str, strict=False)
            if client_ip in network:
                return True
        except ValueError:
            continue

    return False


def extract_client_ip(request: Request) -> str:
    """Extract client IP, trusting forwarded headers ONLY if peer is a trusted proxy.

    Never blindly trusts arbitrary X-Forwarded-For or CF-Connecting-IP.
    """
    peer_ip = request.client.host if request.client else "127.0.0.1"

    if is_trusted_proxy(peer_ip):
        # 1. CF-Connecting-IP is authoritative when sent by trusted Cloudflare
        cf_ip = request.headers.get("cf-connecting-ip")
        if cf_ip and cf_ip.strip():
            return cf_ip.strip()

        # 2. X-Forwarded-For leftmost IP
        xff = request.headers.get("x-forwarded-for")
        if xff:
            first_ip = xff.split(",")[0].strip()
            if first_ip:
                return first_ip

    return peer_ip
