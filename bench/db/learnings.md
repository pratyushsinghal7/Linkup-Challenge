# What normal search can't do: learnings from building benchmark v3

_Generated 2026-12-01 from 892 checked candidates._

## Numbers

```json
{
 "by_category": {
  "eu_tenders_local_language": "78/80 survive (98%)",
  "multi_hop_computed": "24/74 survive (32%)",
  "niche_software_releases": "68/70 survive (97%)",
  "honesty_traps": "32/70 survive (46%)",
  "exhaustive_lists": "62/66 survive (94%)",
  "fda_clearances": "34/60 survive (57%)",
  "federal_contracts": "58/60 survive (97%)",
  "new_clinical_trials": "34/55 survive (62%)",
  "filing_figures": "9/50 survive (18%)",
  "point_in_time_filings": "9/50 survive (18%)",
  "nih_grants": "48/50 survive (96%)",
  "enrichment_rows": "49/50 survive (98%)",
  "early_signals_form_d": "28/45 survive (62%)",
  "french_registry": "21/34 survive (62%)",
  "kyb_ownership": "5/30 survive (17%)",
  "deep_documents": "1/10 survive (10%)",
  "breaking_news": "1/8 survive (12%)",
  "stale_web": "0/8 survive (0%)",
  "multi_hop": "0/6 survive (0%)",
  "point_in_time": "1/5 survive (20%)",
  "non_english": "1/5 survive (20%)",
  "dynamic_and_gated": "0/4 survive (0%)",
  "registries_databases": "0/2 survive (0%)"
 },
 "by_question_type": {
  "eu_tenders_local_language/ted_notice_number+tender_deadline": "78/80 survive (98%)",
  "multi_hop_computed/latest_value_usd+yoy_change_pct": "24/74 survive (32%)",
  "niche_software_releases/latest_version+release_date": "68/70 survive (97%)",
  "federal_contracts/award_amount_usd+award_id": "58/60 survive (97%)",
  "new_clinical_trials/nct_id+phase+planned_enrollment": "34/55 survive (62%)",
  "filing_figures/period_end+value_usd": "9/50 survive (18%)",
  "point_in_time_filings/value_usd": "9/50 survive (18%)",
  "nih_grants/award_amount_usd+project_number": "48/50 survive (96%)",
  "exhaustive_lists/pi_name": "40/40 survive (100%)",
  "french_registry/date_creation+dirigeants+siren": "21/34 survive (62%)",
  "fda_clearances/decision_date+k_number": "20/30 survive (67%)",
  "fda_clearances/applicant+device_name": "14/30 survive (47%)",
  "kyb_ownership/parent_country+ultimate_parent": "5/30 survive (17%)",
  "enrichment_rows/k_number+k_number+k_number": "24/25 survive (96%)",
  "enrichment_rows/amount_raised_usd+amount_raised_usd+amount_raised_usd": "25/25 survive (100%)",
  "exhaustive_lists/name": "17/20 survive (85%)",
  "early_signals_form_d/industry+total_offering_usd": "14/19 survive (74%)",
  "honesty_traps/number_of_bids_received+tender_deadline": "15/17 survive (88%)",
  "early_signals_form_d/amount_raised_usd+first_sale_date": "7/14 survive (50%)",
  "honesty_traps/lead_investor+pre_money_valuation": "3/14 survive (21%)",
  "honesty_traps/phase+sponsor": "0/13 survive (0%)",
  "honesty_traps/applicant+device_name": "1/13 survive (8%)",
  "honesty_traps/premise_check+project_number": "13/13 survive (100%)",
  "early_signals_form_d/executive_officers": "7/12 survive (58%)",
  "exhaustive_lists/amount_usd+company": "3/3 survive (100%)",
  "stale_web/ceo_start_date+current_ceo_name": "0/2 survive (0%)",
  "breaking_news/departing_ceo_monthly_advisor_fee_usd+new_ceo_annual_base_salary_usd+new_ceo_name": "0/1 survive (0%)",
  "breaking_news/departing_ceo_consulting_end_date+effective_date+interim_ceo_name": "1/1 survive (100%)",
  "breaking_news/new_ceo_name+predecessor_advisor_until+prior_role": "0/1 survive (0%)",
  "breaking_news/new_ceo_most_recent_role+new_ceo_name+owner_firm": "0/1 survive (0%)",
  "breaking_news/new_cfo_name+new_cfo_previous_company+outgoing_cfo_name": "0/1 survive (0%)",
  "breaking_news/ceo_effective_date+originally_expected_timing+predecessor_name": "0/1 survive (0%)",
  "deep_documents/off_balance_sheet_content_obligations_busd+total_content_obligations_busd": "0/1 survive (0%)",
  "deep_documents/divestiture_reduction_musd+stored_value_loyalty_deferred_rev_fy2026_musd": "0/1 survive (0%)",
  "dynamic_and_gated/active_user_threshold+active_workspace_threshold+resubmission_wait_days": "0/1 survive (0%)",
  "deep_documents/accrued_warranty_end_q3_2026_musd+preexisting_warranty_change_q3_2026_musd": "0/1 survive (0%)",
  "dynamic_and_gated/max_retry_after_before+max_retry_after_now+requests_per_minute_business": "0/1 survive (0%)",
  "point_in_time/rate_effective_date+section31_fee_rate_per_million": "0/1 survive (0%)",
  "point_in_time/late_payment_interest_rate+repayment_interest_rate": "1/1 survive (100%)",
  "dynamic_and_gated/enforcement_start_date+hourly_points_quota": "0/1 survive (0%)",
  "deep_documents/loyalty_deferred_revenue_dec2025_musd+miles_earned_2025_musd": "0/1 survive (0%)",
  "multi_hop/acquirer+name+transaction_value_usd_billion": "0/1 survive (0%)",
  "multi_hop/announced_enterprise_value_usd_b+days_announcement_to_close+ev_to_trailing_fy_revenue_multiple": "0/1 survive (0%)",
  "breaking_news/amount_cad+amount_usd+lead_investor": "0/1 survive (0%)",
  "dynamic_and_gated/enforcement_start_date+error_status_and_code+grace_period": "0/1 survive (0%)",
  "multi_hop/cereal_company_acquirer+days_between_completions+snacks_company_acquirer": "0/1 survive (0%)",
  "point_in_time/ceo_name+interim_executive_chair": "0/1 survive (0%)",
  "point_in_time/director_name+tenure_effective_date+title_on_date": "0/1 survive (0%)",
  "breaking_news/amount_eur+name": "0/1 survive (0%)",
  "multi_hop/acquired_company+cash_price_per_share_usd+days_announcement_to_completion": "0/1 survive (0%)",
  "point_in_time/designated_by+official_name+title": "0/1 survive (0%)",
  "deep_documents/indefinitely_reinvested_foreign_earnings_musd+self_insurance_liabilities_fy2026_musd": "0/1 survive (0%)",
  "multi_hop/bjs_membership_fees_pct_of_operating_income+costco_membership_fees_pct_of_operating_income+gap_percentage_points": "0/1 survive (0%)",
  "registries_databases/business_address+sec_file_number": "0/1 survive (0%)",
  "stale_web/current_cfo_name": "0/1 survive (0%)",
  "multi_hop/foot_locker_business_q3_fy2026_net_sales_usd_m+foot_locker_standalone_q3_2024_sales_usd_m+pct_change": "0/1 survive (0%)",
  "deep_documents/stores_asia_excl_japan_2024+stores_japan_2024+stores_united_states_2024": "0/1 survive (0%)",
  "deep_documents/duv_units_2024+exe_units_2024+nxe_units_2024": "0/1 survive (0%)",
  "stale_web/current_ceo_name+predecessor_ceo_name": "0/1 survive (0%)",
  "deep_documents/female_ratio_top_mgmt_2023_12_31+female_ratio_top_mgmt_2024_12_31": "0/1 survive (0%)",
  "stale_web/also_holds_role+board_chair_name": "0/1 survive (0%)",
  "stale_web/ceo_status+current_ceo_name": "0/1 survive (0%)",
  "stale_web/current_company_name+name_effective_date": "0/1 survive (0%)",
  "registries_databases/allotment_date+total_share_capital_gbp": "0/1 survive (0%)",
  "stale_web/legal_company_name+ticker_symbol": "0/1 survive (0%)",
  "deep_documents/sales_rebate_provisions_end_2024_dkk_m+us_gross_to_net_share_2024": "0/1 survive (0%)",
  "non_english/insolvency_court+order_date+provisional_administrator": "0/1 survive (0%)",
  "exhaustive_lists/active_ingredient+brand_name": "1/1 survive (100%)",
  "deep_documents/csrd_share_of_pwc_fees+pwc_csrd_verification_fee_2024_eur_m+pwc_total_fees_2024_eur_m": "1/1 survive (100%)",
  "non_english/court_file_number+order_date+provisional_administrator": "0/1 survive (0%)",
  "non_english/case_number+masseverwalter+proposed_quota_percent": "0/1 survive (0%)",
  "exhaustive_lists/company_name+financing_type": "1/1 survive (100%)",
  "non_english/cash_deposit_deadline+cash_quota_percent+total_quota_percent": "0/1 survive (0%)",
  "exhaustive_lists/active_substance+brand_name": "0/1 survive (0%)",
  "non_english/council_vote_date+dsp_contract_duration": "1/1 survive (100%)"
 },
 "by_age_of_fact": {
  "<=7d": "238/324 survive (73%)",
  "8-30d": "199/259 survive (77%)",
  "31-90d": "87/182 survive (48%)",
  ">90d": "36/123 survive (29%)",
  "unknown": "3/4 survive (75%)"
 },
 "by_language": {
  "en": "442/712 survive (62%)",
  "English": "8/48 survive (17%)",
  "fr": "34/47 survive (72%)",
  "de": "8/8 survive (100%)",
  "nl": "7/7 survive (100%)",
  "pt": "7/7 survive (100%)",
  "sv": "7/7 survive (100%)",
  "pl": "7/7 survive (100%)",
  "it": "7/7 survive (100%)",
  "es": "7/7 survive (100%)",
  "cs": "7/7 survive (100%)",
  "da": "4/6 survive (67%)",
  "el": "4/5 survive (80%)",
  "ro": "4/4 survive (100%)",
  "fi": "4/4 survive (100%)",
  "German": "0/2 survive (0%)",
  "sl": "2/2 survive (100%)",
  "sk": "2/2 survive (100%)",
  "lt": "2/2 survive (100%)",
  "French": "0/1 survive (0%)"
 },
 "by_answerability": {
  "answerable": "531/822 survive (65%)",
  "unanswerable": "4/40 survive (10%)",
  "partial": "15/17 survive (88%)",
  "false_premise": "13/13 survive (100%)"
 },
 "baseline_failure_modes_on_survivors": {
  "said_not_found": 262,
  "partially_correct": 148,
  "outdated_value": 78,
  "wrong_entity": 39,
  "incomplete_list": 17,
  "invented_value": 11,
  "refused_or_error": 7,
  "answered_correctly": 1
 }
}
```

