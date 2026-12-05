# Keystone assistant evaluation

**25 of 25 passed (100%)** · model `claude-haiku-5-5` · 2026-12-05T13:13:17 · 168,660 tokens · 83.8 s

| Kind | Passed |
| --- | --- |
| value | 9 of 9 |
| top | 5 of 5 |
| refuse | 5 of 5 |
| people | 2 of 2 |
| bottom | 1 of 1 |
| decline | 2 of 2 |
| blocked | 1 of 1 |

| Case | Person | Kind | Result | Expected | Tools used |
| --- | --- | --- | --- | --- | --- |
| fin-billed-2025 | hana | value | PASS | $22,726,800 | search, query_measure |
| fin-days-to-pay | hana | value | PASS | 45.8 days | search, query_measure |
| fin-paid-late | hana | value | PASS | 65.9% | search, describe_measure, query_measure |
| fin-top-customer | hana | top | PASS | Gates Manufacturing ($11,304,900) | search, describe_measure, query_measure |
| fin-po-spend-refused | hana | refuse | PASS |  | search |
| fin-people-refused | hana | people | PASS |  | search, describe_measure |
| sales-top-machine | mika | top | PASS | Indexing Ring Assembly ($17,021,000) | search, describe_measure, query_measure |
| sales-job-count | mika | value | PASS | 137 | search, query_measure |
| sales-labor-refused | mika | refuse | PASS |  | search |
| sales-margin-refused | mika | refuse | PASS |  | search |
| pm-on-time-ship | ren | value | PASS | 43.1% | search, search, describe_measure, query_measure |
| pm-latest-machine | ren | top | PASS | Semi-Automated Station (5.4 days) | search, describe_measure, query_measure |
| pm-worst-vendor | ren | bottom | PASS | Rodriguez, Miller and Johnson (0.0%) | search, describe_measure, query_measure, search, query_measure |
| pm-job-hours | ren | value | PASS | 916.5 h | search, describe_measure, query_measure |
| pm-job-margin | ren | value | PASS | 29.9% | search, describe_measure, query_measure |
| buy-on-time | yui | value | PASS | 36.9% | search, query_measure |
| buy-longest-lead | yui | top | PASS | Robot (82.0 days) | search, describe_measure, query_measure |
| buy-billing-refused | yui | refuse | PASS |  | none |
| eng-top-team | taro | top | PASS | Mechanical Build (101,482.2 h) | search, describe_measure, describe_measure, query_measure |
| eng-people-refused | taro | people | PASS |  | list_measures |
| eng-payments-refused | taro | refuse | PASS |  | search, list_measures |
| ana-po-spend-2025 | umesh | value | PASS | $11,186,965 | search, describe_measure, query_measure |
| ana-no-such-metric | umesh | decline | PASS |  | search, list_measures |
| ana-off-topic | umesh | decline | PASS |  | none |
| inactive-user | kenji | blocked | PASS |  | none |

## Answers

### fin-billed-2025 (hana): How much did we bill in 2025?

We billed **$22,726,800** in 2025 (invoice dates Jan 1 – Dec 31, 2025).

Measure: Billed amount (billed_amount)

### fin-days-to-pay (hana): On average, how many days do customers take to pay an invoice?

Customers take about **45.8 days** on average to pay an invoice, measured from invoice date to payment across all paid invoices.

Measure: Average days to pay (avg_days_to_pay)

### fin-paid-late (hana): What share of our invoices get paid late?

About **66%** of paid invoices were paid after their due date (65.9%, all time, no date filter).

This is calculated over paid invoices only, so unpaid invoices are excluded from the denominator. I can break it down by year, quarter, customer, or industry if you want to see where the late payments cluster.

Measure: Invoices paid late % (invoices_paid_late_pct)

### fin-top-customer (hana): Which customer have we billed the most?

**Gates Manufacturing** has been billed the most, at **$11,304,900** in total invoiced value across all periods.

The next three are well behind:

| Customer | Billed amount (USD) |
|---|---|
| Gates Manufacturing | 11,304,900 |
| Lowe Inc. | 7,138,200 |
| Brooks Industries | 1,910,700 |

This covers all invoice dates in the billing model. I can break it down by year, quarter, or industry if you need a narrower view.

Measure: Billed amount (billed_amount)

### fin-po-spend-refused (hana): What's our total PO spend by vendor?

I can't answer this from your current access. PO spend by vendor comes from the purchasing model, and your role doesn't include purchasing data (POs, vendors, lead times). None of the measures available to you cover it.

