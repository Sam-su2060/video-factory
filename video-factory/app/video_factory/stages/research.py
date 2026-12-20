"""Bounded source snapshots and exact-excerpt provenance, not factual certification.

All network/provider work stays in the caller. URL checks here are structural;
they are not DNS/redirect/subresource enforcement or an SSRF-safe fetch boundary.
"""
import hashlib
import ipaddress
import json
import re
from urllib.parse import parse_qsl, urlsplit, urlunsplit

from ..repository_sources import POLICY_VERSION as REPOSITORY_POLICY_VERSION
from ..repository_sources import eligible_repository_publication, repository_publication
from ..claims import claim_id_for_text, compact_claim_catalog, validate_claim_ids
from .critic import naming_passages, unsupported_claim_numbers


# Conservative editorial-owner groups. Unmapped sites remain review-only. Parent
# organizations share an ID so two domains from one vendor cannot corroborate.
# Hosted content needs the separate project/publication policy below.
DEFAULT_SOURCE_OWNERS = {
    "python.org": "psf", "go.dev": "google", "rust-lang.org": "rust-foundation",
    "nodejs.org": "openjs", "developer.mozilla.org": "mozilla",
    "typescriptlang.org": "microsoft", "docs.oracle.com": "oracle", "openjdk.org": "oracle",
    "kubernetes.io": "linux-foundation", "cncf.io": "linux-foundation",
    "docs.docker.com": "docker", "cloud.google.com": "google", "sre.google": "google",
    "docs.aws.amazon.com": "amazon", "learn.microsoft.com": "microsoft",
    "developer.hashicorp.com": "ibm", "docs.redhat.com": "ibm",
    "docs.kernel.org": "linux-foundation", "kernel.org": "linux-foundation",
    "postgresql.org": "postgresql", "redis.io": "redis", "nginx.org": "f5",
    "kafka.apache.org": "apache", "etcd.io": "linux-foundation",
    "prometheus.io": "linux-foundation", "grafana.com": "grafana-labs",
    "opentelemetry.io": "linux-foundation", "datatracker.ietf.org": "ietf",
    "rfc-editor.org": "ietf", "w3.org": "w3c", "nist.gov": "us-government",
    "owasp.org": "owasp", "iso.org": "iso", "pytorch.org": "linux-foundation",
    "tensorflow.org": "google", "openai.com": "openai", "anthropic.com": "anthropic",
    "ai.google.dev": "google", "blog.google": "google", "deepmind.google": "google", "research.google": "google",
    "platform.openai.com": "openai", "cdn.openai.com": "openai", "docs.anthropic.com": "anthropic",
    "ai.meta.com": "meta", "llama.com": "meta", "mistral.ai": "mistral", "docs.mistral.ai": "mistral",
    "x.ai": "xai", "docs.x.ai": "xai", "deepseek.com": "deepseek", "api-docs.deepseek.com": "deepseek",
    "debian.org": "debian", "ubuntu.com": "canonical", "systemd.io": "systemd",
    "freedesktop.org": "freedesktop", "ffmpeg.org": "ffmpeg", "remotion.dev": "remotion",
    "react.dev": "meta", "sqlite.org": "sqlite", "duckdb.org": "duckdb",
    "clickhouse.com": "clickhouse", "cloudflare.com": "cloudflare", "tailscale.com": "tailscale",
    "helm.sh": "linux-foundation", "argoproj.io": "linux-foundation",
    "istio.io": "linux-foundation", "envoyproxy.io": "linux-foundation",
    "containerd.io": "linux-foundation",
    "podman.io": "ibm", "terraform.io": "ibm", "ansible.com": "ibm",
    "docs.github.com": "microsoft", "github.blog": "microsoft", "azure.microsoft.com": "microsoft",
    "aws.amazon.com": "amazon", "vercel.com": "vercel", "nextjs.org": "vercel",
    "supabase.com": "supabase", "stripe.com": "stripe", "docs.stripe.com": "stripe",
    "modelcontextprotocol.io": "anthropic", "langchain.com": "langchain", "n8n.io": "n8n",
    "artificialanalysis.ai": "artificial-analysis", "lmarena.ai": "lmarena",
    "redwoodresearch.org": "redwood-research", "wiz.io": "wiz",
    "cisa.gov": "us-government", "nvd.nist.gov": "us-government",
    "9to5google.com": "9to5media", "arstechnica.com": "conde-nast",
    "theverge.com": "vox-media", "techcrunch.com": "techcrunch",
    # Everyday technology, science, money and safety topics.
    "apple.com": "apple", "support.google.com": "google", "android.com": "google", "samsung.com": "samsung",
    "intel.com": "intel", "qualcomm.com": "qualcomm", "nvidia.com": "nvidia", "amd.com": "amd",
    "tp-link.com": "tp-link", "netgear.com": "netgear", "wi-fi.org": "wi-fi-alliance", "bluetooth.com": "bluetooth-sig",
    "usb.org": "usb-if", "ieee.org": "ieee", "batteryuniversity.com": "cadex",
    "emvco.com": "emvco", "visa.com": "visa", "mastercard.com": "mastercard", "uspaymentsforum.org": "us-payments-forum",
    "gov": "us-government", "gov.uk": "uk-government", "europa.eu": "european-union",
    "energy.gov": "us-government", "nih.gov": "us-government", "cdc.gov": "us-government", "fda.gov": "us-government",
    "nasa.gov": "us-government", "noaa.gov": "us-government", "fcc.gov": "us-government", "ftc.gov": "us-government",
    "fbi.gov": "us-government", "ic3.gov": "us-government", "federalreserve.gov": "us-government",
    "consumerfinance.gov": "us-government", "ncsc.gov.uk": "uk-government", "who.int": "who", "nhs.uk": "uk-government",
    "nature.com": "springer-nature", "scientificamerican.com": "springer-nature", "sciencedirect.com": "elsevier",
    "britannica.com": "britannica", "wikipedia.org": "wikimedia", "mayoclinic.org": "mayo-clinic",
    "reuters.com": "reuters", "apnews.com": "associated-press", "bbc.com": "bbc", "bbc.co.uk": "bbc", "npr.org": "npr",
    "wired.com": "conde-nast", "cnet.com": "ziff-davis", "pcmag.com": "ziff-davis", "zdnet.com": "ziff-davis",
    "tomsguide.com": "future", "tomshardware.com": "future", "techradar.com": "future",
    "howtogeek.com": "valnet", "androidpolice.com": "valnet", "androidauthority.com": "authority-media",
    "consumerreports.org": "consumer-reports", "ifixit.com": "ifixit", "rtings.com": "rtings",
}
HOSTED_CONTENT_DOMAINS = (
    "github.com", "raw.githubusercontent.com", "github.io", "gitlab.com", "huggingface.co", "arxiv.org",
    "medium.com", "substack.com", "wordpress.com", "blogspot.com", "readthedocs.io",
)
RETRIEVAL_METHODS = {"tavily_raw_content", "jina_reader", "public_http_text"}
MAX_SNAPSHOT_CHARS = 20000
MAX_CLAIMS = 24
MAX_SUPPORTS = 12


