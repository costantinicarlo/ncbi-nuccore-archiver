"""Courteous NCBI Entrez E-utilities client."""

from __future__ import annotations

import json
import socket
import ssl
import time
from typing import Callable, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .logging import redact_url
from .models import HttpResponse, Resolution

EUTILS_BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"


class EntrezClient:
    def __init__(
        self,
        *,
        email: str = "",
        tool: str = "ncbi-nuccore-archiver",
        api_key: str = "",
        timeout: float = 60,
        retries: int = 4,
        transport: Callable[[Request, float], HttpResponse] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.email = email
        self.tool = tool
        self.api_key = api_key
        self.timeout = timeout
        self.retries = retries
        self.transport = transport or self._urlopen
        self.sleep = sleep
        self.monotonic = monotonic
        self._last_request = 0.0

    def _urlopen(self, request: Request, timeout: float) -> HttpResponse:
        with urlopen(request, timeout=timeout) as response:
            return HttpResponse(
                content=response.read(),
                status=response.status,
                content_type=response.headers.get_content_type(),
                url=response.geturl(),
            )

    def _throttle(self) -> None:
        interval = 0.1 if self.api_key else 0.34
        delay = interval - (self.monotonic() - self._last_request)
        if self._last_request and delay > 0:
            self.sleep(delay)

    def get(self, endpoint: str, params: Mapping[str, object]) -> HttpResponse:
        query = {key: str(value) for key, value in params.items() if value not in (None, "")}
        query["tool"] = self.tool
        if self.email:
            query["email"] = self.email
        if self.api_key:
            query["api_key"] = self.api_key
        url = f"{EUTILS_BASE}/{endpoint}?{urlencode(query)}"
        request = Request(url, headers={"User-Agent": f"{self.tool}/0.1"})
        for attempt in range(1, self.retries + 1):
            self._throttle()
            try:
                response = self.transport(request, self.timeout)
                self._last_request = self.monotonic()
                return response
            except HTTPError as exc:
                retryable = exc.code == 429 or 500 <= exc.code < 600
                if not retryable or attempt == self.retries:
                    from .exceptions import RetrievalError

                    raise RetrievalError(f"Entrez HTTP {exc.code} for {redact_url(request.full_url)}") from exc
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                delay = float(retry_after) if retry_after and retry_after.isdigit() else min(16, 2 ** (attempt - 1))
            except (URLError, TimeoutError, socket.timeout, ssl.SSLError) as exc:
                if attempt == self.retries:
                    from .exceptions import RetrievalError

                    raise RetrievalError(f"Entrez request failed for {redact_url(request.full_url)}") from exc
                delay = min(16, 2 ** (attempt - 1))
            self.sleep(delay)
        raise RuntimeError("Entrez request retry loop exhausted")

    def esearch(self, **params: object) -> HttpResponse:
        return self.get("esearch.fcgi", params)

    def esummary(self, **params: object) -> HttpResponse:
        return self.get("esummary.fcgi", params)

    def efetch(self, **params: object) -> HttpResponse:
        return self.get("efetch.fcgi", params)

    def elink(self, **params: object) -> HttpResponse:
        return self.get("elink.fcgi", params)

    @staticmethod
    def json(response: HttpResponse) -> object:
        return json.loads(response.content.decode("utf-8"))

    @staticmethod
    def public_url(url: str) -> str:
        return redact_url(url)


def resolve_accession(client: EntrezClient, requested_accession: str) -> Resolution:
    search_term = f"{requested_accession}[Accession]"
    search_acc = client.esearch(
        db="nuccore",
        term=search_term,
        retmode="json",
        idtype="acc",
        retmax=20,
    )
    payload = EntrezClient.json(search_acc)
    result = payload.get("esearchresult", {}) if isinstance(payload, dict) else {}
    idlist = result.get("idlist", [])
    count = int(result.get("count", len(idlist) if isinstance(idlist, list) else 0))
    if not isinstance(idlist, list) or len(idlist) != 1 or count != 1:
        from .exceptions import ResolutionError

        raise ResolutionError(f"{requested_accession} resolved to {count} nuccore records")
    resolved = str(idlist[0]).upper()
    search_uid = client.esearch(
        db="nuccore",
        term=search_term,
        retmode="json",
        retmax=20,
    )
    uid_payload = EntrezClient.json(search_uid)
    uid_result = uid_payload.get("esearchresult", {}) if isinstance(uid_payload, dict) else {}
    uid_list = uid_result.get("idlist", [])
    if not isinstance(uid_list, list) or len(uid_list) != 1:
        from .exceptions import ResolutionError

        raise ResolutionError(f"{requested_accession} did not resolve to one Entrez UID")
    base = resolved.rsplit(".", 1)[0] if "." in resolved else resolved
    return Resolution(
        requested_accession=requested_accession,
        resolved_accession_version=resolved,
        base_accession=base,
        uid=str(uid_list[0]),
        query=search_term,
        count=count,
        raw_search=search_acc.content,
    )


def search_nuccore_query(client: EntrezClient, term: str, batch_size: int) -> tuple[list[str], list[HttpResponse]]:
    first = client.esearch(
        db="nuccore",
        term=term,
        retmode="json",
        idtype="acc",
        retmax=batch_size,
        retstart=0,
    )
    responses = [first]
    payload = EntrezClient.json(first)
    result = payload.get("esearchresult", {}) if isinstance(payload, dict) else {}
    count = int(result.get("count", 0))
    ids = [str(item).upper() for item in result.get("idlist", [])]
    for retstart in range(batch_size, count, batch_size):
        response = client.esearch(
            db="nuccore",
            term=term,
            retmode="json",
            idtype="acc",
            retmax=batch_size,
            retstart=retstart,
        )
        responses.append(response)
        page = EntrezClient.json(response)
        page_result = page.get("esearchresult", {}) if isinstance(page, dict) else {}
        ids.extend(str(item).upper() for item in page_result.get("idlist", []))
    return ids, responses
