from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .models import Archetype, ExperienceInput, ParsedResumePayload, ProjectInput

SECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("skills", re.compile(r"^(?:technical\s+skills?|skills?\s*(?:&\s*(?:tools|technologies|interests))?|technologies|tech\s+stack)\s*:?$", re.I)),
    ("experience", re.compile(r"^(?:work\s+experience|professional\s+experience|experience|internships?|employment(?:\s+history)?|industry\s+experience)\s*:?$", re.I)),
    ("oss", re.compile(r"^(?:open[- ]source(?:\s+contributions?)?|contributions?)\s*:?$", re.I)),
    ("projects", re.compile(r"^(?:(?:technical|personal|academic|key|selected|featured)\s+projects?|projects?)\s*:?$", re.I)),
    ("education", re.compile(r"^(?:education|academic\s+background|academics?)\s*:?$", re.I)),
    ("certificates", re.compile(r"^(?:certifications?|certificates?|licenses?\s*(?:&\s*certifications?)?)\s*:?$", re.I)),
    ("achievements", re.compile(r"^(?:achievements?(?:\s*&\s*(?:activities|awards?|honors?))?|honors?\s*(?:&\s*(?:awards?|achievements?))?|awards?(?:\s*&\s*(?:achievements?|honors?))?|competitive\s+programming|coding\s+profiles?|scholastic\s+achievements?)\s*:?$", re.I)),
    ("other", re.compile(r"^(?:positions?\s+of\s+responsibility|leadership(?:\s*&\s*extracurriculars?)?|extracurricular(?:\s+activities)?|relevant\s+coursework|coursework|(?:research\s+)?publications?|summary|objective|profile)\s*:?$", re.I)),
]

COURSEWORK_OR_SOFT_IGNORE = {
    "data structures", "algorithms", "data structures and algorithms", "data structures & algorithms",
    "dsa", "oop", "oops", "object oriented programming", "object-oriented programming",
    "dbms", "database management systems", "operating systems", "os", "computer networks", "cn",
    "system design", "low level design", "lld", "high level design", "hld",
    "software engineering", "agile", "scrum", "problem solving", "leadership", "teamwork",
    "communication", "time management", "critical thinking", "adaptability", "machine learning",
    "deep learning", "artificial intelligence", "computer vision", "nlp", "natural language processing",
    "generative ai", "gen ai", "full stack development", "web development", "backend development",
    "frontend development", "cloud computing", "distributed systems", "microservices",
    "rest api", "rest apis", "restful apis", "ci/cd", "vs code", "vscode", "postman",
    "intellij", "intellij idea", "eclipse", "pycharm", "jupyter", "colab", "google colab",
    "vercel", "render", "netlify", "heroku", "railway",
}

KNOWN_STACK_MAP: list[tuple[str, re.Pattern[str]]] = [
    ("python", re.compile(r"\bpython\b", re.I)),
    ("javascript", re.compile(r"\b(?:javascript|js)\b", re.I)),
    ("typescript", re.compile(r"\b(?:typescript|ts)\b", re.I)),
    ("java", re.compile(r"\bjava\b", re.I)),
    ("go", re.compile(r"\b(?:golang|go)\b", re.I)),
    ("rust", re.compile(r"\brust\b", re.I)),
    ("cpp", re.compile(r"(?:c\+\+|\bcpp\b)", re.I)),
    ("react", re.compile(r"\breact(?:\.js|js)?\b", re.I)),
    ("nextjs", re.compile(r"\bnext(?:\.js|js)\b", re.I)),
    ("nodejs", re.compile(r"\bnode(?:\.js|js)\b", re.I)),
    ("express", re.compile(r"\bexpress(?:\.js|js)?\b", re.I)),
    ("fastapi", re.compile(r"\bfastapi\b", re.I)),
    ("flask", re.compile(r"\bflask\b", re.I)),
    ("django", re.compile(r"\bdjango\b", re.I)),
    ("springboot", re.compile(r"\bspring\s*boot\b", re.I)),
    ("postgresql", re.compile(r"\bpostgres(?:ql)?\b", re.I)),
    ("mysql", re.compile(r"\bmysql\b", re.I)),
    ("mongodb", re.compile(r"\bmongo(?:db)?\b", re.I)),
    ("redis", re.compile(r"\bredis\b", re.I)),
    ("docker", re.compile(r"\bdocker\b", re.I)),
    ("kubernetes", re.compile(r"\b(?:kubernetes|k8s)\b", re.I)),
    ("graphql", re.compile(r"\bgraphql\b", re.I)),
    ("prisma", re.compile(r"\bprisma\b", re.I)),
    ("tailwind", re.compile(r"\btailwind(?:css)?\b", re.I)),
]

