import asyncio
import socket
from unittest.mock import patch

import pytest
from core.services.collection import fetch_standard_bytes, standard_response, validate_fetch_url
from core.services.horizon import UnsafeURLError


def test_private_urls_always_blocked(settings):
    settings.DEBUG = True
    settings.DEV_FAKE_IP_HOSTS = {"127.0.0.1", "localhost", "169.254.169.254"}
    for url in (
        "http://127.0.0.1/x",
        "http://localhost/x",
        "http://169.254.169.254/latest/meta-data",
    ):
        with pytest.raises((UnsafeURLError, ValueError)):
            asyncio.run(validate_fetch_url(url))


def test_fake_ip_is_exact_opt_in_and_never_production(settings):
    settings.DEBUG = True
    settings.DEV_FAKE_IP_HOSTS = {"example.org"}
    answer = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("198.18.0.60", 443))]
    with (
        patch(
            "core.services.collection.validate_public_http_url",
            side_effect=UnsafeURLError("reserved"),
        ),
        patch("core.services.collection.socket.getaddrinfo", return_value=answer),
    ):
        asyncio.run(validate_fetch_url("https://example.org/feed"))
        with pytest.raises(UnsafeURLError):
            asyncio.run(validate_fetch_url("https://other.example/feed"))
        settings.DEBUG = False
        with pytest.raises(UnsafeURLError):
            asyncio.run(validate_fetch_url("https://example.org/feed"))


def test_standard_client_validates_every_redirect_before_request(settings):
    from unittest.mock import AsyncMock

    with (
        patch("core.services.collection.validate_fetch_url", new_callable=AsyncMock) as validate,
        patch(
            "core.services.collection.standard_response",
            return_value=(None, "http://127.0.0.1/private"),
        ) as request,
    ):
        validate.side_effect = [None, UnsafeURLError("private")]
        with pytest.raises(UnsafeURLError):
            asyncio.run(fetch_standard_bytes("https://example.org/feed"))
        assert request.call_count == 1
        assert validate.await_args_list[1].args[0] == "http://127.0.0.1/private"


def test_standard_client_enforces_response_size():
    from unittest.mock import MagicMock

    response = MagicMock()
    response.__enter__.return_value = response
    response.read1.return_value = b"x" * 65_536
    with patch("core.services.collection.urllib.request.build_opener") as opener:
        opener.return_value.open.return_value = response
        with pytest.raises(ValueError, match="source_too_large"):
            standard_response("https://example.org/feed")
        assert response.read1.call_count == 77


def test_standard_client_checks_total_time_between_chunks():
    from unittest.mock import MagicMock

    response = MagicMock()
    response.__enter__.return_value = response
    with (
        patch("core.services.collection.urllib.request.build_opener") as opener,
        patch("core.services.collection.time.monotonic", side_effect=[0, 19]),
    ):
        opener.return_value.open.return_value = response
        with pytest.raises(TimeoutError, match="source_total_read_timeout"):
            standard_response("https://example.org/feed")
        response.read1.assert_not_called()
