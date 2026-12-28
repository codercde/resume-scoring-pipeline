# Complete AI Resume Shortlisting Scanner (`resume-shortlisting-verify`)

A self-contained, forensic technical resume shortlisting and verification skill for **CodinzHub**.  
It parses raw PDF resumes (including hidden clickable `/URI` hyperlink annotations), verifies claims live against **GitHub**, **LeetCode**, and **Codeforces**, and computes deterministic two-axis shortlisting scores (**Engineering Signal** + **Target Role Fit**) with zero external backend server required.

---

## 1. Directory Structure

```text
.agents/skills/resume-shortlisting-verify/
├── SKILL.md                  # Agent skill manifest & activation instructions
├── README.md                 # Complete usage guide & scoring specification (this file)
├── .gitignore                # Ensures .env secrets & __pycache__ are never committed
├── .env                      # Optional local tokens (GITHUB_TOKEN, GEMINI_API_KEY)
├── roles/
│   └── archetypes.json       # Role archetype focus keywords & tilt weights
├── engine/
│   ├── models.py             # Pydantic schemas for parsed resumes, audits, and reports
│   ├── pdf_parser.py         # Coordinate-aware PDF section & hyperlink extractor
│   ├── github_verifier.py    # Batched GitHub GraphQL + REST repo & PR verifier
│   ├── cp_verifier.py        # Live Codeforces REST & LeetCode GraphQL verifier
│   ├── scoring_engine.py     # Deterministic 9-pillar & 2-axis math engine
│   └── llm_evaluator.py      # Deterministic + optional Gemini hybrid X-Ray generator
└── scripts/
    └── scan_resume.py        # Standalone CLI entry point (single or batch PDFs)
```

---

## 2. How to Use This Skill

### A. Inside Antigravity Chat (Automatic Skill Activation)
Simply mention or attach one or more PDF resumes in chat and ask to scan, audit, score, or shortlist them:
- *"Scan `@[C:\path\to\resume.pdf]`"*
- *"Shortlist and compare these 3 PDF resumes for a `systems_infra` role"*
- *"Audit `@[resume.pdf]` against this Job Description: `<paste JD>`"*

The agent automatically loads `SKILL.md`, runs `scripts/scan_resume.py`, and layers a Staff-Engineer Recruiter X-Ray on top of the verified facts.

### B. Direct CLI Usage (`scan_resume.py`)

**Scan a single PDF resume:**
```powershell
python "c:\Users\Lenovo\Downloads\cf\.agents\skills\resume-shortlisting-verify\scripts\scan_resume.py" "C:\path\to\resume.pdf"
```

**Scan multiple resumes in one batch:**
```powershell
python "c:\Users\Lenovo\Downloads\cf\.agents\skills\resume-shortlisting-verify\scripts\scan_resume.py" "C:\resumes\candidate1.pdf" "C:\resumes\candidate2.pdf"
```

**Target a specific role archetype (`general_swe`, `early_stage_startup`, `big_tech`, `systems_infra`):**
```powershell
python "c:\Users\Lenovo\Downloads\cf\.agents\skills\resume-shortlisting-verify\scripts\scan_resume.py" "C:\path\to\resume.pdf" --archetype big_tech
```

**Score against a specific Job Description (inline or from file):**
```powershell
python "c:\Users\Lenovo\Downloads\cf\.agents\skills\resume-shortlisting-verify\scripts\scan_resume.py" "C:\path\to\resume.pdf" --jd "Backend Engineer with Go, PostgreSQL, Redis, Docker, and Kubernetes..."
# or
python "c:\Users\Lenovo\Downloads\cf\.agents\skills\resume-shortlisting-verify\scripts\scan_resume.py" "C:\path\to\resume.pdf" --jd-file "C:\path\to\jd.txt"
```

**Export full structured JSON (`ParsedResumePayload` + `ScoreReport`):**
```powershell
python "c:\Users\Lenovo\Downloads\cf\.agents\skills\resume-shortlisting-verify\scripts\scan_resume.py" "C:\path\to\resume.pdf" --json
```

### C. Optional Environment Setup (`.env`)

 The scanner works out-of-the-box without any API keys, but adding tokens in `.agents/skills/resume-shortlisting-verify/.env` unlocks higher quotas and hybrid LLM complexity grading:

| Variable | Required? | Purpose |
| :--- | :--- | :--- |
| `GITHUB_TOKEN` | Recommended | Read-only Fine-Grained PAT (`Public Repositories (read-only)`). Lifts GitHub API quota from `60 req/hr` to `5,000 req/hr` and enables batched GraphQL audits. |
| `GEMINI_API_KEY` | Optional | Enables `hybrid_llm` mode (semantic project complexity tiering + LLM bullet rewrites while keeping all final scores 100% deterministic). |
| `GEMINI_MODEL` | Optional | Defaults to `gemini-2.5-flash`. |

One-line PowerShell setup for `GITHUB_TOKEN`:
```powershell
$t = Read-Host "Paste GitHub PAT"; [IO.File]::WriteAllText("c:\Users\Lenovo\Downloads\cf\.agents\skills\resume-shortlisting-verify\.env", "GITHUB_TOKEN=$t`n")
```

---

## 3. How the Evaluation Pipeline Works

Every scan runs through **4 deterministic stages**:

```text
PDF File ──► [1. Coordinate PDF Parser] ──► [2. Live GitHub / PR / CP Verifiers]
                                                        │
         ◄── [4. Recruiter X-Ray & Delta] ◄── [3. 2-Axis Deterministic Scoring]
```

### Stage 1: Coordinate-Aware PDF Parsing (`engine/pdf_parser.py`)
- **Embedded Hyperlink Extraction:** Extracts both visible URLs and clickable PDF `/URI` link annotations (via PyMuPDF `fitz` with `pypdf` fallback), recording each link's `(page, Y-coordinate)`. Links hidden behind labels like `[GitHub]` or `[Live Demo]` are mapped directly to the project block at that Y-coordinate.
- **Section Segmentation:** Splits lines into `Skills`, `Experience`, `Projects`, `Open Source`, `Achievements`, `Certifications`, and `Education`.
- **Clean Bullet & Stack Reconstruction:** Rejoins multi-line wrapped PDF bullets into complete sentences, filters CS coursework/soft-skill labels out of `Skills` (so `DSA`, `DBMS`, `OS` aren't falsely flagged as orphan tools), and extracts `claimed_stack` per project from that project's own header and bullets.

### Stage 2: Live External Verification (`github_verifier.py` & `cp_verifier.py`)
- **GitHub Repositories (up to top 3 projects):**
  - Verifies repo existence (`scored` vs `private_or_404` vs `unlinked_neutral` vs `rate_limited`).
  - Checks fork status, template lineage, contributor count, candidate's exact commit count & commit share (matching GitHub login, email, or name), active coding days, disk usage (`code_kb`), and multi-module layout.
  - Parses root + monorepo manifests (`package.json`, `frontend/package.json`, `backend/requirements.txt`, `pyproject.toml`, `go.mod`, `Cargo.toml`, `Dockerfile`) and `README.md` to verify claimed technologies.
  - Checks engineering hygiene (`tests/`, `.github/workflows` CI, `Dockerfile`/`Makefile`, README length, releases, and live demo URL HTTP status).
  - Detects tutorial/copy-paste clones (`likely_clone`, `template_customized`, `original`).
- **Open-Source PRs / MRs:** Verifies `/pull/<id>` and `/-/merge_requests/<id>` links for merged status, upstream repo ownership, author match, and code vs docs-only diffs.
- **Competitive Programming:** Queries live **Codeforces API** (`rating`, `maxRating`, `rank`, contest count) and **LeetCode GraphQL** (`userContestRanking` rating, attended contests, `Knight`/`Guardian` badge).

---

## 4. Complete Scoring Methodology

The engine produces **two primary scores (`0–100`)**:
1. **Engineering Signal Score (`0–100`)** — Pure, role-agnostic proof of engineering depth, ownership, and verifiability.
2. **Target Role Fit Score (`0–100`)** — Alignment with the chosen role archetype or custom Job Description.

---

### Axis 1: Engineering Signal Score (`0–100`)

$$\text{Engineering Signal} = \text{clamp}_{0..100}\Big(\text{Base Pillars (max 100)} + \text{Global Bonus Pool (capped at +15)} + \text{GitHub Hard Penalty (0 or -4)}\Big)$$

#### Pillar 1: Technical Complexity & Depth (`0–30 pts`)
Each project is scored out of **100** (`50` Proof + `50` Complexity):

- **Project Proof Score (`0–50`):**
  - *When repo is live & scored:*
    - **Authorship (`0–15`):** `15` pts if solo author share $\ge 50\%$ (or multi-contributor share $\ge 35\%$); `10` pts for $\ge 20\%$; `5` pts for $\ge 10\%$; `0` pts otherwise (`authorship_mismatch` / `low_authorship_share`).
    - **Stack Truth Match (`0–12`):** $12 \times (\text{verified stack} / \text{claimed stack})$ (`8` pts default if no stack explicitly claimed; flags `stack_mismatch` if $< 50\%$).
    - **Commit Iteration (`0–10`):** Up to `5` pts for commit count ($\ge 15 \to 5$, $\ge 6 \to 3$, $\ge 2 \to 1$) + up to `5` pts for active coding days ($\ge 14 \to 5$, $\ge 3 \to 3$, $\ge 1 \to 1$).
    - **Engineering Hygiene (`0–13`):** Automated tests (`+4`), CI workflows (`+3`), Docker/Makefile (`+2`), README $\ge 500$ chars (`+2`), live demo `200 OK` or published release (`+2`, cold-start `+1`).
  - *Clone / Empty Caps:* Empty repo $\to 0/50$; `likely_clone` $\to$ capped at `10/50` Proof and Tier 4 (`8/50`) Complexity.
  - *Non-punitive Unlinked / Private / Rate-Limited Fallback:* Scored via bullet mechanism + metric density (`18` base + `4` per mechanism + `4` per metric, up to `38/50`, plus `+10` if a working live demo URL is attached).
- **Project Complexity Score (`0–50`):**
  - **Tier 1 (`40–50`):** Production / distributed / systems architecture ($\ge 5$ concrete engineering mechanisms or $\ge 3$ mechanisms + $\ge 2$ quantified metrics).
  - **Tier 2 (`26–39`):** Solid full-stack / applied ML engineering ($\ge 2$ mechanisms).
  - **Tier 3 (`18`):** Basic CRUD / API wrapper (`1` mechanism).
  - **Tier 4 (`8`):** Tutorial clone / boilerplate (`0` mechanisms).
- **Top-Heavy Aggregation (`0–30`):**
  - 3+ projects weighted **50% / 35% / 15%** (so a simpler 3rd project never drags down 2 strong ones); 2 projects weighted **60% / 40%**; 1 project capped at `85/100` unless backed by work experience.
  - **Experienced Engineer Fallback:** If `projects` is empty (`[]`) but work `experiences` exist, Technical Complexity scales directly from Ownership Scope: $(\text{ownership\_scope\_25} / 25) \times 24.0$ (up to **`24.0 / 30`**).

#### Pillar 2: Claim Verifiability & Anti-Fluff (`0–25 pts`)
- **Mechanism + Metric Density (`10–25` base):** Rewards bullets combining *how* something was built (`Redis`, `indexing`, `queue`, `WebSockets`, `gRPC`, `sharding`, `OAuth`, `CI/CD`, etc.) with *measured impact* (`%`, `x`, `ms`, `req/s`, `users`).
- **Anti-Fluff Deductions:**
  - `-1.0 pt` (up to `-5.0`) per bullet using vague passive phrases (`"worked on"`, `"helped with"`, `"assisted with"`, `"responsible for"`, `"participated in"`, `"involved in"`).
  - **Orphan Skill Penalty:** `-0.5 pt` (up to `-4.0`) for every orphan skill beyond 3 — skills listed in the `Skills` section that never appear anywhere in `Experience` or `Projects`.

#### Pillar 3: Ownership & Execution Scope (`0–25 pts` + up to `+5` Synergy)
Uses **Max-Track** scoring so diverse candidate profiles (interns, open-source hackers, indie builders) compete fairly on their strongest track:
1. **Work / Internship Track (`0–25`):** `8.0` base per role + `1.8 × mechanism hits` + `2.0 × metric hits` (up to `16` per role, capped at `25`).
2. **Open-Source Track (`0–25`):**
   - Verified merged upstream code PRs (`+9` each; docs-only `+2`; open upstream PR `+3`),
   - Verified external-organization GitHub repos (`owner != github_username`, non-fork: `+12` each),
   - Resume open-source contribution bullets (`+4` per bullet, up to `+12`).
3. **Shipped Product Track (`0–25`):** `+12` per verified live deployed product scoring $\ge 70/100$.
- **Base Score:** Highest of the 3 tracks (`max = 25`).
- **Experience Synergy Bonus:** `+5.0` into the bonus pool if the **2nd-highest** track is $\ge 15.0$ (or `+3.0` if $\ge 10.0$).

#### Pillar 4: Signal-to-Noise & Scannability (`0–20 pts`)
Starts at **`20.0`**, subtracting only for structural friction:
- `-4.0` if multi-page (`> 1` page) with fewer than 3 work experiences.
- `-3.0` if overly dense (`> 850` words) or `-4.0` if sparse (`< 180` words).
- `-2.5` if padded with $\ge 3$ Tier-3 MOOC/participation certificates (`Udemy`, `Coursera`, `Bootcamp`, `Workshop`, etc.).
- `-2.0` if the PDF has zero verification links.

#### Global Bonus Pool (Capped at `+15.0 pts`) & Hard Penalties
Sums the following bonuses and caps the total at **`+15.0`**:
1. **Experience Synergy:** `0`, `+3.0`, or `+5.0`.
2. **CP / GATE / Hackathon Spike (`0–15` raw $\to$ up to `+4.0` scaled + up to `+4.0` synergy):**
   - *Competitive Track (`0–15`):* Codeforces (`1900+` $\to 15$, `1600+` $\to 13$, `1400+` $\to 10$, `1200+` $\to 7$), LeetCode (`2100+` $\to 14$, `1850+` $\to 11$, `1650+` $\to 8$), ICPC World Finalist (`15`) / Regional (`12`), GATE (`99%ile+` $\to 12$, `97.5%ile+` $\to 9$, `95%ile+` $\to 6`), or solved count (`800+` $\to 6`, `500+` $\to 4.5`, `300+` $\to 3`).
   - *Hackathon Track (`0–15`):* Winner / 1st Place (`+10`), Finalist / 2nd / 3rd / Runner-up / Top 10 (`+7`), Participation-only (`0`).
   - *Spike Synergy:* `+4.0` if both CP and Hackathon tracks $\ge 10$ (`+2.0` if 2nd track $\ge 6$).
3. **3-Tier Certificates (`0 to +4.0`):**
   - *Tier 1 (`+3.0` each):* AWS Solutions Architect / Developer / SysOps / DevOps, CKA/CKAD/CKS, OSCP, GCP Professional, Azure Architect, Terraform Associate.
   - *Tier 2 (`+1.5` each):* Cloud Practitioner, AZ-900, AI-900, DP-900, GCP Digital Leader.
   - *Tier 3 (`0` pts):* Udemy, Coursera, workshops, participation certificates.
4. **GitHub Credibility Modifier (`+1` to `+5`, or `-4` deduction):**
   - Average repo proof $\ge 75\% \to +5.0$; $\ge 60\% \to +3.0$; $\ge 45\% \to +1.0$.
   - **`-4.0` Hard Penalty** *only* on provable red flags (`authorship_mismatch`, `likely_clone_or_copy_paste`, or `empty_repo` — never applied to private, unlinked, or rate-limited repos).

---

### Axis 2: Target Role Fit Score (`0–100`)

- **Without a custom Job Description (Archetype Mode):**
  $$\text{Target Fit} = 0.60 \times \text{Engineering Signal} + 0.40 \times \text{Archetype Keyword Alignment}$$
  - `general_swe`: APIs, databases, Docker, testing, CI/CD, TypeScript, Python, Go, React, SQL.
  - `early_stage_startup`: Shipped products, users, deployment, end-to-end MVP, webhooks, Stripe/Razorpay, auth, Next.js, Postgres.
  - `big_tech`: Latency, throughput, distributed systems, Redis/Kafka, testing, CI, concurrency, microservices (`+3.0` tilt when CP/Hackathon spike $\ge 10$).
  - `systems_infra`: Linux, kernel, C/C++/Rust/Go, eBPF, Prometheus/Grafana, Kubernetes, storage, profiling (`+4.0` tilt when candidate has verified merged upstream OSS PRs).
- **With a custom Job Description (`--jd` or `--jd-file`):**
  $$\text{Target Fit} = 0.55 \times \text{Engineering Signal} + 0.45 \times \text{JD Term Coverage}$$

---

## 5. Actionable Diagnostic Outputs

Alongside numeric scores, every scan outputs:
1. **Parsed Resume Inventory:** Exact count & preview of extracted Skills, Experiences, Projects, OSS PRs, CP handles, Hackathons, and Certificates.
2. **9-Pillar Breakdown:** Transparent point-by-point ledger.
3. **Live GitHub & CP Audit Cards:** Per-repo commit share, active days, code size, verified vs missing stack, hygiene checks, and live LeetCode/Codeforces ratings.
4. **Orphan Skills List:** Skills inflating the `Skills` section with zero backing in `Experience` or `Projects`.
5. **6-Second Recruiter X-Ray:** Top 3 immediate engineering takeaways + single biggest red flag.
6. **Shortlist Delta:** Highest-ROI resume edits annotated with projected point gains (`+3 pts` to `+5 pts`).