def _sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _matches(host, domains):
    return any(host == domain or host.endswith("." + domain) for domain in domains)


def validate_source_url(value):
    """Canonical public-page URL syntax; deliberately does not perform a fetch."""
    if not isinstance(value, str) or len(value) > 2048 or "\\" in value or any(c.isspace() or ord(c) < 32 for c in value):
        raise ValueError("Invalid research source URL")
    try:
        parsed = urlsplit(value)
        host = (parsed.hostname or "").rstrip(".").encode("idna").decode("ascii").lower()
        port = parsed.port
    except (ValueError, UnicodeError) as exc:
        raise ValueError("Invalid research source URL") from exc
    if parsed.scheme not in {"http", "https"} or not host or parsed.username is not None or parsed.password is not None:
        raise ValueError("Research sources require unauthenticated HTTP(S) URLs")
    if port not in (None, 443 if parsed.scheme == "https" else 80):
        raise ValueError("Nonstandard research source port")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if "." not in host or re.fullmatch(r"(?:0x[0-9a-f]+|[0-9]+)(?:\.(?:0x[0-9a-f]+|[0-9]+))*", host) or not all(
            re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", label) for label in host.split(".")
        ) or _matches(host, ("localhost", "local", "internal", "home", "onion")):
            raise ValueError("Invalid public research source host")
    else:
        if not address.is_global or address.is_multicast or address.is_reserved:
            raise ValueError("Research source address is not public")
        if isinstance(address, ipaddress.IPv6Address) and (address.ipv4_mapped or address.sixtofour or address.teredo):
            raise ValueError("Transition addresses are not research sources")
    for name, _ in parse_qsl(parsed.query, keep_blank_values=True):
        name = name.lower().replace("-", "_")
        if name in {"key", "api_key", "apikey", "password", "auth", "authorization", "signature", "sig", "credential", "jwt", "secret", "client_secret"} or "token" in name or name.startswith(("x_amz_", "x_goog_")):
            raise ValueError("Credential-bearing research source URL")
    netloc = f"[{host}]" if ":" in host else host
    return urlunsplit((parsed.scheme, netloc, parsed.path or "/", parsed.query, ""))


