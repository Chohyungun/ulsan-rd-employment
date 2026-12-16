# R&D spending and next-year employment

The panel tracks spending from year *t* − 1 to *t* and employment from the end of *t*
to the end of *t* + 1. Each observation belongs to one firm. The regressions measure
within-firm associations after adjusting for industry-specific annual shocks and
prior sales. Changes in expected demand could affect both spending and staffing.

## Input

Supply one row per `unit` and four-digit `year`. Prepare the lag and lead values
before calling `analyze_panel`. A gap in observation years cannot stand in for a
one-year interval.

| Column | Definition |
| --- | --- |
| `unit`, `year`, `industry` | Stable firm key, spending year and industry classification |
| `rd_prior`, `rd_current` | Annual R&D in millions of KRW, in years *t* − 1 and *t* |
| `sales_prior` | Annual sales in *t* − 1, in levels |
| `employees`, `employees_next` | Survey headcounts at the two year-ends |
| `pension`, `pension_next` | Optional pair of year-end pension enrollment counts |
| `rd_prior_alternate` | Second report of the same prior year's spending, used by `compare_reports` |

The estimator excludes rows missing either R&D amount or a positive sales or
survey headcount value. Zero R&D is valid. Negative or infinite measurements,
missing keys and repeated firm-years raise an error. For the pension regressions,
both enrollment counts must also be positive. Leave both fields empty for records
that fail the linkage criteria. The estimator cannot infer coverage from two
year-end counts alone.

## Models

`analyze_panel(data)` returns estimates, standard errors, two-sided 95% intervals,
firm counts and observation counts. The prefix `survey_` or `pension_` identifies
the employment measure. Each row uses a separate regression.

| Suffix | R&D exposure | Employment outcome |
| --- | --- | --- |
| `continuous` | Change in log(1 + spending) | Change in log headcount |
| `binary` | Spending strictly increased | Change in log headcount |
| `probability` | Spending strictly increased | Headcount strictly increased |

Multiplying the continuous coefficient by 100 gives the change in employment
growth in log points per unit increase in the change in log(1 + spending).
For the binary specification, the scaled coefficient is the gap in log points
between years with and without a spending increase. In the linear probability
model, the scaled coefficient gives the difference in percentage points.

Each regression removes firm indicators, industry-by-year indicators and log
prior sales from the exposure and outcome. The slope is the cross-product of
these residuals divided by the residual exposure sum of squares. Standard errors
use the sum of squared firm-level scores, with each score summed across years
before squaring.

## Samples and inference

The broad survey sample includes 671 observations from 170 firms. It retains the
study's original R&D coding, including blanks classified as zero during survey
preparation. The estimator itself never fills a missing amount.

The two pension models in [the regression table](../results/panel.csv) use the
same 244 observations from 82 firms. This sample requires timely survey responses,
consistent staffing totals, an unambiguous workplace link and 25 consecutive
months of pension records. Differences between the survey and pension estimates
reflect changes in sample composition as well as the definition of employment.

For *N* observations, *G* firms and *C* observed industry-year cells, the study
counts *d* = *N* − *G* − *C* − 1 residual degrees of freedom. The following
settings reproduce the two reported intervals for `pension_binary` on the
244 observations. The point estimate is 0.041114 in both cases.

| `inference` | Variance multiplier | t degrees of freedom | 95% interval |
| --- | --- | --- | --- |
| `"panel"` (default) | N / d | d = 149 | [−0.051549, 0.133776] |
| `"cluster_t"` | G / (G − 1) × (N − 1) / d | G − 1 = 81 | [−0.052571, 0.134799] |

## Repeated reports

`compare_reports(data)` uses only the firm-year key and the three R&D fields.
For this comparison, restrict the inputs to directly reported numeric amounts.
The primary lag comes from the earliest eligible report. The alternative lag
comes from the same survey response as the current amount. The comparison holds
the current amount fixed, excludes missing amounts and counts ties as no increase.

The two off-diagonal cells count firm-years whose classification changes.
Firms can appear in multiple cells across years, so summing cell-level firm
counts would overcount distinct firms.