BULLET_PREFIX_RE = re.compile(r"^\s*(?:[•\-\*◦▪▸➢➤►·●]|(?:\d+\.))\s+")
DATE_HINT_RE = re.compile(
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
    r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|present|current|ongoing|"
    r"summer|winter|spring|fall|20[12]\d)\b",
    re.I,
)


@dataclass
class PositionedLine:
    page: int
    y: float
    text: str


@dataclass
class PositionedLink:
    page: int
    y: float
    url: str


def _clean_url(u: str) -> str:
    return u.strip().rstrip(".,;)]>/")


def extract_positioned_pdf(pdf_path: str) -> tuple[list[PositionedLine], list[PositionedLink], int]:
    lines: list[PositionedLine] = []
    links: list[PositionedLink] = []
    page_count = 1

    try:
        import fitz  # PyMuPDF

        doc = fitz.open(pdf_path)
        page_count = len(doc)
        for p_idx, page in enumerate(doc):
            d = page.get_text("dict")
            raw_spans: list[tuple[float, float, str]] = []
            for block in d.get("blocks", []):
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    bbox = line.get("bbox", [0, 0, 0, 0])
                    y_mid = (bbox[1] + bbox[3]) / 2.0
                    x_left = bbox[0]
                    txt = "".join(sp.get("text", "") for sp in line.get("spans", [])).strip()
                    if txt:
                        raw_spans.append((y_mid, x_left, txt))
            # Sort top-to-bottom, left-to-right, merging spans on the exact same horizontal row (within 3pt)
            raw_spans.sort(key=lambda t: (round(t[0] / 3.0), t[1]))
            merged_row_y: Optional[float] = None
            merged_parts: list[str] = []
            for y_mid, _, txt in raw_spans:
                if merged_row_y is not None and abs(y_mid - merged_row_y) <= 3.2:
                    merged_parts.append(txt)
                else:
                    if merged_parts and merged_row_y is not None:
                        lines.append(PositionedLine(page=p_idx, y=merged_row_y, text="  ".join(merged_parts)))
                    merged_row_y = y_mid
                    merged_parts = [txt]
            if merged_parts and merged_row_y is not None:
                lines.append(PositionedLine(page=p_idx, y=merged_row_y, text="  ".join(merged_parts)))

            for lnk in page.get_links():
                uri = lnk.get("uri")
                rect = lnk.get("from")
                if uri:
                    y_l = ((rect.y0 + rect.y1) / 2.0) if rect else 0.0
                    links.append(PositionedLink(page=p_idx, y=y_l, url=_clean_url(uri)))
        doc.close()
    except ImportError:
        from pypdf import PdfReader

        reader = PdfReader(pdf_path)
        page_count = len(reader.pages)
        for p_idx, page in enumerate(reader.pages):
            txt = page.extract_text() or ""
            for idx, l_txt in enumerate(txt.splitlines()):
                if l_txt.strip():
                    lines.append(PositionedLine(page=p_idx, y=float(idx * 12), text=l_txt.strip()))
            for annot in page.get("/Annots") or []:
                obj = annot.get_object()
                a = obj.get("/A")
                rect = obj.get("/Rect")
                if a and "/URI" in a:
                    y_l = float(rect[1]) if rect else 0.0
                    links.append(PositionedLink(page=p_idx, y=y_l, url=_clean_url(str(a["/URI"]))))

    return lines, links, page_count


def _detect_section(line_text: str) -> Optional[str]:
    cleaned = re.sub(r"[\|\u2014\u2013\-_=]+$", "", line_text.strip()).strip()
    if len(cleaned) > 48:
        return None
    for sec_name, pat in SECTION_PATTERNS:
        if pat.match(cleaned):
            return sec_name
    return None


def _parse_skills_section(sec_lines: list[PositionedLine]) -> list[str]:
    skills: list[str] = []
    seen: set[str] = set()
    for pl in sec_lines:
        txt = BULLET_PREFIX_RE.sub("", pl.text).strip()
        if not txt:
            continue
        # Strip leading category label like "Languages:" or "Frameworks & Libraries:"
        if ":" in txt:
            prefix, rest = txt.split(":", 1)
            if len(prefix.split()) <= 5:
                if any(cw in prefix.lower() for cw in ("coursework", "concepts", "fundamentals", "soft", "interest")):
                    continue
                txt = rest
        # Remove parenthetical qualifiers like "Python (Proficient)" -> "Python"
        txt = re.sub(r"\([^)]*\)", "", txt)
        for token in re.split(r"[,|•;]+|\s{2,}", txt):
            s = token.strip(" .:-–—")
            if not s or len(s) < 2 or len(s) > 28:
                continue
            low = s.lower()
            if low in COURSEWORK_OR_SOFT_IGNORE or low in seen:
                continue
            if re.search(r"\b(?:proficient|familiar|intermediate|advanced|beginner|experience|years)\b", low):
                continue
            seen.add(low)
            skills.append(s)
    return skills


