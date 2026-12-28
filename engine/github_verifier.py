from __future__ import annotations

import asyncio
import json
import os
import re
import time
from datetime import datetime
from typing import Any, Optional

import httpx

from .models import HygieneSignals, PRVerificationResult, ProjectInput, RepoAuditResult

CACHE_TTL = int(os.getenv("CACHE_TTL_SECONDS", "86400"))
_CACHE: dict[str, tuple[float, Any]] = {}

KNOWN_CLONE_PATTERNS = [
    "adrianhajdin",
    "codewithantonio",
    "javascriptmastery",
    "codewithharry",
    "apnacollege",
    "netflix-clone",
    "spotify-clone",
    "amazon-clone",
    "airbnb-clone",
    "instagram-clone",
    "twitter-clone",
    "uber-clone",
    "whatsapp-clone",
    "discord-clone",
    "youtube-clone",
    "chatgpt-clone",
    "ecommerce-clone",
    "todo-app",
    "todo-list",
    "weather-app",
    "calculator-app",
    "tic-tac-toe",
    "snake-game",
    "expense-tracker",
    "notes-app",
    "portfolio-template",
]

STACK_ALIASES = {
    "js": "javascript",
    "ts": "typescript",
    "py": "python",
    "golang": "go",
    "postgres": "postgresql",
    "pg": "postgresql",
    "mongo": "mongodb",
    "next": "nextjs",
    "next.js": "nextjs",
    "node": "nodejs",
    "node.js": "nodejs",
    "reactjs": "react",
    "react.js": "react",
    "expressjs": "express",
    "tailwindcss": "tailwind",
    "k8s": "kubernetes",
    "websockets": "websocket",
    "ws": "websocket",
    "socketio": "socket.io",
}

REPO_FIELDS_FRAGMENT = """
fragment RepoFields on Repository {
  isFork
  isArchived
  diskUsage
  homepageUrl
  pushedAt
  templateRepository { nameWithOwner }
  releases(first: 1) { totalCount }
  languages(first: 10, orderBy: { field: SIZE, direction: DESC }) {
    edges { size node { name } }
  }
  rootTree: object(expression: "HEAD:") {
    ... on Tree { entries { name type } }
  }
  readme: object(expression: "HEAD:README.md") { ... on Blob { text } }
  readmeLower: object(expression: "HEAD:readme.md") { ... on Blob { text } }
  pkgJson: object(expression: "HEAD:package.json") { ... on Blob { text } }
  goMod: object(expression: "HEAD:go.mod") { ... on Blob { text } }
  reqTxt: object(expression: "HEAD:requirements.txt") { ... on Blob { text } }
  cargoToml: object(expression: "HEAD:Cargo.toml") { ... on Blob { text } }
  pomXml: object(expression: "HEAD:pom.xml") { ... on Blob { text } }
  defaultBranchRef {
    target {
      ... on Commit {
        history(first: 30) {
          totalCount
          nodes {
            committedDate
            messageHeadline
            author {
              email
              name
              user { login }
            }
          }
        }
      }
    }
  }
}
"""


def _cache_get(key: str) -> Any:
    hit = _CACHE.get(key)
    if not hit:
        return None
    ts, val = hit
    if time.time() - ts > CACHE_TTL:
        _CACHE.pop(key, None)
        return None
    return val


def _cache_set(key: str, val: Any) -> None:
    _CACHE[key] = (time.time(), val)


def normalize_tech(name: str) -> str:
    cleaned = re.sub(r"[^a-z0-9.+#-]", "", name.lower().strip())
    return STACK_ALIASES.get(cleaned, cleaned)


def parse_github_repo_url(url: Optional[str]) -> Optional[tuple[str, str]]:
    if not url:
        return None
    m = re.search(r"github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)(?:/|$)", url.strip())
    if not m:
        return None
    owner, repo = m.group(1), m.group(2)
    if repo.endswith(".git"):
        repo = repo[:-4]
    if repo.lower() in {"pull", "issues", "actions", "blob", "tree"}:
        return None
    return owner, repo


