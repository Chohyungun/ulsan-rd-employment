# Sensitivity to measurement choices

These comparisons hold the firm-years fixed while changing how an increase is
defined. All three functions return aggregate counts.

## Changing the source

`compare_sources(data)` and `source_transitions(data)` accept the [panel](panel.md)
columns `unit`, `year`, `rd_prior`, `rd_prior_alternate`, `rd_current`, `employees`,
`employees_next`, `pension` and `pension_next`. Use comparable survey responses and
linked pension records. Both functions require all three spending amounts and
four positive year-end headcounts on the same row.

A joint increase requires both spending and employment to rise. Crossing the
primary and alternate lag reports with survey and pension employment gives four
rules. Both functions accept the same keyword arguments.

- `rd_threshold` defaults to zero. Current spending must strictly exceed the lag
  multiplied by one plus the threshold. A threshold of 0.05 requires more than
  five percent growth. Any positive amount qualifies when the lag is zero.
- `min_jobs` defaults to one. The headcount change must reach this integer.

`compare_sources` reports the four marginal counts and the four joint counts.
`always` counts observations meeting all four joint rules and `ever` counts those
meeting at least one. Their difference, `changed`, equals the sum of `rd_only`,
`employment_only` and `both_sources`. A revision to spending can leave the joint
result unchanged when neither employment source shows an increase.

`source_transitions` compares the two spending classifications, the two employment
classifications and each of the six pairs of joint rules. Each row partitions
the sample into `both`, `left_only`, `right_only` and `neither`. The sum of the two
one-sided counts gives the number of switches. Subtracting `left_only` from
`right_only` gives the net change in the number classified as increases.

## Changing the time window

`compare_windows(data, monthly)` uses `unit`, `year`, `rd_prior` and `rd_current`
from the annual panel. The monthly table contains one enrollment count
(`members`) per `unit`, calendar `year` and `month` (1 through 12). Combine
workplaces before calling the function. The comparison retains complete
calendar years *t* and *t* + 1 with positive December counts.

The left rule always compares the two Decembers. The right rule varies by
`window`. All comparisons are strict unless a minimum is specified.

| Window | Right rule |
| --- | --- |
| `annual_mean` | The sum of the twelve monthly counts increases |
| `annual_mean_one` | The annual mean increases by at least one person |
| `mean_vs_december` | The following year's mean exceeds December of year *t* |
| `month_MM` | The same calendar month has a higher count a year later |
| `month_MM_vs_december` | The later month's count exceeds December of year *t* |
| `any_month`, `majority`, `all_months` | At least one, seven or twelve matched months show growth |
| `majority_vs_december` | At least seven later months exceed the initial December |
| `within_MM_NN` | Month NN exceeds month MM within the following year |

The groups are the full sample, spending increases and all other spending
changes. A firm can contribute different years to both spending groups.
December versus December serves as a check. For `month_12` the switch count
must be zero.
