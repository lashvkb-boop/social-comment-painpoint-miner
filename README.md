# Social Comment Pain-Point & Hook Miner

Turn raw social media posts and comments JSON (from TikTok, YouTube, Instagram, Reddit, Xiaohongshu, Douyin, or any Apify Scraper Dataset) into **actionable buyer-intent leads, ranked pain-point clusters, viral title hook benchmarks, and optional BYOK LLM commercial briefs**.

Built for e-commerce brands, indie SaaS builders, content agencies, and product researchers who want structured signal instead of manually scrolling through thousands of noisy comments.

---

## Why Use This Actor?

Most social scrapers give you raw JSON dumps of posts and comments — leaving you to manually read hundreds of rows to answer:
- **Who is asking where to buy, asking for a link, or asking about pricing?** (`purchase_link`)
- **What competitor frustrations, errors, or workflow bottlenecks keep repeating?** (`pain_frustration`)
- **Which exact tools, scripts, templates, or tutorials are viewers requesting?** (`tool_tutorial`)
- **What platform or format specs matter most (`Mac`, `offline`, `PDF`, `XML`, `CSV`, `API`, `batch`)?** (`compat_feature`)
- **Which title/opening hook formulas drive the highest save-to-like utility ratio?** (`hook_pattern`)

This Actor runs a **fast, 100% deterministic bilingual (English + Chinese) scoring engine** by default — zero external LLM costs, reproducible results, sub-second execution — with an **optional Bring-Your-Own-Key (BYOK) LLM synthesis stage** if you want an AI executive summary on top of the scored leads.

---

## Input Format

You can feed data in **two ways** (or combine both):
1. **Inline JSON Arrays**: Pass `posts` and/or `comments` directly in the input form or via API.
2. **Remote Dataset URL (`datasetUrl`)**: Pass a public JSON items URL (such as the dataset output URL from any Apify TikTok / YouTube / Instagram / Reddit Scraper).

Flexible field aliases are normalized automatically (`text`/`content`/`body`, `likes`/`diggCount`/`likeCount`/`voteCount`, `collects`/`collectCount`/`saves`, `author`/`username`/`ownerUsername`, etc.).

### Example Input
```json
{
  "nicheTopic": "E-Invoice & Expense Automation",
  "platform": "auto",
  "posts": [
    {
      "id": "p_001",
      "platform": "tiktok",
      "title": "Stop spending 2 hours sorting 50 PDF invoices — 1-click offline batch script",
      "likes": 1840,
      "collects": 2410,
      "comments": 196,
      "shares": 310,
      "plays": 42000,
      "hashtags": ["productivity", "accounting", "automation"]
    }
  ],
  "comments": [
    {
      "id": "c_101",
      "postId": "p_001",
      "author": "sarah_ops",
      "text": "Where can I buy or download this tool? Manual copy-paste from PDFs is so annoying!",
      "likes": 48
    }
  ],
  "customKeywords": ["XML", "offline", "Mac"],
  "minIntentScore": 0,
  "maxItems": 2000,
  "deduplicateComments": true,
  "enableLlmSynthesis": false
}
```

---

## Output Dataset Structure

Every run produces:
1. **Apify Dataset Items** (clean table view in Apify Console, exportable to JSON / CSV / Excel / Webhook / n8n):
   - `recordType: "painpoint_summary"` — Cluster counts, share percentages, and verbatim top examples.
   - `recordType: "hook_pattern"` — Title hook formula benchmarks (`avgLikes`, `avgCollects`, `avgCollectLikeRatio`, top example).
   - `recordType: "comment_lead"` — Deduplicated comments ranked by `intentScore` (`0–100`) and `priorityTier` (`S-Hot-Lead`, `A-High-Intent`, `B-Warm-Signal`, `C-Ambient`) with `matchedClusters` and `matchedKeywords`.
   - `recordType: "ai_synthesis"` *(only when `enableLlmSynthesis: true`)* — Structured JSON brief with Top 5 pain points, verbatim evidence quotes, and 3 content hook angles.
2. **Key-Value Store `EXECUTIVE_SUMMARY`**: Compact JSON summary with KPI counts, tier distribution, top 20 keywords, top 15 hashtags, and Top 10 leads preview.

---

## Transparent Pay-Per-Event Pricing

| Event Name | Description | Suggested Price |
| :--- | :--- | :--- |
| `actor-start` | Per Actor run start | `$0.005` |
| `comment-analyzed` | Per deduplicated comment analyzed & scored | `$0.0015` (`$1.50` / 1,000 comments) |
| `hook-report-generated` | Post hook pattern & cluster summary generated | `$0.01` |
| `llm-synthesis-completed` | Optional BYOK LLM synthesis (only if enabled & succeeded) | `$0.02` |

*Set `maxItems` in input to strictly cap your per-run budget.*

---

## Security & Privacy Disclosure

- **Zero Hardcoded Credentials**: This Actor contains no bundled API keys.
- **Encrypted BYOK Secrets**: If you opt into `enableLlmSynthesis`, `llmApiKey` is declared `"isSecret": true` in `input_schema.json` (encrypted by Apify), sent solely to your chosen `llmBaseUrl`, never logged, never stored in outputs, and redacted automatically on error paths.
- **No Unauthorized Scraping**: This Actor analyzes data *you provide* (inline JSON or your own dataset URL) — it does not bypass logins, paywalls, or CAPTCHAs.

---

## Local Development & Testing

```bash
# Run unit & security tests
pytest -v tests/test_actor.py

# Run standalone locally on sample data
python -m src.main --input sample_data/sample_input.json --output-dir ./local_out
```
