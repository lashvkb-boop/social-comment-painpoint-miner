"""
Core bilingual (EN + ZH) social comment pain-point, buyer-intent, and viral hook mining engine.

Design principles:
- 100% deterministic taxonomy scoring by default ($0 external API cost, reproducible).
- Optional BYOK OpenAI-compatible LLM synthesis (key is never persisted, logged, or returned).
- Flexible schema normalization for Apify TikTok / YouTube / Instagram / Reddit / XHS / Douyin datasets.
"""

from __future__ import annotations

import collections
import datetime
import json
import math
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlparse


DEMAND_CLUSTERS: List[Dict[str, Any]] = [
    {
        "id": "purchase_link",
        "label": "Purchase / Link / Pricing Inquiry",
        "weight": 32,
        "keywords": [
            "where to buy", "link", "how much", "price", "pricing", "cost", "buy",
            "purchase", "dm me", "send me", "download", "sign up", "free trial",
            "subscription", "paid", "one-time", "lifetime", "coupon", "discount",
            "求链接", "发链接", "链接", "怎么买", "在哪买", "多少钱", "怎么收费",
            "收费吗", "免费吗", "付费", "价格", "报价", "会员", "闲鱼", "淘宝",
            "小程序", "求发", "发我", "私信", "私我", "蹲", "蹲一个", "怎么领",
            "怎么下载", "安装包", "指路", "求指路",
        ],
    },
    {
        "id": "pain_frustration",
        "label": "Pain Points & Competitor Frustrations",
        "weight": 26,
        "keywords": [
            "annoying", "broken", "doesn't work", "does not work", "scam", "too slow",
            "manual", "copy paste", "copy-paste", "error", "bug", "crash", "crashes",
            "expensive", "overpriced", "paywall", "watermark", "limit", "privacy",
            "leak", "upload", "duplicate", "rejected", "waste of time", "nightmare",
            "frustrating", "hate", "terrible", "switched from", "alternative to",
            "太麻烦", "好麻烦", "麻烦", "崩溃", "头疼", "折磨", "加班", "熬夜",
            "太慢", "卡", "识别不了", "识别不准", "报错", "出错", "乱码", "重复",
            "漏掉", "踩坑", "避坑", "套路", "广告", "限制", "水印", "用不了",
            "不好用", "要会员", "要vip", "打不开", "错位", "隐私", "泄露",
            "手动", "一张张", "复制粘贴", "退单",
        ],
    },
    {
        "id": "tool_tutorial",
        "label": "Tool / Template / How-To Request",
        "weight": 24,
        "keywords": [
            "what app", "which tool", "what tool", "software", "template", "tutorial",
            "how to", "how do you", "workflow", "script", "python", "excel", "notion",
            "n8n", "automation", "plugin", "extension", "chrome extension", "source code",
            "github", "api", "prompt", "guide", "step by step",
            "什么软件", "哪个软件", "什么工具", "哪个工具", "什么app", "求软件",
            "求工具", "求模板", "模板", "表格", "怎么做", "怎么弄", "怎么操作",
            "求教程", "教程", "步骤", "插件", "脚本", "代码", "源码", "公式",
            "软件名", "叫什么", "求推荐", "推荐",
        ],
    },
    {
        "id": "compat_feature",
        "label": "Platform, Format & Feature Specs",
        "weight": 18,
        "keywords": [
            "mac", "macos", "windows", "linux", "ios", "iphone", "android", "ipad",
            "mobile", "desktop", "offline", "local", "self-hosted", "docker", "batch",
            "bulk", "export", "csv", "xlsx", "pdf", "xml", "ofd", "json", "merge",
            "rename", "deduplicate", "dedup", "ocr", "webhook", "api", "multi-language",
            "苹果", "手机", "安卓", "电脑", "离线", "本地", "单机", "批量", "一键",
            "自动", "导出", "合并", "打印", "a4", "重命名", "查重", "去重", "汇总",
            "台账", "归档", "数电", "全电", "报销", "行程单", "明细",
        ],
    },
    {
        "id": "high_intent_praise",
        "label": "Strong Utility Validation & Urgency",
        "weight": 14,
        "keywords": [
            "lifesaver", "saved me", "game changer", "need this", "exactly what i need",
            "bookmarked", "saved", "helpful", "amazing", "awesome", "brilliant",
            "thank you", "thanks", "must have", "finally",
            "救命", "救星", "刚需", "太实用", "实用", "好用", "真好用", "神器",
            "收藏", "已收藏", "马住", "码住", "太需要", "正好需要", "省事",
            "省时间", "少加班", "准点下班", "打工人", "会计", "财务",
        ],
    },
]