def _group_bullets_and_headers(sec_lines: list[PositionedLine]) -> list[tuple[list[PositionedLine], list[str]]]:
    """Group a section (Experience or Projects) into [(header_lines, bullets), ...]."""
    blocks: list[tuple[list[PositionedLine], list[str]]] = []
    cur_headers: list[PositionedLine] = []
    cur_bullets: list[str] = []

    for pl in sec_lines:
        t = pl.text.strip()
        if not t:
            continue
        is_bullet = bool(BULLET_PREFIX_RE.match(t))
        if is_bullet:
            b_clean = BULLET_PREFIX_RE.sub("", t).strip()
            if not cur_headers and not blocks:
                cur_headers = [PositionedLine(page=pl.page, y=pl.y, text="Entry")]
            cur_bullets.append(b_clean)
        else:
            # Determine if this is a wrapped continuation of the previous bullet vs a new entry header
            has_header_markers = bool(
                "|" in t
                or re.search(r"\b(?:github|live\s*demo|source\s*code)\b", t, re.I)
                or re.search(r"\b(?:20[12]\d|present|current)\b", t, re.I)
            )
            looks_like_continuation = (
                bool(cur_bullets)
                and (
                    t[0].islower()
                    or t[0] in ("~", "(", "[", "+", "%")
                    or (not cur_bullets[-1].endswith((".", "!", "?")) and not has_header_markers)
                )
            )
            if looks_like_continuation:
                cur_bullets[-1] = f"{cur_bullets[-1]} {t}".strip()
            else:
                if cur_bullets:
                    blocks.append((cur_headers, cur_bullets))
                    cur_headers = [pl]
                    cur_bullets = []
                else:
                    cur_headers.append(pl)

    if cur_headers or cur_bullets:
        blocks.append((cur_headers, cur_bullets))
    return blocks


def _parse_experiences(sec_lines: list[PositionedLine]) -> list[ExperienceInput]:
    exps: list[ExperienceInput] = []
    for headers, bullets in _group_bullets_and_headers(sec_lines):
        if not bullets and not headers:
            continue
        h_texts = [h.text.strip() for h in headers if h.text.strip()]
        first = h_texts[0] if h_texts else "Software Engineer"
        second = h_texts[1] if len(h_texts) > 1 else ""
        combined_h = " | ".join(h_texts)

        dur_m = re.search(
            r"((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+\d{4}\s*[\-–—to]+\s*(?:Present|Current|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+\d{4})|\b20\d{2}\s*[\-–—]\s*(?:Present|20\d{2})\b)",
            combined_h,
            re.I,
        )
        duration = dur_m.group(1) if dur_m else None

        parts = [p.strip() for p in re.split(r"\s{2,}|\s*\|\s*|\s*[–—]\s*", first) if p.strip()]
        if duration:
            parts = [p for p in parts if duration not in p] or parts
        role = parts[0] if parts else first[:60]
        company = parts[1] if len(parts) > 1 else (second.split("  ")[0].strip() if second else "Organization")
        is_intern = bool(re.search(r"\b(?:intern|internship|trainee|apprentice|fellow)\b", f"{role} {company}", re.I))
        exps.append(
            ExperienceInput(
                role=role[:80],
                company=company[:80],
                duration=duration,
                bullets=bullets,
                is_internship=is_intern,
            )
        )
    return exps


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def _extract_claimed_stack_for_project(header_text: str, bullets: list[str]) -> list[str]:
    corpus = f"{header_text} {' '.join(bullets)}"
    found: list[str] = []
    for canonical, pat in KNOWN_STACK_MAP:
        if pat.search(corpus):
            found.append(canonical)
    return found[:8]


