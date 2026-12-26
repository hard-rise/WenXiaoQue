import asyncio
import hashlib
import ipaddress
import json
import socket
import time
import urllib.error
import urllib.request
from datetime import timedelta
from datetime import timezone as dt_timezone
from urllib.parse import urljoin, urlsplit, urlunsplit

import feedparser
import httpx
import trafilatura
from bs4 import BeautifulSoup
from dateutil.parser import parse as parse_date
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from core.models import Article, ArticleSource, Source

from .content_quality import feed_content, valid_page
from .horizon import UnsafeURLError, validate_http_url, validate_public_http_url
from .screening import relevant_text


def sha(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def canonical_url(url):
    validate_http_url(url)
    p = urlsplit(url)
    host = p.hostname.lower()
    port = p.port
    netloc = ("[" + host + "]") if ":" in host else host
    if port and not (
        p.scheme.lower() == "https" and port == 443 or p.scheme.lower() == "http" and port == 80
    ):
        netloc += f":{port}"
    return urlunsplit((p.scheme.lower(), netloc, p.path or "/", p.query, ""))


def plain(value):
    return BeautifulSoup(value or "", "html.parser").get_text(" ", strip=True)


def upsert_article(source, record):
    url = canonical_url(record["url"])
    content = record.get("content", "")
    digest = sha(url)
    published = record.get("published_at")
    with transaction.atomic():
        article, created = Article.objects.select_for_update().get_or_create(
            url_hash=digest,
            defaults={
                "url": url,
                "title": record["title"][:1000],
                "content": content,
                "content_hash": sha(content),
                "content_state": record.get(
                    "content_state", "summary" if content else "title_only"
                ),
                "published_at": published,
                "effective_at": published or timezone.now(),
                "time_basis": "published" if published else "collected",
                "publication_status": record.get("publication_status", "unknown"),
                "metadata": record.get("metadata", {}),
            },
        )
        if article.url != url:
            raise ValueError("url_hash_collision")
        if not created:
            rank = {"title_only": 0, "extract_failed": 1, "summary": 1, "full": 2}
            incoming = record.get("content_state", "summary")
            if rank.get(incoming, 0) >= rank.get(article.content_state, 0) and content:
                article.content = content
                article.content_hash = sha(content)
                article.content_state = incoming
                article.title = record["title"][:1000]
                article.metadata = record.get("metadata", article.metadata)
            if published:
                article.published_at = published
                article.effective_at = published
                article.time_basis = "published"
            article.save()
        ArticleSource.objects.update_or_create(article=article, source=source)
    return article, created


async def validate_fetch_url(url):
    validate_http_url(url)
    try:
        await validate_public_http_url(url)
    except UnsafeURLError:
        parsed = urlsplit(url)
        # Some local VPNs map known Internet domains into the benchmark fake-IP range.
        # Opt-in is restricted to exact administrator-selected domains, DEBUG, and
        # this one range. RFC1918, loopback, link-local and cloud mode stay blocked.
        if not settings.DEBUG or parsed.hostname not in settings.DEV_FAKE_IP_HOSTS:
            raise
        results = await asyncio.to_thread(
            socket.getaddrinfo, parsed.hostname, parsed.port or 443, type=socket.SOCK_STREAM
        )
        if not results or any(
            ipaddress.ip_address(r[4][0]) not in ipaddress.ip_network("198.18.0.0/15")
            for r in results
        ):
            raise


async def fetch_bytes(url):
    if (
        settings.SOURCE_HTTP_TRANSPORT == "urllib"
        or urlsplit(url).hostname in settings.SOURCE_STANDARD_HTTP_HOSTS
    ):
        return await fetch_standard_bytes(url)
    async with httpx.AsyncClient(
        timeout=12, headers={"User-Agent": "WenXiaoQue/0.1 (educational RSS reader)"}
    ) as client:
        current = url
        for _ in range(5):
            await validate_fetch_url(current)
            async with client.stream("GET", current, follow_redirects=False) as response:
                if response.status_code in (301, 302, 303, 307, 308):
                    if not response.headers.get("location"):
                        raise ValueError("redirect_without_location")
                    current = urljoin(current, response.headers["location"])
                    continue
                response.raise_for_status()
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > 5_000_000:
                        raise ValueError("source_too_large")
                return bytes(data)
        raise ValueError("too_many_redirects")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def standard_response(url):
    """Use the OS-compatible standard client; never follow redirects in this layer."""
    deadline = time.monotonic() + 18
    opener = urllib.request.build_opener(NoRedirect)
    request = urllib.request.Request(
        url, headers={"User-Agent": "WenXiaoQue/0.1 (educational RSS reader)"}
    )
    try:
        response = opener.open(request, timeout=12)
    except urllib.error.HTTPError as exc:
        if exc.code in (301, 302, 303, 307, 308):
            location = exc.headers.get("Location")
            exc.close()
            return None, location
        raise
    with response:
        data = bytearray()
        while True:
            if time.monotonic() >= deadline:
                raise TimeoutError("source_total_read_timeout")
            chunk = response.read1(65_536)
            if not chunk:
                return bytes(data), None
            data.extend(chunk)
            if len(data) > 5_000_000:
                raise ValueError("source_too_large")


async def fetch_standard_bytes(url):
    current = url
    for _ in range(5):
        await validate_fetch_url(current)
        data, location = await asyncio.to_thread(standard_response, current)
        if data is not None:
            return data
        if not location:
            raise ValueError("redirect_without_location")
        current = urljoin(current, location)
    raise ValueError("too_many_redirects")


def fetch(url):
    return asyncio.run(asyncio.wait_for(fetch_bytes(url), timeout=25))


def entry_record(entry, source):
    published = None
    for key in ("published", "updated", "created"):
        if entry.get(key):
            try:
                published = parse_date(entry[key])
                if published.tzinfo is None:
                    published = published.replace(tzinfo=dt_timezone.utc)
                break
            except (ValueError, TypeError, OverflowError):
                pass
    title = plain(entry.get("title", "无标题"))
    url = entry.get("link", "")
    host = (urlsplit(url).hostname or "").lower()
    preprint = host == "arxiv.org" or host.endswith(".arxiv.org")
    status = (
        "preprint" if preprint else "company_statement" if source.kind == "company" else "unknown"
    )
    content, state, usable = feed_content(entry, title, preprint=preprint)
    return {
        "url": url,
        "title": title,
        "content": content,
        "content_state": state,
        "published_at": published,
        "publication_status": status,
        "metadata": {
            "source_item_id": str(entry.get("id", "")),
            "authors": [str(a.get("name", ""))[:200] for a in entry.get("authors", [])[:10]],
            "categories": [str(t.get("term", ""))[:100] for t in entry.get("tags", [])[:20]],
            "quality_checked": True,
            "usable_content": usable,
            "content_warning": "" if usable else "insufficient_feed_content",
        },
    }


def collect_source(source, run_id=None, probe=False):
    payload = fetch(source.url)
    feed = feedparser.parse(payload)
    if feed.bozo and not feed.entries:
        raise ValueError("feed_parse_failed")
    if not feed.entries:
        return {"source": source.pk, "count": 0, "created": 0, "empty": True}
    created = 0
    accepted = 0
    failed = 0
    if not probe:
        target = settings.RUNTIME_ROOT / "raw" / str(run_id or "manual")
        target.mkdir(parents=True, exist_ok=True)
        (target / f"source-{source.pk}.xml").write_bytes(payload)
    now = timezone.now()
    topics = list(source.topics.filter(enabled=True))
    candidates = []
    skipped = 0
    for entry in feed.entries:
        try:
            record = entry_record(entry, source)
            if not record["url"]:
                continue
            canonical_url(record["url"])
            date = record["published_at"]
            if date and (date < now - timedelta(days=14) or date > now + timedelta(hours=24)):
                continue
            # A missing body can hide the domain context. Keep it for bounded extraction.
            if (
                topics
                and record["metadata"]["usable_content"]
                and not any(
                    relevant_text(
                        record["title"], record["content"], t, record["metadata"]["categories"]
                    )
                    for t in topics
                )
            ):
                skipped += 1
                continue
            candidates.append(record)
        except (ValueError, TypeError, KeyError):
            failed += 1
    candidates.sort(key=lambda r: r["published_at"] or now, reverse=True)
    extracted_count = 0
    usable_count = 0
    seen = set()
    for record in candidates:
        if accepted >= 50:
            break
        url = canonical_url(record["url"])
        if url in seen:
            continue
        seen.add(url)
        try:
            if source.extract_full and record["content_state"] != "full" and extracted_count < 8:
                if record["publication_status"] != "preprint":
                    extracted_count += 1
                    try:
                        body = fetch(record["url"])
                        extracted = (
                            trafilatura.extract(body, include_comments=False, include_tables=False)
                            or ""
                        )
                        if valid_page(body, extracted, record["title"]):
                            record.update(content=extracted, content_state="full")
                            record["metadata"].update(usable_content=True, content_warning="")
                        else:
                            record["metadata"]["content_warning"] = "page_not_article"
                    except Exception:
                        record["metadata"]["content_warning"] = "extraction_failed"
                    if record["content_state"] != "full":
                        record["content_state"] = (
                            "extract_failed"
                            if record["metadata"]["usable_content"]
                            else "title_only"
                        )
            if topics and not any(
                relevant_text(record["title"], record["content"], t) for t in topics
            ):
                skipped += 1
                continue
            if not probe:
                _, new = upsert_article(source, record)
                created += new
            accepted += 1
            usable_count += bool(record["metadata"]["usable_content"])
        except (ValueError, TypeError, KeyError):
            failed += 1
    source.last_success_at = timezone.now()
    source.last_error = ""
    source.save(update_fields=["last_success_at", "last_error", "updated_at"])
    return {
        "source": source.pk,
        "count": accepted,
        "created": created,
        "rejected": failed,
        "usable": usable_count,
        "filtered": skipped,
        "feed_entries": len(feed.entries),
        "extractions": extracted_count,
    }


def collect_all(run):
    reports = []
    for source in Source.objects.filter(enabled=True).order_by("id"):
        try:
            reports.append(collect_source(source, run.pk))
        except Exception as exc:
            source.last_error = type(exc).__name__
            source.save(update_fields=["last_error", "updated_at"])
            reports.append({"source": source.pk, "error": type(exc).__name__})
        run.heartbeat_at = timezone.now()
        run.save(update_fields=["heartbeat_at"])
    return {"sources": reports, "partial": any("error" in r for r in reports)}


def import_history(path):
    records = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(records, dict):
        records = records.get("items", [])
    count = 0
    for item in records:
        url = str(item.get("url", ""))
        if not url:
            continue
        name = item.get("metadata", {}).get("feed_name", "历史导入")
        source, _ = Source.objects.get_or_create(
            url="https://history.invalid/" + sha(name)[:12],
            defaults={"name": name, "enabled": False},
        )
        date = None
        try:
            date = parse_date(item["published_at"])
        except (KeyError, TypeError, ValueError):
            pass
        if date and date.tzinfo is None:
            date = date.replace(tzinfo=dt_timezone.utc)
        _, created = upsert_article(
            source,
            {
                "url": url,
                "title": item.get("title", "无标题"),
                "content": plain(item.get("content", "")),
                "published_at": date,
                "content_state": "summary" if item.get("content") else "title_only",
                "metadata": {
                    "imported": True,
                    "original_id": item.get("id"),
                    "provenance": "Horizon historical file; completeness unverified",
                },
            },
        )
        count += created
    return {"records": len(records), "created": count}