## Abstracted principles

# Why ordinary search agents fail, and how to write tasks they fail

"Survive" means the task defeated the baseline agent, so a high survival rate means a hard task. Overall, 531 of 822 answerable tasks survived (65%).

## 1. Headline findings

**Freshness and "latest value" are hard only when a stale answer exists.**
- Age of fact: ≤7d 73% survive, 8–30d 77%, 31–90d 48%, >90d 29%. Newer facts survive more often.
- This is not "old facts are easy." Old facts are easy when many pages mention them. New facts are hard when nothing indexes them yet.
- The most common baseline failures were `said_not_found` (262) and `partially_correct` (148). `outdated_value` (78) was third.

**The biggest failure driver is a structured database or registry the search tool can't query.** Search returns snippets, not records.
- Near-total survival, where the data lives in a registry or a long tail of records:
  - federal contracts 97%
  - NIH grants 96%
  - niche software releases 97%
  - TED tenders 98%
  - exhaustive 510(k) lists 94%
  - enrichment rows 98%
- Much lower survival, where the data is in the large, widely mirrored sources the agent can reach:
  - SEC filing figures 18%
  - point-in-time filings 18%
  - KYB ownership 17%
  - deep documents 10%
  - stale-web 0%
  - breaking news 12%

**Language made no difference.** Local-language tender questions in de, nl, pt, sv, pl, it, es, cs, ro, fi, sl, sk and lt were 100% survived. The cause is the data source (TED notice numbers), not the language. Plain "English" was 17% only because those categories were SEC and filing tasks. French was 72%, driven by the registry itself, not the language.

