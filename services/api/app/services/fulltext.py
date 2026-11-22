
import ipaddress
import socket
from urllib.parse import urlparse

import httpx


def _validate_public_url(url: str) -> None:
    """Reject non-HTTPS URLs and non-public destinations."""
    parsed = urlparse(url)
    hostname = parsed.hostname

    if (
        parsed.scheme != "https"
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise ValueError("A public HTTPS URL is required")

    if hostname == "localhost" or hostname.endswith(".localhost"):
        raise ValueError("Localhost URLs are not allowed")

    try:
        ip = ipaddress.ip_address(hostname)
    except ValueError:
        pass
    else:
        if not ip.is_global:
            raise ValueError("Private IP addresses are not allowed")

    try:
        addresses = socket.getaddrinfo(
            hostname,
            parsed.port or 443,
            type=socket.SOCK_STREAM,
        )
    except OSError as exc:
        raise ValueError("Could not resolve URL hostname") from exc

    if not addresses or any(
        not ipaddress.ip_address(address[4][0]).is_global
        for address in addresses
    ):
        raise ValueError("URL must resolve to public IP addresses")


        rais
def _validate_public_url(url: str) -> None:
    """Reject non-HTTPS URLs and non-public destinations."""
    parsed = urlparse(url)
    hostname = parsed.hostname

    if (
        parsed.scheme != "https"
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise ValueError("A public HTTPS URL is required")

    if hostname == "localhost" or hostname.endswith(".localhost"):
        raise ValueError("Localhost URLs are not allowed")

    try:
        ip = ipaddress.ip_address(hostname)
    except ValueError:
        pass
    else:
        if not ip.is_global:
            raise ValueError("Private IP addresses are not allowed")

    try:
        addresses = socket.getaddrinfo(
            hostname,
            parsed.port or 443,
            type=socket.SOCK_STREAM,
        )
    except OSError as exc:
        raise ValueError("Could not resolve URL hostname") from exc

    if not addresses or any(
        not ipaddress.ip_address(address[4][0]).is_global
        for address in addresses
    ):
        raise ValueError("URL must resolve to public IP addresses")

async def check_fulltext(url: str) -> dict:
    """Check whether a public URL appears to provide a PDF."""

    _validate_public_url(url)

    try:
        async with httpx.AsyncClient(
            timeout=10.0,
            follow_redirects=False,
        ) as client:
            response = await client.head(url)

    except httpx.RequestError:
        return {"status": "unknown", "url": url}

    if response.status_code in (401, 403):
        status = "restricted"
    elif response.status_code in (404, 410):
        status = "unavailable"
    elif response.status_code == 200:
        content_type = response.headers.get("content-type", "").lower()
        status = (
            "accessible"
            if "application/pdf" in content_type
            else "unknown"
        )
    else:
        status = "unknown"

    return {"status": status, "url": url}

