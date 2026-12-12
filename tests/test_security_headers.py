"""Browser protection headers on every response (see add_security_headers)."""
import base64
import hashlib
import re

import pytest
from fastapi.testclient import TestClient

import backend.main
from backend.main import app

client = TestClient(app)


def test_every_response_gets_the_basic_protections():
    for path in ["/", "/history", "/signin", "/healthz", "/jobs/no-such-job", "/docs"]:
        headers = client.get(path).headers
        assert headers["x-content-type-options"] == "nosniff", path
        assert headers["x-frame-options"] == "DENY", path
        assert headers["referrer-policy"] == "no-referrer", path
        assert headers["strict-transport-security"] == "max-age=31536000", path


def test_errors_get_them_too():
    response = client.post("/analyze-poses", content=b"not json")

    assert response.status_code == 422
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["content-security-policy"] == backend.main.API_CSP


def test_api_answers_may_not_load_anything():
    assert client.get("/healthz").headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"


@pytest.mark.parametrize("path", ["/", "/history", "/signin"])
def test_pages_may_only_run_their_own_script_and_style(path):
    response = client.get(path)
    policy = response.headers["content-security-policy"]
    page = response.text

    # Work out the hashes again here, the way a browser does, from the page as served.
    for tag in ["script", "style"]:
        blocks = re.findall(rf"<{tag}>(.*?)</{tag}>", page, re.DOTALL)
        assert len(blocks) == 1
        digest = base64.b64encode(hashlib.sha256(blocks[0].encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{digest}'" in policy
    assert "unsafe-inline" not in policy
    assert "connect-src 'self'" in policy  # it may still ask this server for results
    assert "frame-ancestors 'none'" in policy


def test_docs_pages_keep_working():
    # Swagger UI needs a CDN and inline scripts, so the docs get no CSP.
    assert "content-security-policy" not in client.get("/docs").headers