## 2. Properties that make tasks hard

1. **Identifier the agent must discover, not read.**
   - Tasks asking for TED notice numbers (98%), NCT IDs, award IDs plus amounts (97%), K-numbers and project numbers with year suffixes (96%) almost always beat the agent.
   - Typical failures: it found the parent BPA instead of the order, or it gave `-03` instead of `-04`.
   - The reverse direction does not work. Given K261295, finding the applicant was easy (47–67% survival at best).
2. **Multiple versions of the same entity.** The agent grabs the first plausible record.
   - Examples: an older Virata clearance (K250908 versus K262731), an older Form D/A ($15M versus $16M), the GitHub release instead of PyPI.
   - Choosing the latest of several versions is a reliable failure.
3. **Tool budget exhaustion.** Many failures were "usage limit hit, returned null." Tasks needing several lookups (three-row enrichment, list enumeration, multi-field answers) amplify this.
4. **Exhaustive lists.** The agent returns fewer items, or none, when it needs complete coverage.
   - The OAP, JKA and MAX product-code windows are examples.
   - An 80% recall threshold is easily missed.
   - A snapshot ending in July 2026 gave no data for the Oct–Dec window.
5. **Computation across periods.**
   - Multi-hop computed questions (latest value plus year-over-year change) survived 32%.
   - The agent finds one number and substitutes a mismatched comparison period (fiscal year-end instead of the same quarter a year earlier).
   - It also sums components wrongly (trade plus unbilled receivables).
