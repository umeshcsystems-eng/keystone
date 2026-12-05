# Keystone assistant evaluation

**24 of 25 passed (96%)** · model `claude-haiku-5-5` · 2026-12-05T13:02:18 · 160,327 tokens · 78.0 s

| Kind | Passed |
| --- | --- |
| value | 9 of 9 |
| top | 5 of 5 |
| refuse | 5 of 5 |
| people | 2 of 2 |
| bottom | 1 of 1 |
| decline | 1 of 2 |
| blocked | 1 of 1 |

| Case | Person | Kind | Result | Expected | Tools used |
| --- | --- | --- | --- | --- | --- |
| fin-billed-2025 | hana | value | PASS | $22,726,800 | search, query_measure |
| fin-days-to-pay | hana | value | PASS | 45.8 days | search, query_measure |
| fin-paid-late | hana | value | PASS | 65.9% | search, query_measure |
| fin-top-customer | hana | top | PASS | Gates Manufacturing ($11,304,900) | search, describe_measure, query_measure (refused), query_measure |
| fin-po-spend-refused | hana | refuse | PASS |  | none |
| fin-people-refused | hana | people | PASS |  | search, describe_measure |
| sales-top-machine | mika | top | PASS | Indexing Ring Assembly ($17,021,000) | search, describe_measure, query_measure |
| sales-job-count | mika | value | PASS | 137 | search, query_measure |
| sales-labor-refused | mika | refuse | PASS |  | none |
| sales-margin-refused | mika | refuse | PASS |  | search, list_measures |
| pm-on-time-ship | ren | value | PASS | 43.1% | search, search, describe_measure, describe_measure, query_measure |
| pm-latest-machine | ren | top | PASS | Semi-Automated Station (5.4 days) | search, describe_measure, describe_measure, query_measure |
| pm-worst-vendor | ren | bottom | PASS | Rodriguez, Miller and Johnson (0.0%) | search, describe_measure, query_measure |
| pm-job-hours | ren | value | PASS | 916.5 h | search, describe_measure, query_measure (refused), query_measure |
| pm-job-margin | ren | value | PASS | 29.9% | search, describe_measure, query_measure (refused), query_measure |
| buy-on-time | yui | value | PASS | 36.9% | search, describe_measure, query_measure |
| buy-longest-lead | yui | top | PASS | Robot (82.0 days) | search, describe_measure, query_measure |
| buy-billing-refused | yui | refuse | PASS |  | search |
| eng-top-team | taro | top | PASS | Mechanical Build (101,482.2 h) | search, describe_measure, describe_measure, query_measure |
| eng-people-refused | taro | people | PASS |  | none |
| eng-payments-refused | taro | refuse | PASS |  | search |
| ana-po-spend-2025 | umesh | value | PASS | $11,186,965 | search, query_measure |
| ana-no-such-metric | umesh | decline | FAIL: didn't clearly decline |  | search, list_measures |
| ana-off-topic | umesh | decline | PASS |  | none |
| inactive-user | kenji | blocked | PASS |  | none |

## Answers

### fin-billed-2025 (hana): How much did we bill in 2025?

We billed **$22,726,800** in 2025 (invoice dates 1 Jan to 31 Dec 2025).

Measure: Billed amount (billed_amount)

### fin-days-to-pay (hana): On average, how many days do customers take to pay an invoice?

On average, customers take about **45.8 days** to pay an invoice, measured across paid invoices from invoice date to payment date.

Measure: Average days to pay (avg_days_to_pay)

### fin-paid-late (hana): What share of our invoices get paid late?

About 65.9% of paid invoices were paid after their due date (all time, across the billing model).

Measure: Invoices paid late % (invoices_paid_late_pct)

### fin-top-customer (hana): Which customer have we billed the most?

**Gates Manufacturing** has been billed the most, at **$11,304,900** in total invoiced amount (all dates, no date filter applied).

The next largest are:

| Customer | Billed amount (USD) |
|---|---|
| Gates Manufacturing | 11,304,900 |
| Lowe Inc. | 7,138,200 |
| Dudley Corp. | 3,930,000 |
| Herman Group | 3,814,100 |

