# CFO Decision Memo — Zippto Night Owl

**To:** Chief Financial Officer & VP Growth  
**From:** Rahul Raj (`Rahulraj35`), Data Analyst  
**Date:** 26 December 2026  
**Scope:** 316,981 clean delivered orders across 16 weeks (Launch: 28 Sep 2026, IST)

---

## Decision (Effective Week 17)

**Keep Night Owl running in all 4 cities, immediately end the ₹25 free-delivery waiver, and consolidate Gurugram and Hyderabad from 4 to 2 night-enabled dark stores each.**

Neither shutting down Night Owl (CFO's concern) nor extending free delivery (Growth's proposal) is justified. On the same 8-week base, these two actions flip Night Owl from **−₹6.32 L loss (−₹41.0 L/yr run-rate)** to **+₹1.39 L profit (+₹9.0 L/yr run-rate)** — a **+₹50.1 L annualized turnaround**.

| Headline KPI | Current (W9–W16) | Recommended Plan |
|---|---|---|
| Night CM / order | **−₹21.52** | **+₹5.07\*** |
| 8-week night CM | **−₹6,31,513** | **+₹1,39,036\*** |
| Annualized run-rate | **−₹41.05 L / yr** | **+₹9.04 L / yr** |
| Next 4-week forecast CM (W17–W20) | **−₹3,31,434** | **+₹1,11,001** |

*\*Conservative counterfactual uses `control × 2` volume (27,436 orders — zero free-delivery subsidy lift, matching Week 16 steady state of −0.03%).*

---

## Three Pieces of Evidence

1. **Headline losses come from half-full dark stores, not broken unit economics.**  
   Before fixed night store overhead (`₹2,300/store-night × 896 store-nights = ₹20,60,800`), Night Owl earns **+₹48.71/order blended (+₹61.99/order when customers pay the ₹25 fee)**. Bengaluru (45.0 orders/store-night) sits at just −₹1.77/order (`SBEN01` already earns +₹0.25/order). By contrast, Gurugram (23.4, −₹50.65/order) and Hyderabad (22.6, −₹52.14/order) generate **₹5.29 L of the ₹6.32 L total loss (84%)**. Consolidating 4→2 stores there halves overhead/order and drops network breakeven to **37.1 orders/store-night** at the ₹25 fee.

2. **Free delivery buys a fleeting launch spike — zero durable demand.**  
   The experiment passed SRM (`21,098 vs 20,902`; χ² = 0.91, p = 0.34) and balanced pre-launch orders, GMV, and CM (all p > 0.48). Pooled lift looks promising (**+14.86%**, 0.7467 vs 0.6501 orders/user, p = 1.7×10⁻¹⁰), but weekly lift collapses straight to zero: **+36.6% (W9) → +27.2% (W10) → +12.1% (W11) → +7.5% (W15, p = 0.062) → −0.03% (W16, p = 0.994)**. Clustered OLS confirms decay (`treat × week = −0.0034` orders/user/week, p = 5.4×10⁻¹⁴, crossing zero at W16.1). Waiving ₹3.94 L in fees generated 2,038 incremental orders — **₹193 of subsidy per incremental ₹62-margin order** (−₹2.63 L variable CM destroyed). New-user conversion was flat (21.53% vs 21.18%, p = 0.38).

3. **Growth's daytime habit halo does not exist in the data.**  
   Night adopters (`n = 8,968`) and non-night users (`n = 33,032`) place virtually identical post-launch day orders (+0.002, p = 0.96). Controlled Difference-in-Differences (adjusting for city, tenure, and experiment group) estimates **−0.053 day orders/user (p = 0.087)**. The randomized free-delivery check agrees: no significant daytime spillover (+0.039, p = 0.125). Night Owl must stand on its own P&L.

---

## Risks, Guardrails & 30-Day Plan

- **Delivery radius & SLA (Gurugram/Hyderabad 4→2 stores):** Keep the 2 highest-density central stores per city. Even with a **−10% demand attrition shock**, 8-week CM stays positive (**+₹79,452**). Rollback trigger: 15-min SLA drops below 72% (currently 80.3%).
- **Mumbai sits near breakeven (−₹1.41/order, −₹11.4k / 8 wks):** At zero-lift `control × 2` volume, Mumbai needs just +0.6 extra orders/store-night to flip positive; test a ₹29 night fee or ₹350 MOV before running night promos.
- **Elevated night refund rate (2.72% vs 1.81% day):** Audit night picking errors and cold-chain stockouts. Target <2.0%; even deducting 22% lost gross margin on refunds, the recommended plan stays positive (**+₹61,437 / 8 wks**).
- **Seasonality & SUTVA:** Oct–Nov omits monsoon/exam surges, and shared riders could create minor spillover (night cancel rates: 4.24% free delivery vs 3.93% control). Monitor W17–W20 actuals against the **14,157-order Holt-Winters forecast** (95% PI: 12,681–15,633).