def _parse_projects(
    sec_lines: list[PositionedLine],
    all_positioned_links: list[PositionedLink],
    repo_urls: list[str],
    live_urls: list[str],
) -> list[ProjectInput]:
    blocks = _group_bullets_and_headers(sec_lines)
    projects: list[ProjectInput] = []
    used_repos: set[str] = set()
    used_lives: set[str] = set()

    for idx, (headers, bullets) in enumerate(blocks):
        if not headers and not bullets:
            continue
        h_text = " | ".join(h.text.strip() for h in headers)
        raw_title = re.split(r"\s*\|\s*|\s+[–—\-]\s+|\s{2,}", headers[0].text.strip())[0] if headers else f"Project {idx + 1}"
        name = re.sub(r"\b(?:github|live\s*demo|demo|link|source\s*code|repo)\b", "", raw_title, flags=re.I).strip(" |:-–—") or f"Project {idx + 1}"

        # Determine vertical Y window for this project block on its page
        block_pages = {h.page for h in headers}
        y_min = min((h.y for h in headers), default=0.0) - 14.0
        if idx + 1 < len(blocks) and blocks[idx + 1][0] and blocks[idx + 1][0][0].page in block_pages:
            y_max = blocks[idx + 1][0][0].y - 4.0
        else:
            y_max = y_min + 160.0

        gh_url: Optional[str] = None
        lv_url: Optional[str] = None

        # 1. Coordinate-based PDF annotation match
        for plink in all_positioned_links:
            if plink.page in block_pages and y_min <= plink.y <= y_max:
                u = plink.url
                if u in repo_urls and u not in used_repos and not gh_url:
                    gh_url = u
                    used_repos.add(u)
                elif u in live_urls and u not in used_lives and not lv_url:
                    lv_url = u
                    used_lives.add(u)

        # 2. Slug / name similarity match for GitHub repo URL
        if not gh_url:
            proj_slug = _slug(name)
            for r_url in repo_urls:
                if r_url in used_repos:
                    continue
                repo_slug = _slug(r_url.rstrip("/").split("/")[-1])
                if proj_slug and repo_slug and (proj_slug in repo_slug or repo_slug in proj_slug):
                    gh_url = r_url
                    used_repos.add(r_url)
                    break

        claimed = _extract_claimed_stack_for_project(h_text, bullets)
        projects.append(
            ProjectInput(
                name=name[:80],
                bullets=bullets,
                claimed_stack=claimed,
                github_url=gh_url,
                live_url=lv_url,
            )
        )

    # Also ensure any remaining unattached GitHub repo links found in the PDF (e.g., OSS org repos or unparsed projects) are audited
    for r_url in repo_urls:
        if r_url not in used_repos and len(projects) < 5:
            repo_name = r_url.rstrip("/").split("/")[-1]
            projects.append(
                ProjectInput(
                    name=repo_name,
                    bullets=[],
                    claimed_stack=[],
                    github_url=r_url,
                    live_url=None,
                )
            )
            used_repos.add(r_url)

    return projects