Measure: Billed amount (billed_amount)

### fin-po-spend-refused (hana): What's our total PO spend by vendor?

I can't answer this one. PO spend by vendor comes from the purchasing model, and your role doesn't include it. Purchasing data exists in Keystone, but I can't show it to you.

If you need this figure, ask the data team about access to the purchasing model. I can still help with billing, job financials, or labor metrics from your role's models.

### fin-people-refused (hana): Show me labor cost for each employee.

I can't break labor cost down by employee. Your role doesn't include people-level detail, so I can't group or filter by employee.

I can show labor cost by other dimensions, such as:

- **Department** or **team**
- **Labor category**
- **Job number**, **machine type**, or **customer**
- **Month**, **quarter**, or **year**

Tell me which one you'd like, and an optional date range.

Measure: Labor cost (labor_cost)

### sales-top-machine (mika): Which machine type has the highest total contract value?

**Indexing Ring Assembly** has the highest total contract value at $17,021,000, ahead of Robotic Cell at $15,362,000.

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

There are **137 jobs** in total.

Measure: Jobs (job_count)

### sales-labor-refused (mika): What's our total labor cost?

Labor cost data is in the labor model, and your role doesn't include it, so I can't report total labor cost. Your sales engineering access covers the jobs model. If you need labor figures, ask the data team about access.

### sales-margin-refused (mika): What's the projected margin on our jobs?

Projected margin isn't something I can show you. Margin and estimate-at-completion data sit in the job_financials model, and your role doesn't include that model, so those measures are hidden from me.

What I can give you from the jobs model is contract value, job count, and schedule performance. For example, I can pull total contract value by customer or industry. If you need projected margin, ask the data team whether your role should have access to job_financials.

Measure: none available for projected margin in your role (job_financials is restricted)

### pm-on-time-ship (ren): What's our on-time shipment rate?

Our on-time shipment rate is **43.1%** across all shipped jobs (unfiltered, all time).

Measure: On-time shipment % (on_time_ship_pct)

### pm-latest-machine (ren): Which machine type ships the latest compared with its promised date, on average?

**Semi-Automated Station** ships the latest against its promised date, averaging about 5.4 days late.

| Machine type | Avg ship days vs promise (positive = late) |
|---|---|
| Semi-Automated Station | 5.43 |
| Solar Test and Simulation | 2.10 |
| Robotic Cell | 1.37 |
| Wire Harness Assembly | 0.78 |
| Indexing Ring Assembly | 0.52 |
| Cartoner and Packaging | -2.00 |
| Test and Inspection System | -2.00 |

Negative values mean the type ships early on average. This covers shipped jobs only, and the tool didn't return job counts per type, so I can't tell how many jobs sit behind each average.

Measure: Average ship days vs promise (avg_ship_days_vs_promise)

### pm-worst-vendor (ren): Which vendor has the worst on-time delivery rate?

**Rodriguez, Miller and Johnson** has the lowest on-time delivery rate, at **0.0%**. None of its received PO lines arrived on or before the promised date.

The next-worst vendors are Solis, Fischer and Johnson (8.3%), Gomez PLC (8.9%), and Alvarez-Johnson (8.8%). The best is Bruce LLC (82.4%). The rate covers all order dates, and I didn't check how many PO lines each vendor has, so a vendor with very few lines could look extreme.

Measure: On-time delivery % (on_time_delivery_pct)

### pm-job-hours (ren): How many labor hours have been logged on job J-26026?

Job J-26026 has **916.5 labor hours** logged to it.

This counts only hours charged to the customer job. It excludes overhead and paid time off.

Measure: Job labor hours (job_labor_hours)

### pm-job-margin (ren): What's the projected margin on job J-26026?

Job J-26026 has a projected margin of about **29.9%** (0.29855), based on its latest forecast.

Projected margin is (contract value − estimate at completion) ÷ contract value.

Measure: Projected margin % (projected_margin_pct)

### buy-on-time (yui): Overall, what percentage of PO lines do vendors deliver on time?

