"""Comprehensive pytest suite for social-comment-painpoint-miner Apify Actor."""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import Any, Dict, List

import pytest

ACTOR_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_INPUT_PATH = ACTOR_ROOT / "sample_data" / "sample_input.json"

import sys

if str(ACTOR_ROOT) not in sys.path:
    sys.path.insert(0, str(ACTOR_ROOT))

from src.analyzer import normalize_comment, normalize_post, run_deterministic_analysis
from src.main import execute_actor_logic


def test_actor_schemas_are_valid_and_compliant() -> None:
    actor_json = json.loads((ACTOR_ROOT / ".actor" / "actor.json").read_text(encoding="utf-8"))
    input_schema = json.loads((ACTOR_ROOT / ".actor" / "input_schema.json").read_text(encoding="utf-8"))
    output_schema = json.loads((ACTOR_ROOT / ".actor" / "output_schema.json").read_text(encoding="utf-8"))
    dataset_schema = json.loads((ACTOR_ROOT / ".actor" / "dataset_schema.json").read_text(encoding="utf-8"))
    ppe_cfg = json.loads((ACTOR_ROOT / ".actor" / "pay_per_event.json").read_text(encoding="utf-8"))

    assert actor_json["actorSpecification"] == 1
    assert actor_json["minMemoryMbytes"] >= 256
    assert actor_json["maxMemoryMbytes"] <= 2048
    assert (ACTOR_ROOT / ".actor" / actor_json["dockerfile"]).resolve().exists()

    assert input_schema["schemaVersion"] == 1
    assert input_schema["properties"]["llmApiKey"]["isSecret"] is True
    assert input_schema["properties"]["maxItems"]["maximum"] >= 1000

    assert output_schema["actorOutputSchemaVersion"] == 1
    assert dataset_schema["actorSpecification"] == 1
    assert "overview" in dataset_schema["views"]

    event_names = {e["eventName"] for e in ppe_cfg["recommendedConsoleEvents"]}
    assert {"actor-start", "comment-analyzed", "hook-report-generated", "llm-synthesis-completed"} <= event_names


def test_deterministic_mining_with_sample_data() -> None:
    sample_input = json.loads(SAMPLE_INPUT_PATH.read_text(encoding="utf-8"))
    res = run_deterministic_analysis(sample_input)
    summary = res["executiveSummary"]
    rows = res["datasetRows"]

    # 7 raw comments -> 1 exact duplicate removed -> 6 analyzed
    assert summary["counts"]["rawCommentsReceived"] == 7
    assert summary["counts"]["duplicatesRemoved"] == 1
    assert summary["counts"]["commentsAnalyzed"] == 6
    assert summary["counts"]["postsAnalyzed"] == 3

    lead_rows = [r for r in rows if r["recordType"] == "comment_lead"]
    hook_rows = [r for r in rows if r["recordType"] == "hook_pattern"]
    cluster_rows = [r for r in rows if r["recordType"] == "painpoint_summary"]

    assert len(lead_rows) == 6
    assert len(hook_rows) >= 4
    assert len(cluster_rows) >= 4

    # High-intent bilingual leads rank above casual viewer comment
    assert lead_rows[0]["priorityTier"] == "S-Hot-Lead"
    assert lead_rows[0]["intentScore"] >= 70
    assert lead_rows[-1]["author"] == "casual_viewer"
    assert lead_rows[-1]["priorityTier"] == "C-Ambient"

    # Custom watchlist keywords matched
    assert "custom_watchlist" in summary["demandClusterCounts"]
    assert summary["demandClusterCounts"]["purchase_link"] >= 3


def test_heterogeneous_scraper_field_normalization() -> None:
    tt_post = normalize_post(
        {
            "aweme_id": "778899",
            "caption": "3 steps to automate #invoice workflows",
            "diggCount": "1.2k",
            "collectCount": 2400,
            "commentCount": 85,
            "playCount": "5w",
            "webVideoUrl": "https://www.tiktok.com/@demo/video/778899",
        },
        idx=0,
        default_platform="auto",
    )
    assert tt_post["platform"] == "tiktok"
    assert tt_post["likes"] == 1200
    assert tt_post["plays"] == 50000
    assert tt_post["collectLikeRatio"] == 2.0
    assert "invoice" in tt_post["hashtags"]

    ig_comment = normalize_comment(
        {
            "cid": "ig_9",
            "ownerUsername": "maker_jane",
            "body": "How much does this cost? Need Mac offline export.",
            "likesCount": 14,
        },
        idx=0,
        default_platform="instagram",
    )
    assert ig_comment["platform"] == "instagram"
    assert ig_comment["author"] == "maker_jane"
    assert ig_comment["likes"] == 14