def parse_pdf_to_payload(
    pdf_path: str,
    archetype: Archetype = "general_swe",
    job_description: Optional[str] = None,
) -> ParsedResumePayload:
    p_lines, p_links, page_count = extract_positioned_pdf(pdf_path)
    raw_text = "\n".join(pl.text for pl in p_lines)

    plain_urls = [_clean_url(u) for u in re.findall(r"https?://[^\s\)\],>\"']+", raw_text)]
    all_links = list(dict.fromkeys([pl.url for pl in p_links] + plain_urls))

    # Candidate name (first non-link, non-email top header line) & email
    email_m = re.search(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", raw_text)
    candidate_email = email_m.group(0) if email_m else None
    if not candidate_email:
        for u in all_links:
            if u.lower().startswith("mailto:"):
                candidate_email = u.split(":", 1)[1].split("?")[0].strip()
                break

    candidate_name = Path(pdf_path).stem
    for pl in p_lines[:5]:
        cand = pl.text.split("  ")[0].strip()
        if cand and "@" not in cand and "http" not in cand.lower() and not re.search(r"\d{4,}", cand) and 2 <= len(cand.split()) <= 5:
            candidate_name = cand
            break

    # GitHub username, repo links, PR links, live links, CP handles
    github_username: Optional[str] = None
    repo_urls: list[str] = []
    pr_urls: list[str] = []
    live_urls: list[str] = []
    coding_profiles: dict[str, str] = {}

    RESERVED_GH = {"followers", "following", "repositories", "stars", "orgs", "settings", "pulls", "issues", "gist"}

    for u in all_links:
        if u.lower().startswith(("mailto:", "tel:")):
            continue
        pr_m = re.match(r"https?://(?:www\.)?github\.com/([^/]+)/([^/]+)/pull/(\d+)", u, re.I)
        gl_mr = re.match(r"https?://(?:www\.)?gitlab\.com/.+/-/merge_requests/\d+", u, re.I)
        if pr_m or gl_mr:
            if u not in pr_urls:
                pr_urls.append(u)
            continue

        gh_prof = re.match(r"https?://(?:www\.)?github\.com/([A-Za-z0-9_-]+)/?$", u, re.I)
        if gh_prof:
            if not github_username and gh_prof.group(1).lower() not in RESERVED_GH:
                github_username = gh_prof.group(1)
            continue

        gh_repo = re.match(r"https?://(?:www\.)?github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)", u, re.I)
        if gh_repo:
            owner, repo = gh_repo.group(1), gh_repo.group(2).removesuffix(".git")
            if repo.lower() not in RESERVED_GH:
                clean_repo = f"https://github.com/{owner}/{repo}"
                if clean_repo not in repo_urls:
                    repo_urls.append(clean_repo)
            continue

        cf_m = re.search(r"codeforces\.com/profile/([A-Za-z0-9_.-]+)", u, re.I)
        if cf_m:
            coding_profiles.setdefault("codeforces", cf_m.group(1))
            continue

        lc_m = re.search(r"leetcode\.com/(?:u/)?([A-Za-z0-9_.-]+)", u, re.I)
        if lc_m and lc_m.group(1).lower() not in {"problemset", "contest", "discuss", "explore"}:
            coding_profiles.setdefault("leetcode", lc_m.group(1))
            continue

        if not re.search(r"(linkedin\.com|geeksforgeeks\.org|codechef\.com|hackerrank\.com|kaggle\.com|medium\.com|\.edu\.in|\.ac\.in|drive\.google\.com|docs\.google\.com)", u, re.I):
            if u.startswith("http") and u not in live_urls:
                live_urls.append(u)

    # Fallback github_username inference if candidate only linked personal repos
    if not github_username and repo_urls:
        owners = [u.split("/")[3] for u in repo_urls]
        if len(owners) >= 2 and owners[0].lower() == owners[1].lower():
            github_username = owners[0]

    # Split lines into semantic sections
    sections: dict[str, list[PositionedLine]] = {
        "header": [], "skills": [], "experience": [], "oss": [],
        "projects": [], "education": [], "certificates": [], "achievements": [], "other": [],
    }
    cur_sec = "header"
    for pl in p_lines:
        sec_hit = _detect_section(pl.text)
        if sec_hit:
            cur_sec = sec_hit
            continue
        sections[cur_sec].append(pl)

    skills = _parse_skills_section(sections["skills"])
    experiences = _parse_experiences(sections["experience"])
    projects = _parse_projects(sections["projects"], p_links, repo_urls, live_urls)

    # Hackathons from achievements + raw_text
    hackathons: list[str] = []
    seen_h: set[str] = set()
    for pl in sections["achievements"] + p_lines:
        t = BULLET_PREFIX_RE.sub("", pl.text).strip()
        if len(t) < 8:
            continue
        if re.search(r"\b(hackathon|ideathon|datathon|codeathon|gwoc|smart\s+india|sih\b|hackmol|ethindia|flipkart\s+grid|adobe\s+.*challenge|amazon\s+ml\s+challenge)\b", t, re.I) or (
            pl in sections["achievements"] and re.search(r"\b(winner|finalist|runner[- ]?up|1st|2nd|3rd|first\s+place|second\s+place|third\s+place|podium)\b", t, re.I)
        ):
            key = t.lower()
            if key not in seen_h:
                seen_h.add(key)
                hackathons.append(t)

    # Certificates from certificates section + known cert patterns
    certificates: list[str] = []
    seen_c: set[str] = set()
    for pl in sections["certificates"]:
        t = BULLET_PREFIX_RE.sub("", pl.text).strip()
        if len(t) >= 4 and t.lower() not in seen_c:
            seen_c.add(t.lower())
            certificates.append(t)
    for pl in p_lines:
        t = BULLET_PREFIX_RE.sub("", pl.text).strip()
        if re.search(r"\b(aws\s+certified|oracle\s+certified|azure\s+certified|google\s+cloud\s+certified|cka\b|ckad\b|mongodb\s+.*associate|sap\s+certified|udacity|udemy|coursera|nptel)\b", t, re.I):
            if t.lower() not in seen_c:
                seen_c.add(t.lower())
                certificates.append(t)

    return ParsedResumePayload(
        candidate_name=candidate_name,
        candidate_email=candidate_email,
        github_username=github_username,
        raw_text=raw_text,
        all_links=all_links,
        skills=skills,
        experiences=experiences,
        projects=projects,
        oss_pr_urls=pr_urls,
        coding_profiles=coding_profiles,
        hackathons=hackathons,
        certificates=certificates,
        page_count=page_count,
        archetype=archetype,
        job_description=job_description,
    )