def parse_pr_or_mr_url(url: str) -> Optional[tuple[str, str, str, int]]:
    gh = re.search(r"github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/pull/(\d+)", url)
    if gh:
        return ("github", gh.group(1), gh.group(2), int(gh.group(3)))
    gl = re.search(r"gitlab\.com/(.+?)/-/merge_requests/(\d+)", url)
    if gl:
        return ("gitlab", gl.group(1), "", int(gl.group(2)))
    return None


async def check_live_url(
    resume_url: Optional[str],
    gh_homepage: Optional[str] = None,
    readme_text: str = "",
) -> str:
    candidate_url = resume_url or gh_homepage
    if not candidate_url and readme_text:
        m = re.search(
            r'https?://(?:[a-zA-Z0-9-]+\.(?:vercel\.app|netlify\.app|onrender\.com|fly\.dev|railway\.app)|[a-zA-Z0-9-]+\.[a-z]{2,}(?:/[^\s\)"\']*)?)',
            readme_text,
        )
        if m and "github.com" not in m.group(0) and "shields.io" not in m.group(0):
            candidate_url = m.group(0)

    if not candidate_url:
        return "missing"

    cache_key = f"live:{candidate_url}"
    cached = _cache_get(cache_key)
    if cached:
        return cached

    status = "broken"
    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=4.0) as client:
            resp = await client.head(candidate_url)
            if resp.status_code == 405:
                resp = await client.get(candidate_url)
            if 200 <= resp.status_code < 400:
                status = "ok"
            elif resp.status_code in (502, 503, 504):
                status = "cold_start"
            else:
                status = "broken"
    except httpx.TimeoutException:
        status = "cold_start"
    except httpx.HTTPError:
        status = "broken"

    _cache_set(cache_key, status)
    return status


def _extract_manifest_tokens(repo_data: dict[str, Any]) -> set[str]:
    tokens: set[str] = set()
    for edge in (repo_data.get("languages") or {}).get("edges", []):
        node_name = (edge.get("node") or {}).get("name")
        if node_name:
            tokens.add(normalize_tech(node_name))

    root_entries = [e["name"].lower() for e in (repo_data.get("rootTree") or {}).get("entries", [])]
    if any("docker" in name for name in root_entries):
        tokens.add("docker")
    if ".github" in root_entries:
        tokens.add("githubactions")
        tokens.add("ci/cd")

    for blob_key in ("pkgJson", "goMod", "reqTxt", "cargoToml", "pomXml"):
        blob = repo_data.get(blob_key)
        text = (blob or {}).get("text") or ""
        if not text:
            continue
        low = text.lower()
        for tech in [
            "react", "next", "nextjs", "express", "fastapi", "django", "flask",
            "redis", "postgres", "postgresql", "pg", "prisma", "mongoose", "mongodb",
            "tailwind", "typescript", "websocket", "ws", "socket.io", "graphql",
            "kafka", "grpc", "prometheus", "docker", "kubernetes", "aws", "jwt",
            "vite", "redux", "zustand", "sqlalchemy", "gin", "fiber", "tokio",
            "axum", "actix", "spring", "mysql", "sqlite",
        ]:
            if tech in low:
                tokens.add(normalize_tech(tech))

    return tokens


def _detect_clone_classification(
    repo_data: dict[str, Any],
    owner: str,
    repo_name: str,
    candidate_handle: Optional[str],
    author_commits: int,
    author_share: float,
    total_commits: int,
    active_days: int,
) -> str:
    if repo_data.get("isFork") and author_commits == 0:
        return "likely_clone"

    readme = ((repo_data.get("readme") or {}).get("text") or "") + ((repo_data.get("readmeLower") or {}).get("text") or "")
    pkg_text = (repo_data.get("pkgJson") or {}).get("text") or ""
    combined = f"{repo_name} {readme[:1500]} {pkg_text[:1000]}".lower()

    if any(pat in combined for pat in KNOWN_CLONE_PATTERNS):
        if author_commits <= 3 and active_days <= 1:
            return "likely_clone"
        return "template_customized"

    # Foreign git history check
    if total_commits >= 5 and candidate_handle and author_share < 0.10:
        return "likely_clone"

    # Single-commit dump of a large repo
    if total_commits <= 2 and (repo_data.get("diskUsage") or 0) > 500 and active_days == 0:
        return "likely_clone"

    if repo_data.get("templateRepository") is not None:
        return "template_customized" if author_commits >= 10 else "likely_clone"

    return "original"


