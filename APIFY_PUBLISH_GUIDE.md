# Apify Store 3-Minute Publish & PayPal Payout Guide

- **Store Cost**: `$0` (Free developer account on Apify; built-in global credit-card checkout!)
- **Revenue Share**: 80% of net Pay-Per-Event revenue paid to you.
- **Payout Method**: **PayPal** (minimum `$20 USD` payout — no Stripe account required!).

## Step-by-Step Publish Checklist (3 Minutes)

1. **Create Free Apify Account & Push Code**:
   - Sign in at `https://console.apify.com/`
   - Option A (GitHub auto-sync, recommended): Push `02_Apify_Store_Actor/` to a clean public or private GitHub repository -> in Apify Console click **Actors -> Develop new -> Link Git repository** -> paste repo URL -> click **Build**.
   - Option B (Apify CLI):
     ```powershell
     npm install -g apify-cli
     apify login
     cd e:\saves\income_factory\22_Platform_ColdStart_LaunchKit\02_Apify_Store_Actor
     apify push
     ```
2. **Run One Verification Test in Apify Console**:
   - Open your built Actor -> leave the built-in prefill sample data as-is -> click **Start**.
   - Confirm the Dataset table shows `painpoint_summary`, `hook_pattern`, and `comment_lead` rows and Key-Value Store contains `EXECUTIVE_SUMMARY`.
3. **Enable Pay-Per-Event Monetization & Publish to Apify Store**:
   - Go to **Publication** tab -> toggle **Public** -> fill category (`AI` / `Marketing` / `Social Media` / `Analytics`).
   - Go to **Monetization** tab -> choose **Pay per event** -> add the 4 exact event names from `.actor/pay_per_event.json`:
     - `actor-start` (`$0.005`)
     - `comment-analyzed` (`$0.0015`)
     - `hook-report-generated` (`$0.01`)
     - `llm-synthesis-completed` (`$0.02`)
   - Go to **Account Settings -> Payouts** -> bind your **PayPal** email (`$20` minimum withdrawal).
4. **Submit for Apify Store Quality Check**:
   - Click **Publish to Store**. Because `.actor/actor.json`, `input_schema.json`, `output_schema.json`, `dataset_schema.json`, memory caps (`256–1024 MB`), honest `README.md`, and zero-key-leak design are all in place, it meets Apify's Store quality checklist out of the box!
