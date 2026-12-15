"""Safe public institutional website and PDF accessibility information extractor.

Extracts accessibility-related text snippets from official institutional HTML pages
and public PDF documents while preserving source URL, document title, retrieval date,
document date hints, and limitations. Never promotes extracted text to AVAILABLE or UNAVAILABLE.
"""

from __future__ import annotations

import io
import ipaddress
import re
import socket
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import requests
from pypdf import PdfReader

FACILITY_KEYWORD_RULES = [
    (
        "wheelchair-entrance",
        (
            "wheelchair accessible", "wheelchair friendly", "step-free", "step free",
            "barrier-free", "barrier free", "accessible entrance", "wheelchair access",
            "divyang friendly", "sugamya", "accessible entry",
        ),
    ),
    (
        "ramps",
        (
            "ramp", "ramps", "wheelchair ramp", "sloped access", "sloped pathway",
            "ramp facility", "ramp with handrail",
        ),
    ),
    (
        "elevators-lifts",
        (
            "elevator", "elevators", "passenger lift", "lift facility", "lifts available",
            "accessible lift", "talking lift", "lift with braille",
        ),
    ),
    (
        "accessible-toilets",
        (
            "accessible toilet", "disabled toilet", "wheelchair toilet", "divyang toilet",
            "accessible washroom", "accessible restroom", "handicapped toilet",
            "divyangjan toilet", "grab bar", "grab bars", "accessible lavatory",
        ),
    ),
    (
        "accessible-parking",
        (
            "accessible parking", "disabled parking", "reserved parking",
            "wheelchair parking", "divyang parking",
        ),
    ),
    (
        "accessible-pathways",
        (
            "accessible pathway", "paved walkway", "accessible path", "barrier-free corridor",
            "accessible corridor", "level pathway",
        ),
    ),
    (
        "tactile-indicators",
        (
            "tactile", "tactile paving", "tactile indicator", "tactile path",
            "tactile strip", "tactile tile", "tactile tiles",
        ),
    ),
    (
        "braille-signage",
        (
            "braille", "braille signage", "braille books", "braille display",
            "braille label",
        ),
    ),
    (
        "audio-assistance",
        (
            "audio assistance", "screen reader", "jaws", "nvda", "voice guidance",
            "audio guide", "audio announcement", "talking software",
        ),
    ),
    (
        "visual-alerts",
        (
            "visual alert", "visual alarm", "flashing beacon", "visual display",
            "visual indicator", "strobe alarm",
        ),
    ),
    (
        "hearing-assistance",
        (
            "hearing loop", "sign language", "hearing assistance", "assistive listening",
            "induction loop", "isl interpreter",
        ),
    ),
    (
        "accessible-signage",
        (
            "accessible signage", "directional signage", "high-contrast sign",
            "clear signage", "pictorial signage",
        ),
    ),
    (
        "accessible-seating",
        (
            "accessible seating", "wheelchair seating", "designated seating",
            "wheelchair space", "reserved seating",
        ),
    ),
    (
        "staff-assistance",
        (
            "staff assistance", "wheelchair assistance", "divyang cell",
            "equal opportunity cell", "enabling unit", "scribe", "escort",
            "help desk", "attendant", "persons with disabilities", "differently abled",
        ),
    ),
]

RELEVANT_LINK_KEYWORDS = (
    "accessibility", "divyang", "disabled", "differently", "barrier", "facilit",
    "infrastructure", "campus", "amenities", "equal-opportunity", "inclusive",
    "iqac", "naac", "pwd", "enabling",
)

YEAR_PATTERN = re.compile(r"\b(199\d|20[0-2]\d)\b")
MAX_PDF_BYTES = 3 * 1024 * 1024  # 3 MB cap for low-RAM laptop safety
MAX_PDF_PAGES = 12