async def audit_projects_batch(
    projects: list[ProjectInput],
    candidate_handle: Optional[str],
    candidate_email: Optional[str],
) -> list[RepoAuditResult]:
    top_projects = projects[:3]
    raw_tok = os.getenv("GITHUB_TOKEN", "").strip()
    token = raw_tok if (len(raw_tok) >= 20 and not raw_tok.startswith("your_")) else ""

    parsed_map: dict[int, tuple[str, str]] = {}
    for idx, proj in enumerate(top_projects):
        parsed = parse_github_repo_url(proj.github_url)
        if parsed:
            parsed_map[idx] = parsed

    graphql_results: dict[int, Optional[dict[str, Any]]] = {}

    if parsed_map and token:
        uncached: dict[int, tuple[str, str]] = {}
        for idx, (owner, name) in parsed_map.items():
            cached = _cache_get(f"gh_repo:{owner}/{name}")
            if cached is not None:
                graphql_results[idx] = cached
            else:
                uncached[idx] = (owner, name)

        if uncached:
            query_parts = []
            for idx, (owner, name) in uncached.items():
                safe_owner = owner.replace('"', "")
                safe_name = name.replace('"', "")
                query_parts.append(
                    f'repo{idx}: repository(owner: "{safe_owner}", name: "{safe_name}") {{ ...RepoFields }}'
                )
            query = f"query BatchAudit {{ {' '.join(query_parts)} }} {REPO_FIELDS_FRAGMENT}"
            try:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    resp = await client.post(
                        "https://api.github.com/graphql",
                        headers={
                            "Authorization": f"Bearer {token}",
                            "Accept": "application/vnd.github+json",
                        },
                        json={"query": query},
                    )
                if resp.status_code == 200:
                    payload_j = resp.json()
                    data = (payload_j.get("data") or {})
                    gql_errors = payload_j.get("errors") or []
                    not_found_aliases = {
                        err.get("path", [None])[0]
                        for err in gql_errors
                        if err.get("type") == "NOT_FOUND" and err.get("path")
                    }
                    for idx, (owner, name) in uncached.items():
                        alias = f"repo{idx}"
                        repo_obj = data.get(alias)
                        if repo_obj is not None:
                            graphql_results[idx] = repo_obj
                            _cache_set(f"gh_repo:{owner}/{name}", repo_obj)
                        elif alias in not_found_aliases:
                            graphql_results[idx] = None
            except httpx.HTTPError:
                pass

    # Authenticated (or unauthenticated) REST fallback for any repo not resolved via GraphQL
    missing_indices = [idx for idx in parsed_map if idx not in graphql_results]
    if missing_indices:
        rest_headers = {"Accept": "application/vnd.github+json"}
        if token:
            rest_headers["Authorization"] = f"Bearer {token}"
        async with httpx.AsyncClient(timeout=12.0) as client:
            for idx in missing_indices:
                owner, name = parsed_map[idx]
                cached = _cache_get(f"gh_rest:{owner}/{name}")
                if cached is not None:
                    graphql_results[idx] = cached
                    continue
                try:
                    r = await client.get(
                        f"https://api.github.com/repos/{owner}/{name}",
                        headers=rest_headers,
                    )
                    if r.status_code == 401 and "Authorization" in rest_headers:
                        rest_headers.pop("Authorization", None)
                        r = await client.get(
                            f"https://api.github.com/repos/{owner}/{name}",
                            headers=rest_headers,
                        )
                    if r.status_code == 200:
                        j = r.json()
                        # Map REST payload into the minimal GraphQL-like shape
                        synth = {
                            "isFork": j.get("fork", False),
                            "isArchived": j.get("archived", False),
                            "diskUsage": j.get("size", 0),
                            "homepageUrl": j.get("homepage") or None,
                            "pushedAt": j.get("pushed_at"),
                            "templateRepository": j.get("template_repository"),
                            "releases": {"totalCount": 0},
                            "languages": {
                                "edges": [{"size": 1, "node": {"name": j["language"]}}]
                                if j.get("language")
                                else []
                            },
                            "rootTree": {"entries": []},
                            "defaultBranchRef": None,
                        }
                        # Fetch root tree + README via raw CDN (does not burn REST quota)
                        tree_r = await client.get(f"https://api.github.com/repos/{owner}/{name}/contents", headers=rest_headers)
                        if tree_r.status_code == 200 and isinstance(tree_r.json(), list):
                            synth["rootTree"] = {
                                "entries": [{"name": it["name"], "type": it["type"]} for it in tree_r.json()]
                            }
                        raw_readme = await client.get(
                            f"https://raw.githubusercontent.com/{owner}/{name}/HEAD/README.md"
                        )
                        if raw_readme.status_code == 200:
                            synth["readme"] = {"text": raw_readme.text[:4000]}
                        for fname, bkey in [
                            ("package.json", "pkgJson"),
                            ("frontend/package.json", "fePkgJson"),
                            ("client/package.json", "clientPkgJson"),
                            ("server/package.json", "serverPkgJson"),
                            ("backend/package.json", "bePkgJson"),
                            ("go.mod", "goMod"),
                            ("requirements.txt", "reqTxt"),
                            ("backend/requirements.txt", "beReqTxt"),
                            ("pyproject.toml", "pyprojectToml"),
                            ("backend/pyproject.toml", "bePyprojectToml"),
                            ("Cargo.toml", "cargoToml"),
                        ]:
                            raw_m = await client.get(
                                f"https://raw.githubusercontent.com/{owner}/{name}/HEAD/{fname}"
                            )
                            if raw_m.status_code == 200:
                                prev = (synth.get(bkey) or {}).get("text", "")
                                synth[bkey] = {"text": (prev + "\n" + raw_m.text[:4000]).strip()}
                        commits_r = await client.get(
                            f"https://api.github.com/repos/{owner}/{name}/commits?per_page=30",
                            headers=rest_headers,
                        )
                        if commits_r.status_code == 200 and isinstance(commits_r.json(), list):
                            nodes = []
                            for c in commits_r.json():
                                nodes.append(
                                    {
                                        "committedDate": (c.get("commit") or {}).get("author", {}).get("date"),
                                        "messageHeadline": (c.get("commit") or {}).get("message", "").splitlines()[0],
                                        "author": {
                                            "email": (c.get("commit") or {}).get("author", {}).get("email"),
                                            "name": (c.get("commit") or {}).get("author", {}).get("name"),
                                            "user": {"login": (c.get("author") or {}).get("login")},
                                        },
                                    }
                                )
                            synth["defaultBranchRef"] = {
                                "target": {"history": {"totalCount": len(nodes), "nodes": nodes}}
                            }
                        graphql_results[idx] = synth
                        _cache_set(f"gh_rest:{owner}/{name}", synth)
                    elif r.status_code in (403, 429):
                        graphql_results[idx] = {"_rate_limited": True}
                    elif r.status_code == 404:
                        graphql_results[idx] = None
                except httpx.HTTPError:
                    pass

    audits: list[RepoAuditResult] = []
    for idx, proj in enumerate(top_projects):
        if idx not in parsed_map:
            live_status = await check_live_url(proj.live_url)
            audits.append(
                RepoAuditResult(
                    project_name=proj.name,
                    github_url=proj.github_url,
                    live_url=proj.live_url,
                    status="unlinked_neutral",
                    claimed_stack=proj.claimed_stack,
                    hygiene=HygieneSignals(live_url_status=live_status),
                )
            )
            continue

        owner, repo_name = parsed_map[idx]
        repo_data = graphql_results.get(idx)
        if isinstance(repo_data, dict) and repo_data.get("_rate_limited"):
            live_status = await check_live_url(proj.live_url)
            audits.append(
                RepoAuditResult(
                    project_name=proj.name,
                    github_url=proj.github_url,
                    live_url=proj.live_url,
                    status="rate_limited",
                    claimed_stack=proj.claimed_stack,
                    hygiene=HygieneSignals(live_url_status=live_status),
                )
            )
            continue
        if repo_data is None:
            live_status = await check_live_url(proj.live_url)
            audits.append(
                RepoAuditResult(
                    project_name=proj.name,
                    github_url=proj.github_url,
                    live_url=proj.live_url,
                    status="private_or_404",
                    claimed_stack=proj.claimed_stack,
                    hygiene=HygieneSignals(live_url_status=live_status),
                    flags=["private_or_404_link"],
                )
            )
            continue

        # Parse commits & authorship
        hist = ((repo_data.get("defaultBranchRef") or {}).get("target") or {}).get("history") or {}
        nodes = hist.get("nodes") or []
        total_commits = hist.get("totalCount") or len(nodes)

        authors_seen: set[str] = set()
        author_commits = 0
        dates: list[datetime] = []
        cand_handle_low = (candidate_handle or owner).lower()
        cand_email_low = (candidate_email or "").lower()

        for node in nodes:
            dt_str = node.get("committedDate")
            if dt_str:
                try:
                    dates.append(datetime.fromisoformat(dt_str.replace("Z", "+00:00")))
                except ValueError:
                    pass
            author = node.get("author") or {}
            login = ((author.get("user") or {}).get("login") or "").lower()
            email = (author.get("email") or "").lower()
            identity = login or email or (author.get("name") or "").lower()
            if identity:
                authors_seen.add(identity)
            if (login and login == cand_handle_low) or (cand_email_low and email == cand_email_low):
                author_commits += 1

        sample_count = max(len(nodes), 1)
        author_share = author_commits / sample_count if nodes else 0.0
        estimated_author_commits = round(total_commits * author_share) if total_commits > len(nodes) else author_commits
        active_days = (max(dates) - min(dates)).days if len(dates) >= 2 else 0

        # Stack truth match (include README + repo languages; avoid false positives when no root manifest exists)
        readme_text = ((repo_data.get("readme") or {}).get("text") or "") or (
            (repo_data.get("readmeLower") or {}).get("text") or ""
        )
        verified_tokens = _extract_manifest_tokens(repo_data)
        if readme_text:
            for tok in re.findall(r"[a-z0-9.+#_-]{2,}", readme_text.lower()):
                verified_tokens.add(normalize_tech(tok))
        claimed_norm = [normalize_tech(s) for s in proj.claimed_stack if s.strip()]
        verified_matched = [s for s in claimed_norm if s in verified_tokens]
        missing_claimed = [s for s in claimed_norm if s not in verified_tokens] if verified_tokens else []

        # Hygiene signals
        root_entries = [e["name"] for e in (repo_data.get("rootTree") or {}).get("entries", [])]
        root_low = [n.lower() for n in root_entries]
        live_status = await check_live_url(proj.live_url, repo_data.get("homepageUrl"), readme_text)

        hygiene = HygieneSignals(
            has_tests=any(
                k in n for n in root_low for k in ("test", "tests", "__tests__", "spec", "pytest.ini", "vitest", "jest")
            ),
            has_ci=".github" in root_low or ".gitlab-ci.yml" in root_low,
            has_docker_or_makefile=any(
                n in root_low for n in ("dockerfile", "docker-compose.yml", "docker-compose.yaml", "makefile")
            ),
            readme_chars=len(readme_text.strip()),
            live_url_status=live_status,
            has_release_or_pkg=((repo_data.get("releases") or {}).get("totalCount") or 0) > 0,
        )

        clone_cls = _detect_clone_classification(
            repo_data=repo_data,
            owner=owner,
            repo_name=repo_name,
            candidate_handle=cand_handle_low,
            author_commits=estimated_author_commits,
            author_share=author_share,
            total_commits=total_commits,
            active_days=active_days,
        )

        is_multi_module = sum(1 for e in (repo_data.get("rootTree") or {}).get("entries", []) if e.get("type") in ("tree", "dir")) >= 2

        audits.append(
            RepoAuditResult(
                project_name=proj.name,
                github_url=proj.github_url,
                live_url=proj.live_url or repo_data.get("homepageUrl"),
                status="scored",
                is_fork=bool(repo_data.get("isFork", False)),
                is_empty=(repo_data.get("diskUsage") or 0) == 0,
                contributor_count=max(len(authors_seen), 1),
                author_commits=estimated_author_commits,
                author_commit_share=round(author_share, 2),
                active_days=active_days,
                is_multi_module=is_multi_module,
                code_kb=int(repo_data.get("diskUsage") or 0),
                claimed_stack=claimed_norm,
                verified_stack=verified_matched,
                missing_claimed_stack=missing_claimed,
                hygiene=hygiene,
                clone_classification=clone_cls,
                readme_excerpt=readme_text[:1200],
                root_entries=root_entries[:25],
            )
        )

    return audits


