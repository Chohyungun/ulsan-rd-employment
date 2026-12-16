# Gross entries and changes in pension enrollment

A pension entry is a registration event. A program report counts hires attributed to the
program. Year-end enrollment covers the whole linked firm. The three measures answer
different questions and can move in different directions.

## Annual panel

Use one row per `unit, year, group`. The year is the year in which employment is measured.
Use stable, anonymous firm keys. Keep the linked panel outside the repository.

| Column | Definition |
| --- | --- |
| unit | Linked firm |
| year | Four-digit outcome year |
| group | expansion, nonexpansion, regional or reported |
| opening, closing | Prior and current year-end enrollment |
| acquisitions | Pension entries from January through December |
| losses | Exits from the previous December through November |
| reported_hires | Program hires, required only for reported rows |

All counts are nonnegative integers. Net change is closing minus opening. The
number of records where this differs from acquisitions minus losses is reported as
`n_discrepant`. For the 102 regional firms, two records did not reconcile.
Observed enrollment rose by 43 while entries exceeded exits by 41.

## Constructing the panel

1. Link each workplace to one unit before aggregation. Pass unit, year, month (1–12),
   members, acquisitions and losses to `annualize_flows`. Include workplace when a unit
   has multiple sites. The function sums them within a month. A December exit affects
   the January count, so the two flow windows differ by a month.
2. The default requires 12 observed months and both December counts. For the survey
   groups, require complete records in the spending year and the following year.
   Label the latter expansion if spending rose and nonexpansion otherwise.
   For regional recipients, require complete records in both the year before first
   support and the first support year. Use the latter for the comparison.
3. For reports, pass unit, year, program and reported_hires to `aggregate_reports`.
   The study excluded missing counts and values outside 0–200 after finding dates
   in count fields. Multiple sources for one program contribute their maximum.
   Unresolved program labels share one bucket per firm-year. Sum across programs.
4. Join those totals to `annualize_flows(monthly, complete_only=False)` on unit and year.
   Retain records with both endpoints. The extended panel uses November if December
   is unavailable. Of 74 firm-years with positive reports, one used November for
   opening enrollment. All 74 closing counts came from December. Inspect
   opening_month, closing_month, months and loss_months before interpreting partial years.

## Denominators

The investment table counts all 244 intervals before conditioning on entries.
The two groups contain 92 and 152 observations. Of those, 37 and 51 respectively
show growth. `growth_gap` subtracts the latter rate from the former and takes
the 2.5th and 97.5th percentiles of 9,999 draws. Each draw resamples firms with
replacement and keeps their full histories together across both groups.

`analyze_flows` counts rows with positive pension entries for the first three groups.
The last group requires positive reported hires regardless of pension entries.
The no-growth share includes unchanged and declining enrollment.

| Figure 2 group | Firm-years | Increased | Unchanged | Decreased |
| --- | ---: | ---: | ---: | ---: |
| Expansion | 82 | 37 | 15 | 30 |
| Nonexpansion | 125 | 51 | 31 | 43 |
| Regional | 94 | 46 | 15 | 33 |
| Reported | 74 | 42 | 10 | 22 |

`flow_totals` selects the three rows of Table 3 separately. The 45 expansion
observations without growth had 209 entries and a net decline of 73. The regional
row includes all 102 firms, including eight with no entries. The 74 positive reports
totaled 353 hires and a net increase of 253. The groups can overlap.

`reported_rank_check` uses all 74 positive reports. Spearman’s correlation with
net change was 0.115 (two-sided p = 0.33). The test is descriptive and treats
firm-years as independent, although 57 firms contributed the 74 observations.
Rounding one quarter of the sample to the nearest even integer at a half gives 18.
Keep ties at the cutoff. Eight observations were common to both top sets.

Set `ULSAN_RD_FLOWS_CSV` to a local annual panel and run `pytest tests/test_flows.py`
to check the published aggregates. Without that variable, the replication checks skip.
