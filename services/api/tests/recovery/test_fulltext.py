import socket
from unittest.mock import Mock
import pytest
from app.services import fulltext

PUBLIC = (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 443))


@pytest.mark.parametrize('url', ['http://example.org/a', 'https://user@example.org/a',
                                    'https://example.org:444/a', 'https://127.0.0.1/a'])
def test_unsafe_destination(monkeypatch, url):
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *a, **k: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', 443))])
    with pytest.raises(ValueError):
        fulltext._resolve(url)


def test_connection_pins_validated_address_and_tls_hostname(monkeypatch):
    sock = Mock()
    sock.getpeername.return_value = ('93.184.216.34', 443)
    monkeypatch.setattr(socket, 'socket', Mock(return_value=sock))
    connection = fulltext._PinnedHTTPS('example.org', PUBLIC)
    context = Mock()
    connection._context = context
    connection.connect()
    sock.connect.assert_called_once_with(PUBLIC[4])
    context.wrap_socket.assert_called_once_with(sock, server_hostname='example.org', do_handshake_on_connect=False)


def test_redirect_to_private_is_blocked(monkeypatch):
    def resolve(host, *args, **kwargs):
        return [PUBLIC if host == 'example.org' else
                (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('169.254.169.254', 443))]
    monkeypatch.setattr(socket, 'getaddrinfo', resolve)
    conn = Mock()
    conn.getresponse.return_value.status = 302
    conn.getresponse.return_value.getheader.return_value = 'https://internal/latest'
    factory = Mock(return_value=conn)
    monkeypatch.setattr(fulltext, '_PinnedHTTPS', factory)
    with pytest.raises(ValueError):
        fulltext._request('https://example.org/pdf', True)
    assert factory.call_count == 1


def test_download_size_limit(monkeypatch):
    monkeypatch.setattr(fulltext, '_resolve', lambda url: (fulltext.urlsplit(url), PUBLIC))
    conn = Mock()
    response = conn.getresponse.return_value
    response.status = 200
    response.getheader.side_effect = lambda name, default=None: {
        'Content-Type': 'application/pdf', 'Content-Length': str(fulltext.MAX_FILE_SIZE + 1)
    }.get(name, default)
    monkeypatch.setattr(fulltext, '_PinnedHTTPS', lambda *args: conn)
    with pytest.raises(ValueError, match='25 MB'):
        fulltext._request('https://example.org/pdf', True)
    response.read.assert_not_called()


def test_download_without_length_is_bounded(monkeypatch):
    monkeypatch.setattr(fulltext, '_resolve', lambda url: (fulltext.urlsplit(url), PUBLIC))
    monkeypatch.setattr(fulltext, 'MAX_FILE_SIZE', 10)
    conn = Mock()
    response = conn.getresponse.return_value
    response.status = 200
    response.getheader.side_effect = lambda name, default=None: (
        'application/pdf' if name == 'Content-Type' else default)
    response.read.return_value = b'x' * 11
    monkeypatch.setattr(fulltext, '_PinnedHTTPS', lambda *args: conn)
    with pytest.raises(ValueError, match='25 MB'):
        fulltext._request('https://example.org/pdf', True)
    response.read.assert_called_once_with(11)


def test_access_and_acquisition_use_same_transport(monkeypatch):
    from pathlib import Path
    data = (Path(__file__).parents[1] / 'fixtures/sample_single_page.pdf').read_bytes()
    monkeypatch.setattr(fulltext, '_resolve', lambda url: (fulltext.urlsplit(url), PUBLIC))
    conn = Mock()
    response = conn.getresponse.return_value
    response.status = 200
    response.getheader.side_effect = lambda name, default=None: (
        'application/pdf' if name == 'Content-Type' else default)
    response.read.return_value = data
    monkeypatch.setattr(fulltext, '_PinnedHTTPS', lambda *args: conn)
    assert fulltext._request('https://example.org/pdf', False)['status'] == 'accessible'
    assert fulltext._request('https://example.org/pdf', True) == data


@pytest.mark.parametrize('address', [
    '224.0.0.1', '239.255.255.255', '240.0.0.1', '0.0.0.0', '127.0.0.1',
    '169.254.1.1', '10.0.0.1', '100.64.0.1', 'ff02::1', '::', '::1',
    'fe80::1', 'fc00::1', '2001:db8::1', '::ffff:224.0.0.1',
    '::ffff:240.0.0.1', '::ffff:0.0.0.0', '::ffff:127.0.0.1',
    '::ffff:169.254.1.1', '::ffff:10.0.0.1',
])
def test_explicit_address_exclusions(monkeypatch, address):
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *a, **k: [
        (*PUBLIC[:4], (address, 443))])
    with pytest.raises(ValueError, match='public'):
        fulltext._resolve('https://example.org/pdf')


@pytest.mark.parametrize('address', ['93.184.216.34', '2606:4700:4700::1111',
                                     '::ffff:93.184.216.34'])
def test_public_addresses(address):
    assert fulltext._public_address(address)


@pytest.mark.parametrize('length', ['invalid', '-1', '1, 1', '100'])
def test_invalid_or_incomplete_content_length(monkeypatch, length):
    monkeypatch.setattr(fulltext, '_resolve', lambda url: (fulltext.urlsplit(url), PUBLIC))
    conn = Mock()
    response = conn.getresponse.return_value
    response.status = 200
    response.getheader.side_effect = lambda name, default=None: {
        'Content-Type': 'application/pdf', 'Content-Length': length,
    }.get(name, default)
    response.read.return_value = b'partial'
    monkeypatch.setattr(fulltext, '_PinnedHTTPS', lambda *args: conn)
    with pytest.raises(fulltext.http.client.HTTPException):
        fulltext._request('https://example.org/pdf', True)
    conn.close.assert_called_once()


def test_redirects_share_deadline(monkeypatch):
    now = [0]
    monkeypatch.setattr(fulltext.time, 'monotonic', lambda: now[0])
    monkeypatch.setattr(fulltext, '_resolve', lambda url: (fulltext.urlsplit(url), PUBLIC))
    conn = Mock()
    response = conn.getresponse.return_value
    response.status = 302
    def location(name):
        now[0] += fulltext.ACQUISITION_TIMEOUT
        return 'https://example.org/next'
    response.getheader.side_effect = location
    monkeypatch.setattr(fulltext, '_PinnedHTTPS', lambda *args: conn)
    with pytest.raises(TimeoutError):
        fulltext._request('https://example.org/pdf', True)
    assert conn.request.call_count == 1


def test_watchdog_interrupts_stalled_socket():
    import threading
    import time
    left, right = socket.socketpair()
    conn = fulltext._PinnedHTTPS('example.org', PUBLIC)
    conn._active_socket = left
    timer = threading.Timer(0.05, conn.abort)
    timer.start()
    started = time.monotonic()
    try:
        assert left.recv(1) == b''
        assert time.monotonic() - started < 1
        with pytest.raises(TimeoutError):
            conn._check_deadline()
    finally:
        timer.join()
        left.close()
        right.close()


def test_dns_wait_is_bounded(monkeypatch):
    import asyncio
    import threading
    release = threading.Event()
    monkeypatch.setattr(fulltext, 'ACQUISITION_TIMEOUT', 0.05)
    monkeypatch.setattr(fulltext, '_resolve', lambda url: (
        release.wait(1) or fulltext.urlsplit(url), PUBLIC))
    async def run():
        try:
            with pytest.raises(TimeoutError):
                await fulltext.acquire_pdf('https://example.org/pdf')
        finally:
            release.set()
    asyncio.run(run())
