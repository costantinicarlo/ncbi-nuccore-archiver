from email.message import Message
from urllib.error import HTTPError

from ncbi_nuccore_archiver.entrez_client import EntrezClient
from ncbi_nuccore_archiver.models import HttpResponse


def test_client_adds_identity_and_redacts_api_key() -> None:
    requests = []

    def transport(request, timeout):
        requests.append(request)
        return HttpResponse(b"{}", 200, "application/json", request.full_url)

    client = EntrezClient(email="researcher@example.org", tool="test-tool", api_key="secret", transport=transport, monotonic=lambda: 1.0)
    response = client.esearch(db="nuccore", term="MW179559")
    assert "email=researcher%40example.org" in response.url
    assert "tool=test-tool" in response.url
    assert "secret" not in client.public_url(response.url)


def test_client_retries_429_and_server_errors() -> None:
    attempts = []
    delays = []

    def transport(request, timeout):
        attempts.append(request)
        if len(attempts) < 3:
            headers = Message()
            code = 429 if len(attempts) == 1 else 503
            raise HTTPError(request.full_url, code, "retry", headers, None)
        return HttpResponse(b"ok", 200, "text/plain", request.full_url)

    client = EntrezClient(transport=transport, sleep=delays.append, monotonic=lambda: 1.0)
    assert client.esearch(db="nuccore", term="x").content == b"ok"
    assert len(attempts) == 3
    assert delays == [1, 2]