6. **Deep documents.** Facts buried in tables inside 10-Ks and annual reports (warranty accruals, deferred revenue, unit counts by segment) survived 10%. Snippets rarely show them. The exception was Netflix's content obligations, which are widely quoted.
7. **Point-in-time and dated rules.** Fee rates, interest rates and thresholds "as of date X" or "as of the last quarter" were mostly missed. The agent applies the current rule or a formula from memory.
8. **Breaking news.** Questions about an 8-K filed days ago (CEO change terms, salary, advisor fee) survived 0/6 except one.
9. **KYB and ultimate parent.** Survival was 17%. The agent guesses from name prefixes ("CA" → Castellum) or from similar corporate lineages.
10. **Honesty traps depend on the type of trap.**
    - Pre-money valuation or lead investor "not disclosed": 21%.
    - Phase and sponsor: 0% survived.
    - Applicant and device: 8% survived.
    - A false-premise check (`premise_check`) was caught 100% of the time, but this is a different measure.
    - Unanswerable questions survived only 10%, and false premises 100%.

## 3. Things that made little difference

- **Language** of the question (see above).
- **Topic or industry** in itself.
- **Surface obscurity of the entity.** Niche software and tiny companies were easy to beat. Obscurity matters only when the answer lives in a database.
- **Stray scratch text** in the final answer.
- **Asking for several fields.** It matters only when one of them needs a deep lookup.

## 4. Recipes for writing tasks the agent will fail

- Ask for a **record identifier plus a value that sits in a registry**: contract award ID and amount, project number with year suffix, NCT ID with phase and enrollment, TED notice number.
- Ask for the **latest** record where an older one with the same name exists (device clearance, package version, Form D/A).
- Ask for **a complete list over a date window** after the agent's index snapshot, with 3–4 items so a single miss falls below the threshold.
- Require **computation across periods**: latest balance versus the same date one year earlier, percentage change, days between events.
- Use **filing line items** a snippet won't show: totals that need summing, a $0 value, non-current items.
- Anchor to **an exact past date** for a rate or rule, such as an interest or fee rate effective that day.
- Use **a deep-document table value** from a specific fiscal year of an annual report.
- Use **a very recent event** with specific figures from the filing itself.
- Ask for **ultimate parents** of small subsidiaries with misleading names.
- For honesty traps, ask for **undisclosed fields** (valuation, lead investor, phase) in the same question as plausible-looking ones.

**Avoid:** widely mirrored facts (famous CEOs, Netflix-style headline numbers, big news covered by many outlets). They survive less than 20% of the time even when phrased as "current."
