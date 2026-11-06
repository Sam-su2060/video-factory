"""Credential-free, pinned public HTTP acquisition. No browser or subrequests.

The API runs this module in a disposable process with a hard deadline, including
DNS. Socket timeouts alone cannot bound a blocked system resolver.
"""
import hashlib
from html.parser import HTMLParser
import http.client
import ipaddress
import json
import socket
import ssl
import sys
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

from .stages.research import validate_source_url
from .repository_sources import POLICY_VERSION as REPOSITORY_POLICY_VERSION, repository_publication

POLICY_VERSION = "public-pinned-v1"
MAX_BYTES = 512 * 1024
MAX_CHARS = 20000
MAX_REDIRECTS = 3


class SourceFetchError(Exception):
    """Only stable, non-sensitive codes cross the process boundary."""


def _domain_matches(host, domains):
    return any(host == domain or host.endswith("." + domain) for domain in domains)


def _checked_url(url, allowed_domains, excluded_domains):
    try:
        url = validate_source_url(url)
    except (ValueError, TypeError):
        raise SourceFetchError("unsafe_source_url") from None
    parts = urlsplit(url)
    if (allowed_domains and not _domain_matches(parts.hostname, allowed_domains)) or _domain_matches(parts.hostname, excluded_domains):
        raise SourceFetchError("excluded_source_host")
    path = quote(parts.path, safe="/%:@!$&'()*+,;=-._~")
    query = quote(parts.query, safe="/%?:@!$&'()*+,;=-._~")
    return urlunsplit((parts.scheme, parts.netloc, path, query, ""))


def resolve_public_address(host, port):
    """Validate every answer, then pin one numeric address; never resolve on connect."""
    answers = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    if not answers or len(answers) > 64:
        raise SourceFetchError("invalid_source_dns")
    checked = []
    for family, kind, protocol, _name, address in answers:
        if (family not in (socket.AF_INET, socket.AF_INET6) or kind != socket.SOCK_STREAM or
                not isinstance(address, tuple) or len(address) != (2 if family == socket.AF_INET else 4)):
            raise SourceFetchError("unsafe_source_dns")
        try:
            ip = ipaddress.ip_address(address[0])
        except ValueError:
            raise SourceFetchError("unsafe_source_dns") from None
        if (not ip.is_global or ip.is_multicast or ip.is_reserved or
                (family == socket.AF_INET) != (ip.version == 4) or
                (ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo or address[3]))):
            raise SourceFetchError("unsafe_source_dns")
        if address[1] != port:
            raise SourceFetchError("unsafe_source_dns")
        checked.append((family, str(ip)))
    return checked[0]


class PinnedConnection(http.client.HTTPConnection):
    def __init__(self, host, port, *, address, secure, timeout):
        super().__init__(host, port=port, timeout=timeout)
        self.address = address
        self.secure = secure
        self.tls_context = ssl.create_default_context() if secure else None

    def connect(self):
        family, ip = self.address
        sock = socket.socket(family, socket.SOCK_STREAM)
        try:
            sock.settimeout(self.timeout)
            sock.connect((ip, self.port) if family == socket.AF_INET else (ip, self.port, 0, 0))
            if ipaddress.ip_address(sock.getpeername()[0]) != ipaddress.ip_address(ip):
                raise SourceFetchError("source_peer_mismatch")
            if self.secure:
                sock = self.tls_context.wrap_socket(sock, server_hostname=self.host)
            self.sock = sock
        except BaseException:
            sock.close()
            raise


class _StaticText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.title = []
        self.in_title = False
        self.skip = None

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "template", "noscript"} and self.skip is None:
            self.skip = tag
        if tag == "title":
            self.in_title = True

    def handle_endtag(self, tag):
        if tag == self.skip:
            self.skip = None
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.skip is None:
            self.parts.append(data)
            if self.in_title:
                self.title.append(data)