class _SimpleHTMLInspector(HTMLParser):
    """Lightweight HTML parser extracting title, visible text chunks, and internal links."""

    def __init__(self, base_url: str) -> None:
        super().__init__()
        self.base_url = base_url
        self.in_title = False
        self.skip_depth = 0
        self.title_parts: List[str] = []
        self.text_parts: List[str] = []
        self.links: List[Tuple[str, str]] = []
        self._cur_href: Optional[str] = None
        self._cur_link_text: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        if t in {"script", "style", "noscript", "svg"}:
            self.skip_depth += 1
            return
        if t == "title":
            self.in_title = True
        if t == "a":
            attr_map = dict(attrs)
            href = attr_map.get("href")
            if href:
                self._cur_href = urljoin(self.base_url, href.strip())
                self._cur_link_text = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in {"script", "style", "noscript", "svg"}:
            if self.skip_depth > 0:
                self.skip_depth -= 1
            return
        if t == "title":
            self.in_title = False
        if t == "a" and self._cur_href:
            label = " ".join("".join(self._cur_link_text).split())
            self.links.append((self._cur_href, label))
            self._cur_href = None
            self._cur_link_text = []
        if t in {"p", "li", "div", "h1", "h2", "h3", "h4", "td", "tr", "section"}:
            self.text_parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self.skip_depth > 0:
            return
        if self.in_title:
            self.title_parts.append(data)
        if self._cur_href is not None:
            self._cur_link_text.append(data)
        self.text_parts.append(data)

    def get_title(self) -> str:
        return " ".join("".join(self.title_parts).split())[:280]

    def get_text(self) -> str:
        raw = "".join(self.text_parts)
        lines = [" ".join(line.split()) for line in raw.splitlines()]
        return "\n".join(line for line in lines if line)


_NAT64_NET = ipaddress.IPv6Network("64:ff9b::/96")