TITLE_HOOK_PATTERNS: List[Tuple[str, str, List[str]]] = [
    (
        "quantified_numbers",
        "Quantified Numbers / Time-Saved Hook (e.g., 50 PDFs / 1 min / 3 steps)",
        [r"\b\d+\s*(?:min|mins|minute|minutes|sec|secs|hour|hours|hr|hrs|steps?|ways?|tools?|pdfs?|files?|x|%)\b",
         r"\d+\s*[张份个步分钟秒天元倍招条套]"],
    ),
    (
        "pain_emotion",
        "Pain-Point / Stop-Doing Emotional Hook (e.g., Stop wasting / Goodbye overtime)",
        [r"\b(?:stop|never|tired of|hate|nightmare|mistake|mistakes|avoid|broken|frustrated|finally)\b",
         r"告别|崩溃|折磨|救星|救命|别再|麻烦|不翻车|少加班|解放双手|真香|踩坑|避坑"],
    ),
    (
        "efficiency_tool",
        "1-Click Efficiency / Batch Automation Hook",
        [r"\b(?:1-click|one-click|batch|bulk|auto|automate|automated|instant|offline|workflow|template|script)\b",
         r"一键|神器|批量|自动|秒变|快速|高效|轻松|工具|软件|汇总表|台账"],
    ),
    (
        "ai_automation",
        "AI / Code / Technical Leverage Hook",
        [r"\b(?:ai|llm|gpt|deepseek|claude|python|n8n|apify|api|docker|json|no-code)\b",
         r"人工智能|脚本|代码|自己写|豆包|千问"],
    ),
    (
        "low_friction_free",
        "Zero-Cost / Low-Friction Access Hook",
        [r"\b(?:free|open-source|open source|no login|no cloud|zero cost|\$0|beginner)\b",
         r"免费|白嫖|不用装|零基础|小白|有手就行|保姆级|手把手|离线"],
    ),
]

QUESTION_SIGNALS = [
    "?", "？", "how ", "where ", "does it", "can it", "can you", "is there",
    "support", "work on", "求", "怎么", "请问", "支持", "能不能", "可以吗", "在哪",
]


def safe_int(val: Any) -> int:
    if val is None or val == "":
        return 0
    if isinstance(val, bool):
        return int(val)
    if isinstance(val, (int, float)):
        return int(val)
    s = str(val).strip().lower().replace(",", "")
    try:
        if s.endswith(("w", "万")):
            return int(float(s[:-1]) * 10_000)
        if s.endswith(("k", "千")):
            return int(float(s[:-1]) * 1_000)
        if s.endswith("m"):
            return int(float(s[:-1]) * 1_000_000)
        return int(float(s))
    except Exception:
        return 0


def redact_secret(text: str, secret: Optional[str]) -> str:
    out = str(text or "")
    if secret and len(secret) >= 6:
        out = out.replace(secret, "<REDACTED_SECRET>")
    return out


