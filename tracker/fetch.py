"""A small, polite and distrustful HTTP client.

Only https, redirects only within the same host, and every response has a size
limit. The User-Agent is deliberately generic: it identifies the program, never
a person.
"""

import gzip
import io
import time
import urllib.error
import urllib.parse
import urllib.request

USER_AGENT = "PoGoNewsTracker/1.0 (news aggregator; fetches twice a day)"
DEFAULT_MAX_BYTES = 10 * 1024 * 1024


class SameHostRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        before = urllib.parse.urlsplit(req.full_url)
        after = urllib.parse.urlsplit(newurl)
        if after.scheme != "https" or after.netloc.lower() != before.netloc.lower():
            raise urllib.error.HTTPError(
                req.full_url, code, "redirect to another address refused", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(SameHostRedirects)


class Fetcher:
    def __init__(self, delay=2.0, timeout=45, retries=1):
        self.delay = delay
        self.timeout = timeout
        self.retries = retries
        self._last = {}

    def get(self, url: str, max_bytes: int = DEFAULT_MAX_BYTES, headers=None) -> bytes:
        if not url.startswith("https://"):
            raise ValueError(f"only https addresses are fetched: {url}")
        host = urllib.parse.urlsplit(url).netloc
        error = None
        for attempt in range(self.retries + 1):
            wait = self._last.get(host, 0) + self.delay * (1 + attempt * 4) - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            try:
                return self._get_once(url, max_bytes, headers)
            except urllib.error.HTTPError as exc:
                # A refusal is an answer; asking again would not be polite.
                if exc.code < 500:
                    raise
                error = exc
            except OSError as exc:
                error = exc
            finally:
                self._last[host] = time.monotonic()
        raise error

    def get_text(self, url: str, max_bytes: int = DEFAULT_MAX_BYTES) -> str:
        return self.get(url, max_bytes).decode("utf-8", "replace")

    def _get_once(self, url, max_bytes, headers=None):
        # Extra headers can carry keys; redirects never leave the host they are meant for.
        request = urllib.request.Request(
            url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip", **(headers or {})}
        )
        with _opener.open(request, timeout=self.timeout) as response:
            body = response.read(max_bytes + 1)
            if response.headers.get("Content-Encoding") == "gzip":
                # The limit applies again after unpacking.
                body = gzip.GzipFile(fileobj=io.BytesIO(body)).read(max_bytes + 1)
        if len(body) > max_bytes:
            raise ValueError(f"response larger than {max_bytes} bytes: {url}")
        return body
