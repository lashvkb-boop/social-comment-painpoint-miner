"""
Apify Actor entrypoint for `social-comment-painpoint-miner`.

Runs cleanly in TWO modes:
  1. Apify Cloud / Apify CLI (`apify` SDK installed): uses `Actor.get_input()`, `Actor.push_data()`,
     `Actor.set_value("EXECUTIVE_SUMMARY", ...)`, and `Actor.charge(event_name=..., count=...)`.
  2. Standalone local CLI mode (zero Apify Cloud dependency required):
     `python -m src.main --input sample_data/sample_input.json --output-dir ./local_out`
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from src.analyzer import redact_secret, run_deterministic_analysis, synthesize_with_byok_llm


async def fetch_remote_dataset(url: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Fetch an optional public JSON array URL (e.g., an Apify Dataset items URL) and partition posts vs comments."""
    import httpx

    async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        payload = resp.json()

    items = payload if isinstance(payload, list) else (payload.get("items", []) if isinstance(payload, dict) else [])
    posts: List[Dict[str, Any]] = []
    comments: List[Dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        # Heuristic: items with collects/plays/hashtags/caption/title without parent comment markers -> post
        if any(k in item for k in ("plays", "playCount", "viewCount", "collects", "collectCount", "webVideoUrl")):
            posts.append(item)
        else:
            comments.append(item)
    return posts, comments


async def execute_actor_logic(
    actor_input: Dict[str, Any],
    charge_fn: Optional[Callable[[str, int], Any]] = None,
    llm_post_fn: Optional[Callable[..., Any]] = None,
    remote_fetch_fn: Optional[Callable[[str], Any]] = None,
) -> Dict[str, Any]:
    """Core testable orchestration independent of Apify SDK runtime."""
    merged_input = dict(actor_input or {})
    merged_posts = list(merged_input.get("posts") or [])
    merged_comments = list(merged_input.get("comments") or [])

    if charge_fn is not None:
        await charge_fn("actor-start", 1)

    dataset_url = str(merged_input.get("datasetUrl") or "").strip()
    if dataset_url:
        fetcher = remote_fetch_fn or fetch_remote_dataset
        r_posts, r_comments = await fetcher(dataset_url)
        merged_posts.extend(r_posts)
        merged_comments.extend(r_comments)

    merged_input["posts"] = merged_posts
    merged_input["comments"] = merged_comments

    result = run_deterministic_analysis(merged_input)
    dataset_rows = result["datasetRows"]
    executive_summary = result["executiveSummary"]
    metrics = result["metrics"]

    if charge_fn is not None and metrics["commentsAnalyzed"] > 0:
        await charge_fn("comment-analyzed", metrics["commentsAnalyzed"])

    if charge_fn is not None and (metrics["postsAnalyzed"] > 0 or metrics["commentsAnalyzed"] > 0):
        await charge_fn("hook-report-generated", 1)

    if merged_input.get("enableLlmSynthesis"):
        api_key = str(merged_input.get("llmApiKey") or "").strip()
        base_url = str(merged_input.get("llmBaseUrl") or "https://api.openai.com/v1").strip()
        model = str(merged_input.get("llmModel") or "gpt-4o-mini").strip()
        top_leads = [r for r in dataset_rows if r.get("recordType") == "comment_lead"]
        try:
            ai_row = await synthesize_with_byok_llm(
                executive_summary=executive_summary,
                top_leads=top_leads,
                api_key=api_key,
                base_url=base_url,
                model=model,
                http_post_fn=llm_post_fn,
            )
            dataset_rows.insert(0, ai_row)
            executive_summary["aiSynthesis"] = ai_row.get("brief", {})
            if charge_fn is not None:
                await charge_fn("llm-synthesis-completed", 1)
        except Exception as exc:
            executive_summary["aiSynthesisWarning"] = redact_secret(str(exc), api_key)

    return {
        "datasetRows": dataset_rows,
        "executiveSummary": executive_summary,
        "metrics": metrics,
    }


async def run_apify_actor() -> None:
    from apify import Actor

    async with Actor:
        actor_input = await Actor.get_input() or {}

        async def safe_charge(event_name: str, count: int) -> None:
            if count <= 0:
                return
            charge_method = getattr(Actor, "charge", None)
            if callable(charge_method):
                try:
                    await charge_method(event_name=event_name, count=count)
                except Exception as exc:
                    Actor.log.debug(f"PPE charge skipped for {event_name}: {exc}")

        output = await execute_actor_logic(actor_input, charge_fn=safe_charge)
        rows = output["datasetRows"]
        if rows:
            await Actor.push_data(rows)
        await Actor.set_value("EXECUTIVE_SUMMARY", output["executiveSummary"])
        Actor.log.info(
            f"Completed mining: {output['metrics']['commentsAnalyzed']} comments, "
            f"{output['metrics']['postsAnalyzed']} posts, {len(rows)} dataset rows pushed."
        )


def run_local_cli(input_path: Path, output_dir: Path) -> None:
    actor_input = json.loads(input_path.read_text(encoding="utf-8"))
    charges: List[Dict[str, Any]] = []

    async def record_charge(event_name: str, count: int) -> None:
        charges.append({"eventName": event_name, "count": count})

    output = asyncio.run(execute_actor_logic(actor_input, charge_fn=record_charge))
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "dataset.json").write_text(
        json.dumps(output["datasetRows"], ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (output_dir / "EXECUTIVE_SUMMARY.json").write_text(
        json.dumps(output["executiveSummary"], ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "status": "ok",
                "metrics": output["metrics"],
                "datasetRows": len(output["datasetRows"]),
                "chargesSimulated": charges,
                "outputDir": str(output_dir),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Social Comment Pain-Point & Hook Miner Actor")
    parser.add_argument("--input", type=Path, help="Local JSON input file (runs in standalone local mode)")
    parser.add_argument("--output-dir", type=Path, default=Path("./local_out"), help="Local output directory")
    args, _ = parser.parse_known_args()

    if args.input:
        run_local_cli(args.input, args.output_dir)
    else:
        asyncio.run(run_apify_actor())


if __name__ == "__main__":
    main()
