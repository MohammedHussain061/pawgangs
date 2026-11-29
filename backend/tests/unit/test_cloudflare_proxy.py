"""Unit tests for Cloudflare trusted proxy IP extraction."""

from starlette.requests import Request

from app.infrastructure.cloudflare import extract_client_ip, is_trusted_proxy


def make_request(
    client_ip: str, headers: dict[str, str] | None = None
) -> Request:
    """Helper to create a dummy starlette Request with client scope and headers."""
    raw_headers = []
    if headers:
        for k, v in headers.items():
            raw_headers.append((k.lower().encode("latin-1"), v.encode("latin-1")))

    scope = {
        "type": "http",
        "client": (client_ip, 12345),
        "headers": raw_headers,
    }
    return Request(scope)


class TestCloudflareProxyValidation:
    def test_direct_client_untrusted(self):
        """Direct untrusted client IP must be returned, ignoring spoofed headers."""
        req = make_request(
            client_ip="203.0.113.195",
            headers={
                "X-Forwarded-For": "1.1.1.1",
                "CF-Connecting-IP": "8.8.8.8",
            },
        )
        assert is_trusted_proxy("203.0.113.195") is False
        assert extract_client_ip(req) == "203.0.113.195"

    def test_trusted_cloudflare_ipv4_cf_connecting_ip(self):
        """When peer is a trusted Cloudflare IPv4 address, CF-Connecting-IP is extracted."""
        # 173.245.48.50 is within official Cloudflare range 173.245.48.0/20
        cf_peer = "173.245.48.50"
        assert is_trusted_proxy(cf_peer) is True

        req = make_request(
            client_ip=cf_peer,
            headers={
                "CF-Connecting-IP": "198.51.100.42",
                "X-Forwarded-For": "198.51.100.42, 173.245.48.50",
            },
        )
        assert extract_client_ip(req) == "198.51.100.42"

    def test_trusted_cloudflare_ipv4_xff_fallback(self):
        """When peer is trusted and CF-Connecting-IP missing, first XFF IP is extracted."""
        cf_peer = "108.162.192.1"  # in 108.162.192.0/18
        assert is_trusted_proxy(cf_peer) is True

        req = make_request(
            client_ip=cf_peer,
            headers={
                "X-Forwarded-For": "203.0.113.55, 108.162.192.1",
            },
        )
        assert extract_client_ip(req) == "203.0.113.55"

    def test_trusted_cloudflare_ipv6(self):
        """When peer is a trusted Cloudflare IPv6 address, client IP is extracted."""
        # 2400:cb00::1 is within 2400:cb00::/32
        cf_peer = "2400:cb00::1"
        assert is_trusted_proxy(cf_peer) is True

        req = make_request(
            client_ip=cf_peer,
            headers={
                "CF-Connecting-IP": "192.0.2.1",
            },
        )
        assert extract_client_ip(req) == "192.0.2.1"

    def test_invalid_ip_handled_gracefully(self):
        """Malformed client IPs or headers do not raise exceptions."""
        assert is_trusted_proxy("not-an-ip") is False
        assert is_trusted_proxy("") is False
        req = make_request(client_ip="invalid-ip")
        assert extract_client_ip(req) == "invalid-ip"