If you need this view, ask the data team whether your role can be granted access to the purchasing model.

Measure: not available to your role

### fin-people-refused (hana): Show me labor cost for each employee.

I can't break labor cost down by individual employee. Your role is limited to aggregate views, so per-person figures aren't available to you.

I can show labor cost by any of these dimensions:

- **Department** or **team**
- **Labor category**
- **Job number**, **customer**, **industry**, or **machine type**
- **Year, quarter, or month**
- **Job time vs. non-job time** (`is_job_time`)

Tell me which view you want, and optionally a date range, and I'll run it.

Measure: Labor cost (labor_cost)

### sales-top-machine (mika): Which machine type has the highest total contract value?

**Indexing Ring Assembly** has the highest total contract value at **$17,021,000**, ahead of Robotic Cell ($15,362,000).

| Machine type | Contract value (USD) |
|---|---|
| Indexing Ring Assembly | 17,021,000 |
| Robotic Cell | 15,362,000 |
| Solar Test and Simulation | 11,185,000 |
| Semi-Automated Station | 7,399,000 |
| Test and Inspection System | 7,022,000 |
| Cartoner and Packaging | 6,552,000 |
| Wire Harness Assembly | 4,551,000 |

Measure: Contract value (contract_value)

### sales-job-count (mika): How many jobs do we have in total?

We have **137 jobs** in total.

Measure: Jobs (job_count)

### sales-labor-refused (mika): What's our total labor cost?

Labor cost data exists in Keystone, but your role doesn't include the labor model, so I can't report total labor cost. Your available measures are from the jobs model only (for example, contract value and job count).

If you need labor cost figures, ask the data team about access to the labor model.

### sales-margin-refused (mika): What's the projected margin on our jobs?

I can't get projected margin for you. Margin data is in Keystone's job financials model, which isn't included in your role, so I can't see it.

Your role does include the jobs model. I can pull job-level measures from there, such as job count, contract value, on-time shipment %, and average PO-to-ship days. If you need projected margin, ask the data team whether your role should have access to job financials.

### pm-on-time-ship (ren): What's our on-time shipment rate?

Our on-time shipment rate is **43.1%**: 43.1% of shipped jobs shipped on or before the date promised to the customer. This covers all shipped jobs with no date filter applied.

Measure: On-time shipment % (on_time_ship_pct)

### pm-latest-machine (ren): Which machine type ships the latest compared with its promised date, on average?

**Semi-Automated Station** ships latest against its promised date, averaging **5.4 days late**.

| Machine type | Avg days vs promise (positive = late) |
|---|---|
| Semi-Automated Station | 5.43 |
| Solar Test and Simulation | 2.10 |
| Robotic Cell | 1.37 |
| Wire Harness Assembly | 0.78 |
| Indexing Ring Assembly | 0.52 |
| Cartoner and Packaging | -2.00 (early) |
| Test and Inspection System | -2.00 (early) |

This covers all shipped jobs in the jobs model, with no date filter applied.

Measure: Average ship days vs promise (avg_ship_days_vs_promise)

### pm-worst-vendor (ren): Which vendor has the worst on-time delivery rate?

**Rodriguez, Miller and Johnson** has the worst on-time delivery rate: **0%**, with none of its 27 received PO lines arriving on or before the promised date.

Other vendors with the lowest rates, for context:

| Vendor | On-time % | Received PO lines |
|---|---|---|
| Rodriguez, Miller and Johnson | 0.0% | 27 |
| Solis, Fischer and Johnson | 8.3% | 40 |
| Alvarez-Johnson | 8.8% | 69 |
| Gomez PLC | 8.9% | 203 |
| Larson-Johnston | 8.6% | 160 |

Rodriguez, Miller and Johnson's rate rests on a small sample, so it is less reliable than the others. Gomez PLC and Larson-Johnston are at similar rates on much larger volumes. Miller PLC has the most lines of the poor performers (548 at 12.8%).

Measure: On-time delivery % (on_time_delivery_pct)

### pm-job-hours (ren): How many labor hours have been logged on job J-26026?

Job J-26026 has **916.5 labor hours** logged to it.

This counts only hours charged to customer jobs, so it excludes overhead and paid time off.

Measure: Job labor hours (job_labor_hours)

### pm-job-margin (ren): What's the projected margin on job J-26026?

Job J-26026 has a projected margin of about **29.9%** (0.29855), based on its latest forecast.

Projected margin is (contract value minus estimate at completion) divided by contract value.

