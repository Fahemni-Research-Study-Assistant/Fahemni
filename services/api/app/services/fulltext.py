"""HTTPS acquisition pinned to a validated public destination, including redirects."""
import asyncio
import http.client
import ipaddress
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit, urljoin

from app.services.pdf_validator import MAX_FILE_SIZE, validate_pdf


ACQUISITION_TIMEOUT = 30


def _public_address(value):
    address = ipaddress.ip_address(value)
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        return _public_address(address.ipv4_mapped)
    return address.is_global and not any((
        address.is_multicast, address.is_reserved, address.is_unspecified,
        address.is_loopback, address.is_link_local, address.is_private,
    ))


def _remaining(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError('Full-text acquisition deadline exceeded')
    return remaining


def _resolve(url):
    parsed = urlsplit(url)
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.port not in (None, 443)
            or any(ord(c) < 33 for c in url)):
        raise ValueError('A public HTTPS URL on port 443 is required')
    addresses = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
    if not addresses or any(not _public_address(a[4][0]) for a in addresses):
        raise ValueError('URL must resolve only to public IP addresses')
    return parsed, addresses[0]


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, address):
        super().__init__(host, timeout=15, context=ssl.create_default_context())
        self.address = address
        self._active_socket = None
        self._expired = threading.Event()

    def abort(self):
        self._expired.set()
        sock = self._active_socket
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            sock.close()

    def _check_deadline(self):
        if self._expired.is_set():
            raise TimeoutError('Full-text acquisition deadline exceeded')

    def connect(self):
        family, kind, proto, _, destination = self.address
        sock = socket.socket(family, kind, proto)
        self._active_socket = sock
        sock.settimeout(self.timeout)
        try:
            # Use the validated sockaddr directly: no second DNS lookup or proxy.
            self._check_deadline()
            sock.connect(destination)
            if not _public_address(sock.getpeername()[0]):
                raise ValueError('Connection destination is not public')
            self.sock = self._context.wrap_socket(
                sock, server_hostname=self.host, do_handshake_on_connect=False)
            self._active_socket = self.sock
            self._check_deadline()
            self.sock.do_handshake()
        except BaseException:
            self.abort()
            raise


def _request(url, download):
    deadline = time.monotonic() + ACQUISITION_TIMEOUT
    for _ in range(6):
        _remaining(deadline)
        parsed, address = _resolve(url)
        remaining = _remaining(deadline)
        connection = _PinnedHTTPS(parsed.hostname, address)
        connection.timeout = min(15, remaining)
        timer = threading.Timer(remaining, connection.abort)
        timer.daemon = True
        timer.start()
        try:
            target = parsed.path or '/'
            if parsed.query:
                target += '?' + parsed.query
            connection.request('GET' if download else 'HEAD', target,
                               headers={'Accept': 'application/pdf', 'Accept-Encoding': 'identity'})
            response = connection.getresponse()
            _remaining(deadline)
            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader('Location')
                if not location:
                    raise ValueError('Redirect has no destination')
                url = urljoin(url, location)
                continue
            status = ('restricted' if response.status in (401, 403) else
                      'unavailable' if response.status in (404, 410) else
                      'accessible' if response.status == 200 and
                      'application/pdf' in response.getheader('Content-Type', '').lower()
                      else 'unknown')
            if not download:
                return {'status': status, 'url': url}
            if response.status != 200:
                raise ValueError('Full text is not accessible')
            length = response.getheader('Content-Length')
            if length is not None:
                if not length.isascii() or not length.isdecimal():
                    raise http.client.HTTPException('Invalid upstream Content-Length')
                length = int(length)
            if length is not None and length > MAX_FILE_SIZE:
                raise ValueError('PDF exceeds the 25 MB limit.')
            data = response.read(MAX_FILE_SIZE + 1)
            if len(data) > MAX_FILE_SIZE:
                raise ValueError('PDF exceeds the 25 MB limit.')
            _remaining(deadline)
            if length is not None and len(data) != length:
                raise http.client.IncompleteRead(data, length - len(data))
            validate_pdf(data)
            return data
        finally:
            timer.cancel()
            connection.close()
    raise ValueError('Too many full-text redirects')


async def check_fulltext(url):
    return await asyncio.wait_for(asyncio.to_thread(_request, url, False), ACQUISITION_TIMEOUT)


async def acquire_pdf(url):
    return await asyncio.wait_for(asyncio.to_thread(_request, url, True), ACQUISITION_TIMEOUT)