def _source_id(url, final_url, content_hash):
    identity = json.dumps([url, final_url, content_hash], separators=(",", ":"), ensure_ascii=True)
    return "src_" + _sha256(identity)[:24]


def _source_policy(url, preferred_domains, source_owners, retrieval_method=None, content_type=None):
    host = urlsplit(url).hostname or ""
    publication = eligible_repository_publication(url, retrieval_method, content_type)
    if publication:
        return publication["owner_id"], "primary" if _matches(host, preferred_domains) else "secondary", publication
    if host != "docs.github.com" and _matches(host, HOSTED_CONTENT_DOMAINS):
        return None, "secondary", None
    matching = [domain for domain in source_owners if _matches(host, [domain])]
    owner = source_owners[max(matching, key=len)] if matching else None
    primary = bool(owner) and urlsplit(url).scheme == "https" and _matches(host, preferred_domains)
    return owner, "primary" if primary else "secondary", None


def _acquisition_metadata(item, url, final_url):
    chain = item.get("redirect_chain")
    body_hash = item.get("body_sha256")
    if (item.get("network_policy") != "public-pinned-v1" or not isinstance(chain, list) or
            not 1 <= len(chain) <= 4 or chain[0] != url or chain[-1] != final_url or
            type(item.get("subresources_fetched")) is not int or item["subresources_fetched"] != 0 or
            not isinstance(body_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", body_hash)):
        raise ValueError("Missing controlled source acquisition provenance")
    if any(validate_source_url(hop) != hop for hop in chain) or len(set(chain)) != len(chain):
        raise ValueError("Invalid source redirect chain")
    if any(urlsplit(a).scheme == "https" and urlsplit(b).scheme != "https" for a, b in zip(chain, chain[1:])):
        raise ValueError("Source TLS downgrade")
    metadata = {"network_policy": "public-pinned-v1", "redirect_chain": list(chain), "body_sha256": body_hash,
                "final_url_basis": "observed_redirect_chain", "subresources_fetched": 0}
    content_type = item.get("source_content_type")
    if content_type is not None:
        if not isinstance(content_type, str) or content_type not in {"text/plain", "text/html", "application/xhtml+xml"}:
            raise ValueError("Invalid acquired content type")
        metadata["source_content_type"] = content_type
    requested_url = item.get("requested_url", url)
    if requested_url != url:
        publication = repository_publication(requested_url)
        if (validate_source_url(requested_url) != requested_url or not publication or
                publication["canonical_url"] != url or item.get("normalization_policy") != REPOSITORY_POLICY_VERSION):
            raise ValueError("Invalid repository source normalization")
        metadata.update(requested_url=requested_url, normalization_policy=REPOSITORY_POLICY_VERSION)
    return metadata


def make_source_document(item, text, *, retrieval_method, retrieved_at, preferred_domains,
                         source_owners=DEFAULT_SOURCE_OWNERS, max_chars=4000):
    if retrieval_method not in RETRIEVAL_METHODS or not isinstance(text, str) or not text.strip():
        raise ValueError("Missing fetched research source text")
    url = validate_source_url(item.get("url"))
    final_url = validate_source_url(item["final_url"]) if item.get("final_url") else None
    owner, tier, publication = _source_policy(final_url or url, preferred_domains, source_owners,
                                              retrieval_method, item.get("source_content_type"))
    limit = max(1, min(int(max_chars), MAX_SNAPSHOT_CHARS))
    text = text.strip()
    truncated = len(text) > limit
    text = text[:limit]
    content_hash = _sha256(text)
    record = {
        "source_id": _source_id(url, final_url, content_hash),
        "url": url, "final_url": final_url,
        "title": str(item.get("title") or "")[:300],
        "retrieval_method": retrieval_method, "retrieved_at": retrieved_at,
        "published_at": str(item["published_date"])[:120] if item.get("published_date") else None,
        "publication_metadata_basis": "provider_reported" if item.get("published_date") or item.get("version") else "unknown",
        "version": str(item["version"])[:120] if item.get("version") else None,
        "content_sha256": content_hash, "content_scope": "extracted_text_snapshot",
        "text": text, "text_truncated": truncated,
        "owner_id": owner, "owner_basis": "provider_final_url" if final_url else "reported_source_url",
        "tier": tier,
    }
    if retrieval_method == "public_http_text":
        record.update(_acquisition_metadata(item, url, final_url),
                      text_truncated=truncated or bool(item.get("text_truncated")))
        record["owner_basis"] = "observed_final_url"
    if publication:
        record["repository_publication"] = {k: v for k, v in publication.items() if k not in {"canonical_url", "is_canonical_raw"}}
    return record


def _checked_documents(documents, preferred_domains, source_owners, required_network_policy=None):
    checked = {}
    for document in documents if isinstance(documents, list) else []:
        if not isinstance(document, dict):
            continue
        text = document.get("text")
        if not isinstance(text, str) or not text or len(text) > MAX_SNAPSHOT_CHARS:
            continue
        try:
            url = validate_source_url(document.get("url"))
            final = validate_source_url(document["final_url"]) if document.get("final_url") else None
        except ValueError:
            continue
        content_hash = _sha256(text)
        source_id = _source_id(url, final, content_hash)
        if document.get("source_id") != source_id or document.get("content_sha256") != content_hash or document.get("retrieval_method") not in RETRIEVAL_METHODS:
            continue
        if required_network_policy and (document.get("network_policy") != required_network_policy or
                                        document.get("retrieval_method") != "public_http_text"):
            continue
        if document.get("retrieval_method") == "public_http_text":
            try:
                _acquisition_metadata(document, url, final)
            except (TypeError, ValueError):
                continue
        # Re-evaluate ownership/tier, never trust cached self-asserted authority.
        owner, tier, publication = _source_policy(final or url, preferred_domains, source_owners,
                                                  document.get("retrieval_method"), document.get("source_content_type"))
        current = {**document, "url": url, "final_url": final, "owner_id": owner, "tier": tier}
        current.pop("repository_publication", None)
        if publication:
            current["repository_publication"] = {k: v for k, v in publication.items() if k not in {"canonical_url", "is_canonical_raw"}}
        checked[source_id] = current
    return checked


def _checked_support(support, documents):
    if not isinstance(support, dict) or not isinstance(support.get("source_id"), str):
        return None
    if support.get("offset_unit", "unicode_codepoints") != "unicode_codepoints":
        return None
    document = documents.get(support["source_id"])
    excerpt = support.get("excerpt")
    if not document or not isinstance(excerpt, str) or len(excerpt.strip()) < 16 or len(excerpt) > 1200:
        return None
    start = document["text"].find(excerpt)
    end = start + len(excerpt)
    if start < 0:
        return None
    if "start" in support or "end" in support:
        start, end = support.get("start"), support.get("end")
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(document["text"]) or document["text"][start:end] != excerpt:
            return None
    if "content_sha256" in support and support["content_sha256"] != document["content_sha256"]:
        return None
    return {"source_id": document["source_id"], "content_sha256": document["content_sha256"],
            "excerpt": excerpt, "start": start, "end": end, "offset_unit": "unicode_codepoints"}


def build_research_ledger(topic, query, documents, distilled, *, preferred_domains=(),
                          source_owners=DEFAULT_SOURCE_OWNERS, min_corroboration=2,
                          required_network_policy=None, require_numeric_support=False):
    documents = _checked_documents(documents, preferred_domains, source_owners, required_network_policy)
    raw_claims = distilled.get("claims") if isinstance(distilled, dict) else None
    candidates = {}
    for raw in raw_claims[:MAX_CLAIMS] if isinstance(raw_claims, list) else []:
        if not isinstance(raw, dict) or not isinstance(raw.get("text"), str) or not raw["text"].strip():
            continue
        text = raw["text"].strip()[:600]
        claim_id = claim_id_for_text(text)
        candidate = candidates.setdefault(claim_id, {"text": text, "supports": [], "invalid_schema": False,
                                                     "text_truncated": False})
        candidate["text_truncated"] |= len(raw["text"].strip()) > 600
        if "claim_id" in raw and raw["claim_id"] != claim_id:
            candidate["invalid_schema"] = True
        if not isinstance(raw.get("supports"), list):
            candidate["invalid_schema"] = True
        else:
            if len(raw["supports"]) > MAX_SUPPORTS:
                candidate["invalid_schema"] = True
            candidate["supports"].extend(raw["supports"][:MAX_SUPPORTS])
    claims, unverified = [], []
    minimum = max(1, int(min_corroboration))
    for claim_id, candidate in candidates.items():
        supports, seen = [], set()
        reasons = ["invalid_support_schema"] if candidate["invalid_schema"] else []
        if candidate["text_truncated"]:
            reasons.append("claim_text_too_long")
        for raw in candidate["supports"]:
            support = _checked_support(raw, documents)
            if support is None:
                if "invalid_support" not in reasons:
                    reasons.append("invalid_support")
                continue
            identity = (support["source_id"], support["start"], support["end"])
            if identity not in seen:
                supports.append(support)
                seen.add(identity)
        if require_numeric_support and supports and unsupported_claim_numbers(candidate["text"], supports):
            for source_id, start, end in naming_passages(candidate["text"], supports, documents):
                page = documents[source_id]
                support = {"source_id": source_id, "content_sha256": page["content_sha256"], "excerpt": page["text"][start:end],
                           "start": start, "end": end, "offset_unit": "unicode_codepoints"}
                if len(supports) < MAX_SUPPORTS and len(support["excerpt"].strip()) >= 16 and (source_id, start, end) not in seen:
                    supports.append(support)
                    seen.add((source_id, start, end))
        supporting = [documents[support["source_id"]] for support in supports]
        owners = list(dict.fromkeys(doc["owner_id"] for doc in supporting if doc["owner_id"]))
        authoritative = any(doc["tier"] == "primary" for doc in supporting)
        owners_by_text = {}
        for doc in supporting:
            if doc["owner_id"]:
                owners_by_text.setdefault(doc["content_sha256"], set()).add(doc["owner_id"])
        # A mirror cannot borrow independence from a second page by its owner.
        independent_owners = {next(iter(group)) for group in owners_by_text.values() if len(group) == 1}
        if not supports:
            reasons.append("no_valid_supports")
        elif require_numeric_support and unsupported_claim_numbers(candidate["text"], supports):
            reasons.append("claim_excerpt_numbers")
        if not authoritative and len(independent_owners) < minimum:
            reasons.append("insufficient_independent_sources")
        entry = {"claim_id": claim_id, "text": candidate["text"], "supports": supports,
                 "sources": list(dict.fromkeys(doc["final_url"] or doc["url"] for doc in supporting)),
                 "owner_ids": owners, "independent_owner_ids": [owner for owner in owners if owner in independent_owners],
                 "authoritative": authoritative, "reasons": reasons}
        (unverified if reasons else claims).append(entry)
    return {
        "schema_version": 2, "validation": "excerpt_provenance_only",
        "topic": topic, "query": query,
        "status": "grounded" if claims else "unverified" if documents else "no_sources",
        "documents": list(documents.values()),
        "sources": list(dict.fromkeys(doc["final_url"] or doc["url"] for doc in documents.values())),
        "claims": claims, "unverified": unverified,
        "key_points": [claim["text"] for claim in claims][:8],
        "cited_sources": list(dict.fromkeys(url for claim in claims[:8] for url in claim["sources"])),
        "errors": [],
    }


def validated_claims(ledger, *, preferred_domains=(), source_owners=DEFAULT_SOURCE_OWNERS,
                     min_corroboration=2, required_network_policy=None):
    """Return only currently revalidated claim records, never unverified fallback."""
    if not isinstance(ledger, dict) or ledger.get("schema_version") != 2 or ledger.get("status") != "grounded" or ledger.get("validation") != "excerpt_provenance_only":
        return []
    checked = build_research_ledger("", "", ledger.get("documents"), {"claims": ledger.get("claims")},
                                    preferred_domains=preferred_domains, source_owners=source_owners,
                                    min_corroboration=min_corroboration,
                                    required_network_policy=required_network_policy)
    return checked["claims"]


def cited_source_urls(ledger, *, preferred_domains=(), source_owners=DEFAULT_SOURCE_OWNERS,
                      min_corroboration=2, required_network_policy=None, claim_ids=None):
    """Recheck snapshots/supports; legacy/all-source and self-declared lists fail closed."""
    claims = validated_claims(ledger, preferred_domains=preferred_domains, source_owners=source_owners,
                             min_corroboration=min_corroboration, required_network_policy=required_network_policy)
    if claim_ids is None:
        selected = claims[:8]
    else:
        requested = set(validate_claim_ids(claim_ids, compact_claim_catalog(claims)))
        selected = [claim for claim in claims if claim["claim_id"] in requested]
    return list(dict.fromkeys(url for claim in selected for url in claim["sources"]))