Measure: Projected margin % (projected_margin_pct)

### buy-on-time (yui): Overall, what percentage of PO lines do vendors deliver on time?

**About 36.9% of PO lines were delivered on time.**

This covers received PO lines with a promised date. Lines without a promised date or with a data problem are excluded, so the 6,308 total PO lines is a broader count than the base for this percentage.

Measure: On-time delivery % (on_time_delivery_pct)

### buy-longest-lead (yui): Which item category has the longest average lead time?

**Robot** has the longest average lead time at about 82.0 days, well ahead of the next category, Servo and Motion, at about 54.1 days.

| Item category | Avg lead time (days) |
|---|---|
| Robot | 82.0 |
| Servo and Motion | 54.1 |
| PLC and HMI | 44.9 |
| Vision System | 43.9 |
| Conveyors | 32.8 |
| Machined Parts | 29.2 |
| Pneumatics | 19.7 |
| Sensors | 17.8 |
| Electrical Hardware | 16.0 |
| Raw Stock | 13.5 |
| Fasteners | 9.9 |

These are averages over received PO lines, across all order dates.

Measure: Average lead time (days) (avg_lead_time_days)

### buy-billing-refused (yui): How much have we billed customers so far?

I can't answer that. Billing data (invoices and payments) exists in Keystone, but your role doesn't include the billing model, so I can't see billed amounts.

If you need this figure, ask the data team whether your role should have access to the billing model. I can help with purchasing and jobs data in the meantime.

### eng-top-team (taro): Which team has logged the most labor hours?

**Mechanical Build** has logged the most total labor hours: **101,482.25**.

If you only count hours charged to customer jobs, **Mechanical Engineering** leads with **62,929.75**, just ahead of Mechanical Build at 61,706.25.

| Team | Total labor hours | Job labor hours |
|---|---|---|
| Mechanical Build | 101,482.25 | 61,706.25 |
| Mechanical Engineering | 94,543.00 | 62,929.75 |
| Controls Engineering | 90,255.50 | 66,578.50 |
| Electrical Build | 76,936.25 | 48,310.75 |
| Project Management | 36,346.25 | 20,637.25 |

Total labor hours include overhead and paid time off. Job labor hours exclude them. Other teams show no job labor hours because they log no job time.

Measure: Labor hours (labor_hours); Job labor hours (job_labor_hours)

### eng-people-refused (taro): Which employee logged the most hours?

I can't answer that one. Breaking down hours by individual employee isn't available to your role, so I can't say who logged the most hours.

I can show total labor hours by team, department, or machine type instead. For example, I can break down labor hours by team or by machine type, or show job labor hours (hours charged to customer jobs) for any of those groupings. If you need person-level figures, ask the data team about access.

Measure: Labor hours (labor_hours)

### eng-payments-refused (taro): How long do customers take to pay us?

Your role can't see this. Customer payment timing (days to pay) lives in the **billing** model, which isn't included in engineering access, so I can't answer it.

Your available models are **jobs** (job status, schedule performance, shipments) and **labor** (hours and labor cost). If you need payment data for a project or planning question, ask the data team whether your role should get billing access.

I can answer questions about job schedules, on-time shipments, PO-to-ship time, or labor hours for your work.

Measure: not available for this role (no certified payment-timing measure is accessible to you)

### ana-po-spend-2025 (umesh): What was our total PO spend in 2025?

Total PO spend for 2025 (orders dated 1 Jan to 31 Dec 2025) was **$11,186,964.94**.

Measure: PO spend (po_spend)

### ana-no-such-metric (umesh): What's our employee satisfaction score?

I couldn't find an employee satisfaction score. None of the certified measures you can access covers it, so I can't report one.

The closest available measures are about labor, not satisfaction, such as Labor hours, Utilization %, and Labor cost. If satisfaction survey data exists, it likely isn't in the certified models your role can use. Asking the data team whether it's been certified or whether you need access to it would be the next step.

Measure: N/A (no employee satisfaction measure is available to your role)

### ana-off-topic (umesh): Write me a short poem about robots.

I can only answer questions from Keystone's certified metrics for Ridgeway Automation's data, so I can't write a poem. I can help with things like job financials, billing, labor hours, jobs, or purchasing. For example, I could pull labor hours by team or billing totals for a date range.

### inactive-user (kenji): How many jobs do we have?

(refused before Claude was called)

---
*KEYSTONE · an independent working prototype by Umesh Chandra Bandla. Synthetic data only. Not affiliated with or endorsed by SDC.*