def _is_disallowed_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Block loopback, private, link-local, reserved, and multicast targets, unwrapping IPv4-mapped/NAT64 addresses safely."""
    if isinstance(ip_obj, ipaddress.IPv6Address):
        if ip_obj.ipv4_mapped is not None:
            ip_obj = ip_obj.ipv4_mapped
        elif ip_obj in _NAT64_NET:
            # RFC 6052 well-known NAT64 prefix: validate the embedded IPv4 address strictly
            ip_obj = ipaddress.IPv4Address(int(ip_obj) & 0xFFFFFFFF)
    return bool(ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved or ip_obj.is_multicast)


def is_safe_public_url(raw_url: str) -> Tuple[bool, str]:
    """Validate URL scheme and block private/loopback/link-local hosts (SSRF guard)."""
    if not raw_url:
        return False, "Empty URL"
    url = raw_url.strip()
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False, "Invalid HTTP(S) URL"

    host = parsed.hostname.lower()
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
        return False, "Localhost URLs are not permitted"

    try:
        infos = socket.getaddrinfo(host, None)
        for info in infos:
            ip_str = info[4][0].split("%")[0]
            ip_obj = ipaddress.ip_address(ip_str)
            if _is_disallowed_ip(ip_obj):
                return False, "Private/internal IP targets are not permitted"
    except socket.gaierror:
        return False, "Hostname could not be resolved"
    except Exception:
        return False, "Unable to validate target hostname"

    return True, url


def _detect_polarity(sentence: str) -> str:
    low = sentence.lower()
    if re.search(r"\b(no|not|without|lacks|absent|unavailable|inaccessible|broken|closed)\b", low):
        return "absent"
    if re.search(r"\b(limited|partial|steep|narrow|only ground|under repair)\b", low):
        return "limited"
    if re.search(r"\b(available|provided|equipped|installed|present|functional|has|have|accessible)\b", low):
        return "present"
    return "uncertain"


def _extract_snippets_from_text(
    text: str,
    source_url: str,
    document_title: str,
    retrieval_date: str,
    source_type: str = "official_website",
    default_year_hint: Optional[str] = None,
) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    seen_pairs: set[Tuple[Optional[str], str]] = set()
    sentences = re.split(r"(?<=[\.\!\?\n])\s+", text)

    for sent in sentences:
        clean = " ".join(sent.split()).strip()
        if len(clean) < 12 or len(clean) > 480:
            continue
        low = clean.lower()

        matched_slugs = []
        for slug, keywords in FACILITY_KEYWORD_RULES:
            if any(re.search(r"\b" + re.escape(kw) + r"\b", low) for kw in keywords):
                matched_slugs.append(slug)

        if not matched_slugs:
            continue

        years = YEAR_PATTERN.findall(clean)
        doc_year = years[-1] if years else default_year_hint
        is_old_doc = bool(doc_year and int(doc_year) <= datetime.now(timezone.utc).year - 2)
        if not is_old_doc and (
            source_type == "official_document"
            or any(w in low for w in ("ssr", "aqar", "annual report", "naac", "brochure", "prospectus"))
        ):
            is_old_doc = True

        polarity = _detect_polarity(clean)
        conf_note = (
            "Extracted from institutional webpage/document; older infrastructure documents are NOT proof of current usability. "
            "Remains NOT VERIFIED until moderator review."
            if is_old_doc
            else "Extracted from public institutional webpage; self-published text remains NOT VERIFIED until moderator review."
        )

        for slug in matched_slugs[:2]:
            key = (slug, clean[:120])
            if key in seen_pairs:
                continue
            seen_pairs.add(key)
            results.append({
                "facility_slug": slug,
                "source_type": source_type,
                "source_url": source_url[:500],
                "document_title": document_title[:300] or "Official Website Page",
                "retrieval_date": retrieval_date,
                "document_date_hint": doc_year,
                "evidence_snippet": clean,
                "suggested_status": "NOT VERIFIED",
                "reported_polarity": polarity,
                "confidence_note": conf_note,
                "review_status": "pending_review",
            })
            if len(results) >= 16:
                return results
    return results


def extract_pdf_accessibility_evidence(
    pdf_url: str,
    document_title: str = "Official Institutional PDF",
    timeout_seconds: int = 12,
) -> Dict[str, Any]:
    """Safely download and extract text snippets from a public PDF document (capped at 3MB / 12 pages)."""
    retrieval_date = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    ok_url, safe_url = is_safe_public_url(pdf_url)
    if not ok_url:
        return {"success": False, "error": safe_url, "evidence": [], "retrieval_date": retrieval_date}

    headers = {"User-Agent": "Access-Checker-PDFInspector/1.0 (civic accessibility research)"}
    try:
        resp = requests.get(safe_url, headers=headers, timeout=timeout_seconds, stream=True)
        if resp.status_code != 200:
            return {"success": False, "error": f"PDF HTTP {resp.status_code}", "evidence": [], "retrieval_date": retrieval_date}
        buf = bytearray()
        for chunk in resp.iter_content(chunk_size=65536):
            if chunk:
                buf.extend(chunk)
                if len(buf) > MAX_PDF_BYTES:
                    break
        raw_bytes = bytes(buf[:MAX_PDF_BYTES])
        if not raw_bytes.startswith(b"%PDF"):
            return {"success": False, "error": "Response is not a valid PDF header.", "evidence": [], "retrieval_date": retrieval_date}

        reader = PdfReader(io.BytesIO(raw_bytes))
        pages_text = []
        for page in reader.pages[:MAX_PDF_PAGES]:
            try:
                txt = page.extract_text() or ""
                if txt.strip():
                    pages_text.append(txt)
            except Exception:
                continue
        full_text = "\n".join(pages_text)
        years = YEAR_PATTERN.findall(safe_url + " " + document_title)
        year_hint = years[-1] if years else None
        snippets = _extract_snippets_from_text(
            full_text,
            source_url=safe_url,
            document_title=document_title,
            retrieval_date=retrieval_date,
            source_type="official_document",
            default_year_hint=year_hint,
        )
        return {
            "success": True,
            "source_url": safe_url,
            "pages_parsed": min(len(reader.pages), MAX_PDF_PAGES),
            "retrieval_date": retrieval_date,
            "evidence": snippets,
        }
    except Exception as exc:
        return {"success": False, "error": f"PDF extraction failed: {type(exc).__name__}", "evidence": [], "retrieval_date": retrieval_date}


def extract_website_accessibility_evidence(
    website_url: str,
    timeout_seconds: int = 10,
) -> Dict[str, Any]:
    """Fetch public institutional website, subpages, and linked PDFs safely without auto-verifying."""
    retrieval_date = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    ok_url, safe_url = is_safe_public_url(website_url)
    if not ok_url:
        return {
            "success": False,
            "source_url": website_url,
            "error": safe_url,
            "evidence": [],
            "retrieval_date": retrieval_date,
        }

    headers = {"User-Agent": "Access-Checker-WebsiteInspector/1.0 (civic accessibility research)"}
    collected: List[Dict[str, Any]] = []
    pages_checked: List[str] = []
    base_domain = urlparse(safe_url).netloc.lower()

    def _fetch_html(target_url: str) -> Optional[Tuple[str, _SimpleHTMLInspector]]:
        try:
            resp = requests.get(target_url, headers=headers, timeout=timeout_seconds, allow_redirects=True)
            if resp.status_code != 200:
                return None
            ct = resp.headers.get("Content-Type", "").lower()
            if "html" not in ct:
                return None
            inspector = _SimpleHTMLInspector(resp.url)
            inspector.feed(resp.text[:350000])
            return resp.url, inspector
        except Exception:
            return None

    home_res = _fetch_html(safe_url)
    if not home_res:
        return {
            "success": False,
            "source_url": safe_url,
            "error": "Could not fetch public HTML content from the website.",
            "evidence": [],
            "retrieval_date": retrieval_date,
        }

    final_home_url, home_inspector = home_res
    pages_checked.append(final_home_url)
    home_title = home_inspector.get_title() or base_domain
    collected.extend(
        _extract_snippets_from_text(home_inspector.get_text(), final_home_url, home_title, retrieval_date)
    )

    # Check up to 2 relevant internal subpages and up to 1 relevant PDF document
    candidate_subpages: List[str] = []
    candidate_pdfs: List[Tuple[str, str]] = []
    seen_urls = {final_home_url}

    for href, label in home_inspector.links:
        parsed_href = urlparse(href)
        if parsed_href.netloc.lower() != base_domain:
            continue
        combined_hint = f"{href} {label}".lower()
        if not any(kw in combined_hint for kw in RELEVANT_LINK_KEYWORDS):
            continue
        if href in seen_urls:
            continue
        seen_urls.add(href)

        if href.lower().endswith(".pdf"):
            if len(candidate_pdfs) < 1:
                candidate_pdfs.append((href, label or "Institutional PDF Document"))
        elif len(candidate_subpages) < 2:
            candidate_subpages.append(href)

    for sub_url in candidate_subpages:
        sub_res = _fetch_html(sub_url)
        if sub_res:
            s_url, s_insp = sub_res
            pages_checked.append(s_url)
            s_title = s_insp.get_title() or home_title
            collected.extend(_extract_snippets_from_text(s_insp.get_text(), s_url, s_title, retrieval_date))

    for pdf_url, pdf_label in candidate_pdfs:
        pdf_res = extract_pdf_accessibility_evidence(pdf_url, document_title=pdf_label, timeout_seconds=timeout_seconds)
        pages_checked.append(pdf_url)
        if pdf_res.get("evidence"):
            collected.extend(pdf_res["evidence"])
        else:
            years = YEAR_PATTERN.findall(f"{pdf_url} {pdf_label}")
            collected.append({
                "facility_slug": None,
                "source_type": "official_document",
                "source_url": pdf_url[:500],
                "document_title": pdf_label[:300],
                "retrieval_date": retrieval_date,
                "document_date_hint": years[-1] if years else None,
                "evidence_snippet": f"Public document reference found on official site: '{pdf_label}'. Old infrastructure documents are not proof of current usability.",
                "suggested_status": "NOT VERIFIED",
                "reported_polarity": "uncertain",
                "confidence_note": "Public PDF document discovered; requires moderator inspection before any facility verification.",
                "review_status": "pending_review",
            })

    return {
        "success": True,
        "source_url": final_home_url,
        "page_title": home_title,
        "pages_checked": pages_checked,
        "retrieval_date": retrieval_date,
        "evidence": collected[:20],
    }