def test_ppe_charge_accounting_and_min_intent_filter() -> None:
    sample_input = json.loads(SAMPLE_INPUT_PATH.read_text(encoding="utf-8"))
    sample_input["minIntentScore"] = 45
    charges: List[Dict[str, Any]] = []

    async def fake_charge(event_name: str, count: int) -> None:
        charges.append({"eventName": event_name, "count": count})

    out = asyncio.run(execute_actor_logic(sample_input, charge_fn=fake_charge))
    leads = [r for r in out["datasetRows"] if r["recordType"] == "comment_lead"]
    assert all(r["intentScore"] >= 45 for r in leads)
    assert len(leads) < 6

    charge_map = {c["eventName"]: c["count"] for c in charges}
    assert charge_map["actor-start"] == 1
    assert charge_map["comment-analyzed"] == 6
    assert charge_map["hook-report-generated"] == 1
    assert "llm-synthesis-completed" not in charge_map


def test_byok_llm_synthesis_success_and_secret_redaction_on_error() -> None:
    sample_input = json.loads(SAMPLE_INPUT_PATH.read_text(encoding="utf-8"))
    fake_secret = "sk-test-NEVER-LEAK-9876543210"
    sample_input["enableLlmSynthesis"] = True
    sample_input["llmApiKey"] = fake_secret
    sample_input["llmBaseUrl"] = "https://api.deepseek.com/v1"
    sample_input["llmModel"] = "deepseek-chat"

    # 1. Success path
    async def mock_llm_ok(endpoint: str, headers: Dict[str, str], json_body: Dict[str, Any]) -> Dict[str, Any]:
        assert endpoint == "https://api.deepseek.com/v1/chat/completions"
        assert headers["Authorization"] == f"Bearer {fake_secret}"
        assert json_body["model"] == "deepseek-chat"
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "executiveVerdict": "Strong demand for local offline PDF+XML invoice dedup.",
                                "topPainPoints": [
                                    {
                                        "painPoint": "Manual PDF/XML deduplication",
                                        "evidenceQuote": "支持数电XML和PDF混合查重吗",
                                        "productOpportunity": "Offline 1-click batch parser",
                                    }
                                ],
                                "contentHooks": [
                                    {
                                        "angle": "Zero-cloud privacy",
                                        "openingHook": "Stop uploading company invoices to random web converters",
                                        "targetCluster": "pain_frustration",
                                    }
                                ],
                            }
                        )
                    }
                }
            ]
        }

    charges: List[str] = []

    async def track_charge(name: str, _count: int) -> None:
        charges.append(name)

    ok_out = asyncio.run(execute_actor_logic(sample_input, charge_fn=track_charge, llm_post_fn=mock_llm_ok))
    assert ok_out["datasetRows"][0]["recordType"] == "ai_synthesis"
    assert "llm-synthesis-completed" in charges
    # Verify secret is completely absent from serialized outputs
    assert fake_secret not in json.dumps(ok_out, ensure_ascii=False)

    # 2. Failure path: upstream exception leaks key in message -> must be redacted!
    async def mock_llm_fail(_endpoint: str, **_kwargs: Any) -> Dict[str, Any]:
        raise RuntimeError(f"401 Unauthorized for key {fake_secret}")

    fail_out = asyncio.run(execute_actor_logic(sample_input, llm_post_fn=mock_llm_fail))
    warning = fail_out["executiveSummary"].get("aiSynthesisWarning", "")
    assert "<REDACTED_SECRET>" in warning
    assert fake_secret not in json.dumps(fail_out, ensure_ascii=False)


def test_zero_hardcoded_secrets_in_actor_codebase() -> None:
    secret_pattern = re.compile(r"(?:sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|apify_api_[A-Za-z0-9]{20,})")
    for path in ACTOR_ROOT.rglob("*"):
        if path.is_dir() or "__pycache__" in path.parts or path.name == "test_actor.py":
            continue
        if path.suffix in (".py", ".json", ".md", ".txt", "") and path.stat().st_size < 200_000:
            content = path.read_text(encoding="utf-8", errors="ignore")
            assert not secret_pattern.search(content), f"Potential hardcoded secret found in {path}"