async def verify_oss_prs(
    pr_urls: list[str],
    candidate_handle: Optional[str],
) -> list[PRVerificationResult]:
    token = os.getenv("GITHUB_TOKEN", "").strip()
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    results: list[PRVerificationResult] = []
    async with httpx.AsyncClient(timeout=8.0) as client:
        for url in pr_urls[:5]:
            parsed = parse_pr_or_mr_url(url)
            if not parsed:
                continue
            platform, owner_or_path, repo, num = parsed
            cache_key = f"pr:{url}"
            cached = _cache_get(cache_key)
            if cached:
                results.append(cached)
                continue

            if platform == "github":
                try:
                    pr_r = await client.get(
                        f"https://api.github.com/repos/{owner_or_path}/{repo}/pulls/{num}",
                        headers=headers,
                    )
                    if pr_r.status_code != 200:
                        res = PRVerificationResult(url=url, platform="github", status=f"http_{pr_r.status_code}")
                        results.append(res)
                        continue
                    pr = pr_r.json()
                    author = ((pr.get("user") or {}).get("login") or "").lower()
                    files_r = await client.get(
                        f"https://api.github.com/repos/{owner_or_path}/{repo}/pulls/{num}/files",
                        headers=headers,
                    )
                    files = files_r.json() if files_r.status_code == 200 and isinstance(files_r.json(), list) else []
                    is_docs_only = bool(files) and all(
                        f.get("filename", "").lower().endswith((".md", ".txt", "license"))
                        for f in files
                    ) and (pr.get("additions", 0) + pr.get("deletions", 0) < 15)

                    res = PRVerificationResult(
                        url=url,
                        platform="github",
                        merged=bool(pr.get("merged", False)),
                        is_upstream=(owner_or_path.lower() != author),
                        author_matched=(not candidate_handle) or (author == candidate_handle.lower()),
                        is_docs_only=is_docs_only,
                        changed_files=int(pr.get("changed_files") or len(files)),
                        additions=int(pr.get("additions") or 0),
                        deletions=int(pr.get("deletions") or 0),
                        status="verified",
                    )
                    _cache_set(cache_key, res)
                    results.append(res)
                except httpx.HTTPError:
                    results.append(PRVerificationResult(url=url, platform="github", status="error"))
            else:
                try:
                    encoded = owner_or_path.replace("/", "%2F")
                    mr_r = await client.get(
                        f"https://gitlab.com/api/v4/projects/{encoded}/merge_requests/{num}"
                    )
                    if mr_r.status_code != 200:
                        results.append(PRVerificationResult(url=url, platform="gitlab", status=f"http_{mr_r.status_code}"))
                        continue
                    mr = mr_r.json()
                    author = ((mr.get("author") or {}).get("username") or "").lower()
                    res = PRVerificationResult(
                        url=url,
                        platform="gitlab",
                        merged=(mr.get("state") == "merged"),
                        is_upstream=not owner_or_path.lower().startswith(f"{author}/"),
                        author_matched=(not candidate_handle) or (author == candidate_handle.lower()),
                        is_docs_only=False,
                        changed_files=int(mr.get("changes_count") or 0) if str(mr.get("changes_count", "")).isdigit() else 0,
                        status="verified",
                    )
                    _cache_set(cache_key, res)
                    results.append(res)
                except httpx.HTTPError:
                    results.append(PRVerificationResult(url=url, platform="gitlab", status="error"))

    return results
