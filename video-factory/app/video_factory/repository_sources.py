"""Curated project publications, not blanket hosting-platform/author trust.

Only reviewed immutable revisions and exact document paths qualify. A publisher
is the project, not an inferred individual or a claim of a verified signature.
Tag aliases are frozen here rather than resolved during generation.
"""
import re
from datetime import date
from urllib.parse import urlsplit

POLICY_VERSION = "repository-publication-v1"

# Public canonical release metadata and selected paths checked 2026-11-06.
# Historical evidence profiles are not latest/supported-version recommendations.
# No GitLab project is approved by default; its parser requires an explicit profile.
REPOSITORY_PUBLICATIONS = {
    "github:kubernetes/kubernetes": {
        "owner_id": "linux-foundation", "publisher_id": "project:kubernetes",
        "author_kind": "project_publication", "reviewed_at": "2026-11-06",
        "revisions": {"v1.30.0": "7c48c2bd72b9bf5c44d21d7338cc7bea77d0ad2a"},
        "paths": {"README.md": "documentation", "CHANGELOG/CHANGELOG-1.30.md": "release_notes"},
        "evidence_url": "https://api.github.com/repos/kubernetes/kubernetes/git/tags/11602f083ca275dcfd4341641ae7fe338b7f6f69",
    },
    "github:prometheus/prometheus": {
        "owner_id": "linux-foundation", "publisher_id": "project:prometheus",
        "author_kind": "project_publication", "reviewed_at": "2026-11-06",
        "revisions": {"v2.52.0": "879d80922a227c37df502e7315fad8ceb10a986d"},
        "paths": {"README.md": "documentation", "CHANGELOG.md": "release_notes"},
        "evidence_url": "https://api.github.com/repos/prometheus/prometheus/git/tags/05ce8ff54c7e83e01af097d74cc8077058e6325f",
    },
}


def repository_publication(url):
    """Describe a reviewed publication candidate; only canonical raw URLs qualify.

    A display/tag URL can be normalized by controlled acquisition, but its own
    HTML/provider snapshot never becomes a raw publication merely from its path.
    Individual-author fields supplied by pages, requests or models are not inputs.
    """
    if not isinstance(url, str) or len(url) > 2048 or any(c.isspace() or ord(c) < 32 for c in url):
        return None
    try:
        parts = urlsplit(url)
        if (parts.scheme != "https" or parts.username is not None or parts.password is not None or
                parts.port not in (None, 443) or parts.query or parts.fragment):
            return None
    except (ValueError, UnicodeError):
        return None
    host = parts.hostname
    bits = parts.path.split("/")[1:]
    if any(not bit or bit in {".", ".."} or "%" in bit or "\\" in bit for bit in bits):
        return None
    if host == "raw.githubusercontent.com" and len(bits) >= 4:
        platform, project, ref, path = "github", "/".join(bits[:2]).lower(), bits[2], "/".join(bits[3:])
    elif host == "github.com" and len(bits) >= 5 and bits[2] in {"blob", "raw"}:
        platform, project, ref, path = "github", "/".join(bits[:2]).lower(), bits[3], "/".join(bits[4:])
    elif host == "gitlab.com" and "-" in bits:
        marker = bits.index("-")
        if marker < 2 or len(bits) < marker + 4 or bits[marker + 1] not in {"blob", "raw"}:
            return None
        platform, project = "gitlab", "/".join(bits[:marker])
        ref, path = bits[marker + 2], "/".join(bits[marker + 3:])
    else:
        return None
    project_id = f"{platform}:{project}"
    profile = REPOSITORY_PUBLICATIONS.get(project_id)
    if not isinstance(profile, dict) or profile.get("author_kind") != "project_publication":
        return None
    if (not isinstance(profile.get("owner_id"), str) or not profile["owner_id"] or
            not isinstance(profile.get("publisher_id"), str) or
            not re.fullmatch(r"project:[a-z0-9][a-z0-9._/-]{0,119}", profile["publisher_id"])):
        return None
    if not isinstance(profile.get("reviewed_at"), str) or not isinstance(profile.get("evidence_url"), str):
        return None
    try:
        if date.fromisoformat(profile["reviewed_at"]).isoformat() != profile["reviewed_at"]:
            return None
        evidence = urlsplit(profile["evidence_url"])
        if evidence.scheme != "https" or not evidence.hostname or evidence.username is not None or evidence.password is not None:
            return None
    except (KeyError, TypeError, ValueError):
        return None
    revisions, paths = profile.get("revisions"), profile.get("paths")
    if not isinstance(revisions, dict) or not isinstance(paths, dict):
        return None
    content_type = paths.get(path)
    if not isinstance(content_type, str) or content_type not in {"documentation", "release_notes"}:
        return None
    published_ref = ref if ref in revisions else next((tag for tag, sha in revisions.items() if ref == sha), None)
    revision = revisions.get(published_ref)
    if (not isinstance(published_ref, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", published_ref) or
            not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision)):
        return None
    canonical = (f"https://raw.githubusercontent.com/{project}/{revision}/{path}" if platform == "github"
                 else f"https://gitlab.com/{project}/-/raw/{revision}/{path}")
    return {
        "policy_version": POLICY_VERSION, "project_id": project_id,
        "owner_id": profile["owner_id"], "publisher_id": profile["publisher_id"],
        "author_kind": "project_publication", "authorship_basis": "curated_project_revision",
        "individual_author": None, "revision": revision, "published_ref": published_ref,
        "document_path": path, "content_type": paths[path],
        "reviewed_at": profile.get("reviewed_at"), "evidence_url": profile.get("evidence_url"),
        "canonical_url": canonical, "is_canonical_raw": url == canonical,
    }


def eligible_repository_publication(url, retrieval_method, content_type):
    publication = repository_publication(url)
    if (publication is None or not publication["is_canonical_raw"] or
            retrieval_method != "public_http_text" or content_type != "text/plain"):
        return None
    return publication
