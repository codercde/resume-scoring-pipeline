from __future__ import annotations

import httpx

from .models import CPProfileResult


async def verify_cp_profiles(coding_profiles: dict[str, str]) -> list[CPProfileResult]:
    results: list[CPProfileResult] = []
    if not coding_profiles:
        return results

    async with httpx.AsyncClient(timeout=6.0) as client:
        cf_handle = coding_profiles.get("codeforces")
        if cf_handle:
            try:
                r = await client.get(f"https://codeforces.com/api/user.info?handles={cf_handle}")
                if r.status_code == 200 and r.json().get("status") == "OK":
                    u = r.json()["result"][0]
                    rating_r = await client.get(f"https://codeforces.com/api/user.rating?handle={cf_handle}")
                    contests = (
                        len(rating_r.json().get("result", []))
                        if rating_r.status_code == 200 and rating_r.json().get("status") == "OK"
                        else 0
                    )
                    results.append(
                        CPProfileResult(
                            platform="codeforces",
                            handle=cf_handle,
                            verified=True,
                            rating=u.get("rating"),
                            max_rating=u.get("maxRating"),
                            contests=contests,
                            rank_label=u.get("maxRank") or u.get("rank"),
                        )
                    )
                else:
                    results.append(CPProfileResult(platform="codeforces", handle=cf_handle, verified=False))
            except httpx.HTTPError:
                results.append(CPProfileResult(platform="codeforces", handle=cf_handle, verified=False))

        lc_handle = coding_profiles.get("leetcode")
        if lc_handle:
            try:
                gql = {
                    "query": """
                    query userContestRankingInfo($username: String!) {
                      userContestRanking(username: $username) {
                        attendedContestsCount
                        rating
                        badge { name }
                      }
                    }
                    """,
                    "variables": {"username": lc_handle},
                }
                r = await client.post(
                    "https://leetcode.com/graphql",
                    json=gql,
                    headers={"Content-Type": "application/json", "Referer": "https://leetcode.com"},
                )
                if r.status_code == 200:
                    ranking = ((r.json().get("data") or {}).get("userContestRanking"))
                    if ranking:
                        results.append(
                            CPProfileResult(
                                platform="leetcode",
                                handle=lc_handle,
                                verified=True,
                                rating=round(ranking.get("rating") or 0),
                                max_rating=round(ranking.get("rating") or 0),
                                contests=int(ranking.get("attendedContestsCount") or 0),
                                rank_label=(ranking.get("badge") or {}).get("name"),
                            )
                        )
                    else:
                        results.append(CPProfileResult(platform="leetcode", handle=lc_handle, verified=False))
                else:
                    results.append(CPProfileResult(platform="leetcode", handle=lc_handle, verified=False))
            except httpx.HTTPError:
                results.append(CPProfileResult(platform="leetcode", handle=lc_handle, verified=False))

    return results