def clean_text(text: Any) -> str:
    if text is None:
        return ""
    s = str(text)
    s = re.sub(r"\[话题\]#", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def extract_hashtags(text: str, extra: Any = None) -> List[str]:
    tags: List[str] = []
    seen = set()
    if isinstance(extra, list):
        for item in extra:
            val = item.get("name", "") if isinstance(item, dict) else str(item)
            c = val.strip().lstrip("#").strip()
            if c and c.lower() not in seen:
                seen.add(c.lower())
                tags.append(c)
    if text:
        for m in re.findall(r"#([^#\s\[\]\n]{1,32})(?:\[话题\]#)?", text):
            c = m.strip()
            if c and c.lower() not in seen:
                seen.add(c.lower())
                tags.append(c)
    return tags


def detect_platform(item: Dict[str, Any], default_platform: str) -> str:
    if item.get("platform"):
        return str(item["platform"]).strip().lower()
    if default_platform and default_platform != "auto":
        return default_platform.strip().lower()
    url = str(item.get("url") or item.get("webVideoUrl") or item.get("postUrl") or "").lower()
    for key, label in [
        ("tiktok.com", "tiktok"),
        ("youtube.com", "youtube"),
        ("youtu.be", "youtube"),
        ("instagram.com", "instagram"),
        ("reddit.com", "reddit"),
        ("xiaohongshu.com", "xiaohongshu"),
        ("xhslink.com", "xiaohongshu"),
        ("douyin.com", "douyin"),
    ]:
        if key in url:
            return label
    return "other"


def normalize_post(raw: Dict[str, Any], idx: int, default_platform: str) -> Dict[str, Any]:
    title = clean_text(raw.get("title") or raw.get("caption") or raw.get("text") or raw.get("desc") or "")
    desc = clean_text(raw.get("desc") or raw.get("description") or raw.get("body") or "")
    likes = safe_int(raw.get("likes") or raw.get("diggCount") or raw.get("likeCount") or raw.get("likesCount") or raw.get("score"))
    collects = safe_int(raw.get("collects") or raw.get("collectCount") or raw.get("saves") or raw.get("bookmarks"))
    comments = safe_int(raw.get("comments") or raw.get("commentCount") or raw.get("num_comments"))
    shares = safe_int(raw.get("shares") or raw.get("shareCount") or raw.get("retweets"))
    plays = safe_int(raw.get("plays") or raw.get("playCount") or raw.get("viewCount") or raw.get("views"))
    url = str(raw.get("url") or raw.get("webVideoUrl") or raw.get("postUrl") or "").strip()
    hashtags = extract_hashtags(f"{title} {desc}", raw.get("hashtags") or raw.get("tags"))
    total_interactions = likes + collects + comments + shares
    collect_like_ratio = round(collects / max(likes, 1), 3)
    comment_like_ratio = round(comments / max(likes, 1), 3)
    return {
        "postId": str(raw.get("id") or raw.get("postId") or raw.get("aweme_id") or f"post_{idx + 1}"),
        "platform": detect_platform(raw, default_platform),
        "title": title,
        "desc": desc,
        "author": clean_text(raw.get("author") or raw.get("authorName") or raw.get("username") or ""),
        "likes": likes,
        "collects": collects,
        "comments": comments,
        "shares": shares,
        "plays": plays,
        "totalInteractions": total_interactions,
        "collectLikeRatio": collect_like_ratio,
        "commentLikeRatio": comment_like_ratio,
        "hashtags": hashtags,
        "url": url,
    }


def normalize_comment(raw: Dict[str, Any], idx: int, default_platform: str) -> Dict[str, Any]:
    content = clean_text(
        raw.get("content")
        or raw.get("text")
        or raw.get("body")
        or raw.get("comment")
        or raw.get("message")
        or ""
    )
    author = clean_text(
        raw.get("author")
        or raw.get("authorName")
        or raw.get("username")
        or raw.get("ownerUsername")
        or raw.get("uniqueId")
        or "anonymous"
    )
    return {
        "commentId": str(raw.get("id") or raw.get("commentId") or raw.get("cid") or f"comment_{idx + 1}"),
        "postId": str(raw.get("postId") or raw.get("videoId") or raw.get("aweme_id") or ""),
        "postTitle": clean_text(raw.get("postTitle") or ""),
        "platform": detect_platform(raw, default_platform),
        "author": author,
        "content": content,
        "likes": safe_int(raw.get("likes") or raw.get("likeCount") or raw.get("likesCount") or raw.get("diggCount") or raw.get("voteCount") or raw.get("score")),
        "createTime": str(raw.get("createTime") or raw.get("timestamp") or raw.get("createdAt") or ""),
    }


def _match_keyword(text_lower: str, kw_lower: str) -> bool:
    if not kw_lower:
        return False
    # For short ASCII words (<=3 chars like "api", "mac", "bug", "ocr"), enforce word boundaries to avoid false hits
    if kw_lower.isascii() and len(kw_lower) <= 4 and kw_lower.isalnum():
        return bool(re.search(rf"\b{re.escape(kw_lower)}\b", text_lower))
    return kw_lower in text_lower


def score_comment(
    comment: Dict[str, Any],
    custom_keywords: Optional[List[str]] = None,
    niche_topic: str = "General Social Research",
) -> Dict[str, Any]:
    text = comment["content"]
    lower = text.lower()
    matched_clusters: List[str] = []
    matched_keywords: List[str] = []
    score = 0.0

    for cluster in DEMAND_CLUSTERS:
        hits = []
        for kw in cluster["keywords"]:
            if _match_keyword(lower, kw.lower()):
                hits.append(kw)
        if hits:
            matched_clusters.append(cluster["id"])
            matched_keywords.extend(hits[:4])
            # Base weight + small diversity bonus for multiple distinct hits
            score += cluster["weight"] + min(len(hits) - 1, 3) * 3.0

    if custom_keywords:
        custom_hits = []
        for ckw in custom_keywords:
            c = str(ckw or "").strip()
            if c and _match_keyword(lower, c.lower()):
                custom_hits.append(c)
        if custom_hits:
            matched_clusters.append("custom_watchlist")
            matched_keywords.extend(custom_hits[:4])
            score += 14.0 + min(len(custom_hits) - 1, 3) * 2.5

    # Question & urgency signal
    has_question = any(sig in lower for sig in QUESTION_SIGNALS)
    if has_question:
        score += 8.0

    # Social proof boost via log-scaled likes
    likes = comment.get("likes", 0)
    if likes > 0:
        score += min(15.0, math.log10(likes + 1) * 7.5)

    # Deduplicate matched_keywords preserving order
    dedup_kws: List[str] = []
    seen_kw = set()
    for kw in matched_keywords:
        k = kw.lower()
        if k not in seen_kw:
            seen_kw.add(k)
            dedup_kws.append(kw)

    intent_score = int(min(100, round(score)))
    if intent_score >= 70:
        tier = "S-Hot-Lead"
    elif intent_score >= 45:
        tier = "A-High-Intent"
    elif intent_score >= 20:
        tier = "B-Warm-Signal"
    else:
        tier = "C-Ambient"

    primary_cluster = matched_clusters[0] if matched_clusters else "unclassified"
    return {
        "recordType": "comment_lead",
        "nicheTopic": niche_topic,
        "platform": comment["platform"],
        "commentId": comment["commentId"],
        "postId": comment["postId"],
        "postTitle": comment["postTitle"],
        "author": comment["author"],
        "content": text,
        "likes": likes,
        "createTime": comment["createTime"],
        "intentScore": intent_score,
        "priorityTier": tier,
        "primaryCluster": primary_cluster,
        "matchedClusters": matched_clusters,
        "matchedKeywords": dedup_kws,
        "hasQuestionSignal": has_question,
    }


def analyze_post_hooks(posts: List[Dict[str, Any]], niche_topic: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    hook_rows: List[Dict[str, Any]] = []
    hashtag_stats: Dict[str, Dict[str, Any]] = {}

    for post in posts:
        for tag in post["hashtags"]:
            key = tag.lower()
            if key not in hashtag_stats:
                hashtag_stats[key] = {"hashtag": tag, "postCount": 0, "totalLikes": 0, "totalCollects": 0}
            hashtag_stats[key]["postCount"] += 1
            hashtag_stats[key]["totalLikes"] += post["likes"]
            hashtag_stats[key]["totalCollects"] += post["collects"]

    for hook_id, hook_label, patterns in TITLE_HOOK_PATTERNS:
        matched_posts = []
        for post in posts:
            haystack = f"{post['title']} {post['desc']}"
            if any(re.search(pat, haystack, flags=re.IGNORECASE) for pat in patterns):
                matched_posts.append(post)
        if not matched_posts:
            continue
        avg_likes = round(sum(p["likes"] for p in matched_posts) / len(matched_posts), 1)
        avg_collects = round(sum(p["collects"] for p in matched_posts) / len(matched_posts), 1)
        avg_ratio = round(sum(p["collectLikeRatio"] for p in matched_posts) / len(matched_posts), 3)
        top_post = max(matched_posts, key=lambda p: p["totalInteractions"])
        hook_rows.append(
            {
                "recordType": "hook_pattern",
                "nicheTopic": niche_topic,
                "platform": top_post["platform"],
                "hookId": hook_id,
                "primaryCluster": hook_id,
                "priorityTier": "Hook-Insight",
                "intentScore": min(100, int(round(avg_ratio * 50 + min(len(matched_posts) * 10, 40)))),
                "matchedPostCount": len(matched_posts),
                "avgLikes": avg_likes,
                "avgCollects": avg_collects,
                "avgCollectLikeRatio": avg_ratio,
                "author": top_post["author"],
                "content": f"{hook_label} | Top Example: {top_post['title'][:120]}",
                "likes": top_post["likes"],
                "postId": top_post["postId"],
                "matchedClusters": [hook_id],
                "matchedKeywords": top_post["hashtags"][:5],
            }
        )

    hook_rows.sort(key=lambda r: (r["avgCollectLikeRatio"], r["avgLikes"]), reverse=True)
    top_hashtags = sorted(
        hashtag_stats.values(),
        key=lambda h: (h["postCount"], h["totalCollects"] + h["totalLikes"]),
        reverse=True,
    )[:15]
    return hook_rows, top_hashtags


def run_deterministic_analysis(actor_input: Dict[str, Any]) -> Dict[str, Any]:
    """Execute complete deterministic mining pipeline and return dataset rows + executive summary."""
    niche_topic = clean_text(actor_input.get("nicheTopic") or "General Social Research")
    default_platform = str(actor_input.get("platform") or "auto").strip().lower()
    raw_posts = actor_input.get("posts") or []
    raw_comments = actor_input.get("comments") or []
    custom_keywords = [str(k).strip() for k in (actor_input.get("customKeywords") or []) if str(k).strip()]
    min_intent_score = max(0, min(100, safe_int(actor_input.get("minIntentScore", 0))))
    max_items = max(1, min(50_000, safe_int(actor_input.get("maxItems", 2000)) or 2000))
    deduplicate = bool(actor_input.get("deduplicateComments", True))

    posts = [normalize_post(p, i, default_platform) for i, p in enumerate(raw_posts) if isinstance(p, dict)]
    post_title_map = {p["postId"]: p["title"] for p in posts if p["postId"]}

    # Normalize & deduplicate comments
    normalized_comments: List[Dict[str, Any]] = []
    seen_texts = set()
    duplicates_removed = 0
    for i, raw_c in enumerate(raw_comments):
        if not isinstance(raw_c, dict):
            continue
        c = normalize_comment(raw_c, i, default_platform)
        if not c["content"]:
            continue
        if not c["postTitle"] and c["postId"] in post_title_map:
            c["postTitle"] = post_title_map[c["postId"]]
        norm_key = re.sub(r"\s+", " ", c["content"].lower()).strip()
        if deduplicate and norm_key in seen_texts:
            duplicates_removed += 1
            continue
        seen_texts.add(norm_key)
        normalized_comments.append(c)
        if len(normalized_comments) >= max_items:
            break

    scored_comments = [score_comment(c, custom_keywords, niche_topic) for c in normalized_comments]
    scored_comments.sort(key=lambda r: (r["intentScore"], r["likes"]), reverse=True)

    # Aggregate cluster counts & top keywords
    cluster_counts: Dict[str, int] = collections.Counter()
    keyword_counts: Dict[str, int] = collections.Counter()
    tier_counts: Dict[str, int] = collections.Counter()
    for row in scored_comments:
        tier_counts[row["priorityTier"]] += 1
        for cl in row["matchedClusters"]:
            cluster_counts[cl] += 1
        for kw in row["matchedKeywords"]:
            keyword_counts[kw.lower()] += 1

    filtered_leads = [r for r in scored_comments if r["intentScore"] >= min_intent_score]
    hook_rows, top_hashtags = analyze_post_hooks(posts, niche_topic)

    # Cluster summary rows
    cluster_labels = {c["id"]: c["label"] for c in DEMAND_CLUSTERS}
    cluster_labels["custom_watchlist"] = "Custom Watchlist Keywords"
    summary_rows: List[Dict[str, Any]] = []
    total_analyzed = max(len(scored_comments), 1)
    for cl_id, cnt in cluster_counts.most_common():
        examples = [r["content"] for r in scored_comments if cl_id in r["matchedClusters"]][:3]
        share_pct = round(cnt * 100.0 / total_analyzed, 1)
        summary_rows.append(
            {
                "recordType": "painpoint_summary",
                "nicheTopic": niche_topic,
                "platform": default_platform,
                "primaryCluster": cl_id,
                "clusterLabel": cluster_labels.get(cl_id, cl_id),
                "priorityTier": "Cluster-Summary",
                "intentScore": min(100, int(round(share_pct))),
                "commentCount": cnt,
                "sharePercent": share_pct,
                "author": "Taxonomy Engine",
                "content": f"{cluster_labels.get(cl_id, cl_id)}: {cnt} comments ({share_pct}%) | Examples: {' || '.join(e[:80] for e in examples)}",
                "likes": sum(r["likes"] for r in scored_comments if cl_id in r["matchedClusters"]),
                "matchedClusters": [cl_id],
                "matchedKeywords": [k for k, _ in keyword_counts.most_common(6)],
            }
        )

    executive_summary = {
        "generatedAtUtc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "nicheTopic": niche_topic,
        "platform": default_platform,
        "counts": {
            "postsAnalyzed": len(posts),
            "rawCommentsReceived": len(raw_comments),
            "commentsAnalyzed": len(scored_comments),
            "duplicatesRemoved": duplicates_removed,
            "leadsEmitted": len(filtered_leads),
        },
        "priorityTierDistribution": dict(tier_counts),
        "demandClusterCounts": dict(cluster_counts),
        "topKeywords": [{"keyword": k, "count": v} for k, v in keyword_counts.most_common(20)],
        "topHashtags": top_hashtags,
        "topLeadsPreview": [
            {
                "intentScore": r["intentScore"],
                "priorityTier": r["priorityTier"],
                "primaryCluster": r["primaryCluster"],
                "author": r["author"],
                "content": r["content"],
                "likes": r["likes"],
            }
            for r in filtered_leads[:10]
        ],
    }

    dataset_rows = summary_rows + hook_rows + filtered_leads
    return {
        "datasetRows": dataset_rows,
        "executiveSummary": executive_summary,
        "metrics": {
            "commentsAnalyzed": len(scored_comments),
            "postsAnalyzed": len(posts),
            "hookPatternsFound": len(hook_rows),
        },
    }


async def synthesize_with_byok_llm(
    executive_summary: Dict[str, Any],
    top_leads: List[Dict[str, Any]],
    api_key: str,
    base_url: str = "https://api.openai.com/v1",
    model: str = "gpt-4o-mini",
    http_post_fn: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """
    Optional BYOK OpenAI-compatible LLM commercial synthesis.
    Never logs or returns api_key; redacts api_key from any exception text.
    """
    if not api_key or not api_key.strip():
        raise ValueError("llmApiKey is required when enableLlmSynthesis is true.")

    parsed = urlparse(base_url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Invalid llmBaseUrl: must be a valid http(s) URL.")

    endpoint = base_url.rstrip("/") + "/chat/completions"
    trimmed_leads = [
        {
            "score": r["intentScore"],
            "cluster": r["primaryCluster"],
            "likes": r["likes"],
            "text": r["content"][:220],
        }
        for r in top_leads[:25]
    ]

    system_prompt = (
        "You are a concise B2B product researcher. Analyze the provided social comment leads and "
        "return strictly valid JSON with keys: "
        "'executiveVerdict' (string), "
        "'topPainPoints' (array of up to 5 objects with 'painPoint', 'evidenceQuote', 'productOpportunity'), "
        "'contentHooks' (array of 3 objects with 'angle', 'openingHook', 'targetCluster'). "
        "Base every claim strictly on the supplied data."
    )
    user_payload = json.dumps(
        {
            "nicheTopic": executive_summary.get("nicheTopic"),
            "demandClusterCounts": executive_summary.get("demandClusterCounts"),
            "topKeywords": executive_summary.get("topKeywords", [])[:12],
            "topScoredComments": trimmed_leads,
        },
        ensure_ascii=False,
    )

    body = {
        "model": model.strip() or "gpt-4o-mini",
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_payload},
        ],
    }
    headers = {
        "Authorization": f"Bearer {api_key.strip()}",
        "Content-Type": "application/json",
    }

    try:
        if http_post_fn is not None:
            resp_json = await http_post_fn(endpoint, headers=headers, json_body=body)
        else:
            import httpx

            async with httpx.AsyncClient(timeout=45.0) as client:
                resp = await client.post(endpoint, headers=headers, json=body)
                resp.raise_for_status()
                resp_json = resp.json()

        raw_content = resp_json["choices"][0]["message"]["content"]
        parsed_brief = json.loads(raw_content) if isinstance(raw_content, str) else raw_content
        return {
            "recordType": "ai_synthesis",
            "nicheTopic": executive_summary.get("nicheTopic", ""),
            "platform": executive_summary.get("platform", "auto"),
            "primaryCluster": "ai_synthesis",
            "priorityTier": "Executive-Brief",
            "intentScore": 100,
            "author": f"BYOK-LLM ({model})",
            "content": str(parsed_brief.get("executiveVerdict") or "Structured commercial brief generated."),
            "likes": 0,
            "matchedClusters": ["ai_synthesis"],
            "matchedKeywords": [],
            "brief": parsed_brief,
        }
    except Exception as exc:
        safe_msg = redact_secret(str(exc), api_key)
        raise RuntimeError(f"BYOK LLM synthesis failed: {safe_msg}") from None