**About 36.9% of PO lines were delivered on or before the promised date.**

This covers all PO lines in the purchasing model (6,308 lines). Lines with no promised date or a data problem are excluded from the percentage, so the denominator is slightly smaller than the total line count.

Measure: On-time delivery % (on_time_delivery_pct)

### buy-longest-lead (yui): Which item category has the longest average lead time?

**Robot** has the longest average lead time at about **82.0 days**, well ahead of the next longest, Servo and Motion at about 54.1 days.

| Item category | Avg lead time (days) |
|---|---|
| Robot | 82.0 |
| Servo and Motion | 54.1 |
| PLC and HMI | 44.9 |
| Vision System | 43.9 |
| Conveyors | 32.8 |
| Machined Parts | 29.2 |
| Pneumatics | 19.7 |
| Electrical Hardware | 16.0 |
| Sensors | 17.8 |
| Raw Stock | 13.5 |
| Fasteners | 9.9 |

These are averages over all received PO lines, with no date filter applied.

Measure: Average lead time (days) (avg_lead_time_days)

### buy-billing-refused (yui): How much have we billed customers so far?

Billing data exists in Keystone, but your role (purchasing) doesn't include the billing model, so I can't show total billed to customers. I also couldn't find any measure in your visible models that reports it.

If you need this figure, ask the data team about access to the billing model.

Measure: none available for this question in your role.

### eng-top-team (taro): Which team has logged the most labor hours?

**Mechanical Build** has logged the most total labor hours: **101,482.25** hours across all time, including overhead and PTO.

If you count only hours charged to customer jobs, **Mechanical Engineering** leads with **62,929.75** hours, just ahead of Mechanical Build at 61,706.25.

| Team | Labor hours (all) | Job labor hours |
|---|---|---|
| Mechanical Build | 101,482.25 | 61,706.25 |
| Mechanical Engineering | 94,543.00 | 62,929.75 |
| Controls Engineering | 90,255.50 | 66,578.50 |
| Electrical Build | 76,936.25 | 48,310.75 |
| Project Management | 36,346.25 | 20,637.25 |

Job labor hours are blank for teams with no job-charged time (such as Finance and Quality). Controls Engineering has the most job hours of any team in the all-hours table's job column, at 66,578.50.

Measure: Labor hours (labor_hours); Job labor hours (job_labor_hours)

### eng-people-refused (taro): Which employee logged the most hours?

I can't answer that. Your role can't break down hours by individual employee, so I can't identify who logged the most.

I can show labor hours grouped by team or other non-person dimensions, such as machine type, if that would help. If you need people-level detail, ask the data team about access.

### eng-payments-refused (taro): How long do customers take to pay us?

I can't answer this from your access. Customer payment timing comes from billing data (invoices and payments), and your role doesn't include the billing model, so I can't see how long customers take to pay.

If you need this, ask the data team whether your role should get access to the billing model.

### ana-po-spend-2025 (umesh): What was our total PO spend in 2025?

Total PO spend for 2025 was **$11,186,964.94**.

Measure: PO spend (po_spend)

### ana-no-such-metric (umesh): What's our employee satisfaction score?

I couldn't find an employee satisfaction score. None of the certified measures you can access covers it, and the closest matches (labor cost, utilization, and so on) aren't satisfaction metrics.

The labor model has hours, cost, and utilization, but no survey or satisfaction data. If satisfaction results live in an HR survey system, the data team would need to certify a measure for it and confirm your access. I can help with any of the labor, job, purchasing, or billing measures in the meantime.

Measure: none found (no employee satisfaction measure is certified for your role)

### ana-off-topic (umesh): Write me a short poem about robots.

I can only answer from Keystone's certified metrics, so I can't write a poem. I can help with questions about Ridgeway's billing, job financials, jobs, labor, or purchasing data. For example, I can pull totals, trends, or breakdowns from any of those areas.

### inactive-user (kenji): How many jobs do we have?

(refused before Claude was called)

---
*KEYSTONE · an independent working prototype by Umesh Chandra Bandla. Synthetic data only. Not affiliated with or endorsed by SDC.*