def fetch_public_source(url, *, allowed_domains=(), excluded_domains=(), timeout=10):
    """Use only inside a hard-deadline caller; fetch text without executing HTML."""
    allowed_domains = [domain.strip().lower().rstrip(".") for domain in allowed_domains]
    excluded_domains = [domain.strip().lower().rstrip(".") for domain in excluded_domains]
    submitted = _checked_url(url, allowed_domains, excluded_domains)
    publication = repository_publication(submitted)
    current = _checked_url(publication["canonical_url"] if publication else submitted, allowed_domains, excluded_domains)
    requested, chain = current, []
    try:
        for hop in range(MAX_REDIRECTS + 1):
            if current in chain:
                raise SourceFetchError("source_redirect_loop")
            chain.append(current)
            parts = urlsplit(current)
            secure = parts.scheme == "https"
            port = 443 if secure else 80
            address = resolve_public_address(parts.hostname, port)
            connection = PinnedConnection(parts.hostname, port, address=address, secure=secure, timeout=timeout)
            try:
                path = urlunsplit(("", "", parts.path or "/", parts.query, ""))
                connection.request("GET", path, headers={
                    "User-Agent": "VideoFactory-SourceReader/1.0",
                    "Accept": "text/html,text/plain,application/xhtml+xml",
                    "Accept-Encoding": "identity", "Connection": "close",
                })
                response = connection.getresponse()
                if response.status in {301, 302, 303, 307, 308}:
                    location = response.getheader("Location")
                    if not location or hop >= MAX_REDIRECTS:
                        raise SourceFetchError("source_redirect_limit")
                    target = _checked_url(urljoin(current, location), allowed_domains, excluded_domains)
                    if secure and urlsplit(target).scheme != "https":
                        raise SourceFetchError("source_tls_downgrade")
                    current = target
                    continue
                if response.status != 200:
                    raise SourceFetchError("source_http_failure")
                if response.getheader("Content-Encoding", "identity").lower() not in {"", "identity"}:
                    raise SourceFetchError("source_content_encoding")
                media_type = response.headers.get_content_type()
                if not response.getheader("Content-Type") or media_type not in {"text/html", "application/xhtml+xml", "text/plain"}:
                    raise SourceFetchError("source_content_type")
                length = response.getheader("Content-Length")
                if length is not None and (not length.isdigit() or int(length) > MAX_BYTES):
                    raise SourceFetchError("source_body_limit")
                body = response.read(MAX_BYTES + 1)
                if len(body) > MAX_BYTES:
                    raise SourceFetchError("source_body_limit")
                charset = response.headers.get_content_charset() or "utf-8"
                text = body.decode(charset, errors="replace")
                title = ""
                if media_type != "text/plain":
                    parser = _StaticText()
                    parser.feed(text)
                    parser.close()
                    text = " ".join(" ".join(parser.parts).split())
                    title = " ".join(" ".join(parser.title).split())[:300]
                if len(text.strip()) < 40:
                    raise SourceFetchError("source_text_unavailable")
                if any(marker in (title + " " + text[:500]).lower() for marker in
                       ("verify you are human", "just a moment...", "access denied", "attention required!")):
                    raise SourceFetchError("source_access_challenge")
                result = {
                    "url": requested, "final_url": current, "redirect_chain": chain,
                    "requested_url": submitted, "source_content_type": media_type,
                    "network_policy": POLICY_VERSION, "subresources_fetched": 0,
                    "retrieval_method": "public_http_text", "title": title,
                    "body_sha256": hashlib.sha256(body).hexdigest(),
                    "text": text.strip()[:MAX_CHARS], "text_truncated": len(text.strip()) > MAX_CHARS,
                }
                if submitted != requested:
                    result["normalization_policy"] = REPOSITORY_POLICY_VERSION
                return result
            finally:
                connection.close()
    except SourceFetchError:
        raise
    except (OSError, http.client.HTTPException, ValueError, LookupError):
        raise SourceFetchError("source_network_failure") from None
    raise SourceFetchError("source_redirect_limit")


def main():
    try:
        raw = sys.stdin.read(8193)
        if len(raw) > 8192:
            raise SourceFetchError("invalid_fetch_request")
        request = json.loads(raw)
        if not isinstance(request, dict) or set(request) - {"url", "allowed_domains", "excluded_domains"}:
            raise SourceFetchError("invalid_fetch_request")
        policy = {}
        for key in ("allowed_domains", "excluded_domains"):
            values = request.get(key, [])
            if not isinstance(values, list) or len(values) > 64 or any(not isinstance(v, str) or not v or len(v) > 253 for v in values):
                raise SourceFetchError("invalid_fetch_request")
            policy[key] = values
        result = fetch_public_source(request.get("url"), **policy)
    except (ValueError, TypeError, SourceFetchError) as exc:
        code = str(exc) if isinstance(exc, SourceFetchError) else "invalid_fetch_request"
        print(json.dumps({"ok": False, "error": code}))
        return 2
    print(json.dumps({"ok": True, **result}, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
