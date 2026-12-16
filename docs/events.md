# Employment growth around first support

The study compares annual changes in pension enrollment for recipients and
other corporations in Ulsan. The gap was already positive before the first
recorded award in both programs. A change in the gap can reflect selection,
differences in earlier growth or changes in which firms remain observable.

## Building the comparison groups

Provide two tables to `build_event_stack(panel, membership)`. Keep firm-level
records outside the repository and use the same anonymous key in both tables.

| Table | Unique key | Other columns |
| --- | --- | --- |
| `panel` | `unit`, `year` | `employment`, year-end enrollment |
| `membership` | `unit`, `program` | `cohort`, `industry`, `start_year` |

Use four-digit years. The study uses December enrollment through 2025, with
November as a fallback. The industry is the two-digit pension industry code.
Keep uncoded industries in a distinct category such as `unknown`. The pension
registration year provides `start_year` as a proxy for firm age.

Define program eligibility before building the stack. Enter the first award
year in `cohort` for recipients. Leave it missing only for eligible controls.
Omit all other firms from the program roster. The study uses first awards from
2018 through 2024 and defines the two rosters separately.

- **National R&D projects** (`national`). Link lead organizations to local
  corporate workplaces by normalized name. Count the earliest linked project.
  A name can match multiple firms. Exclude all candidate matches and all firms
  with regional support records from the control pool.
- **Regional digital support** (`regional`). Retain recipients with a qualifying
  regional award, a high-confidence workplace link and positive counts in the
  three years before first support. Exclude firms with any regional agency
  record from the control pool. National project recipients can be regional
  controls, so the two comparisons can overlap.

For each outcome year *t*, the builder requires positive counts in *t* − 3
through *t* − 1. It selects industry and cohort cells that have an eligible
recipient and adds controls in the same industry and calendar year. Only then
does it require positive enrollment in *t*. A cell may therefore lose its last
observed recipient. Zero or missing counts interrupt the four-year sequence.
The procedure never treats a missing count as a closure.

## Stacked input

Pass the output of the builder or an equivalent table to `analyze_events(data)`.
The command `ulsan-rd fit events STACK.csv` reads this same stacked format.
Each row is unique by program, unit, cohort and event time. A recipient has
one cohort per program. A control can appear in multiple cohorts.

| Column | Definition |
| --- | --- |
| `unit` | Stable firm key across all cohorts and years |
| `program` | Program roster, estimated separately |
| `cohort` | First award year *g* of the comparison group |
| `industry` | Industry code used to construct the comparison cell |
| `event_time` | Outcome year *t* minus *g*, from −3 to +2 |
| `treated` | 1 for recipients throughout the window, 0 for controls |
| `log_growth` | Natural log of enrollment in *t* minus its log in *t* − 1 |
| `log_size` | Natural log of enrollment in *t* − 1 |
| `age` | *t* − 1 minus the registration year |

## Annual estimates and contrasts

The first returned table gives the adjusted growth gap at each event time.
The model includes an intercept for each industry × cohort × event time cell,
and separate slopes for lagged size and age at each event time. All estimates
are in natural log units. Multiply by 100 to report log points.

The second table compares the annual gaps. Write *b(k)* for the gap at event
time *k*, *m* for the mean of the three pre-award gaps, and *s* for
[*b(−1)* − *b(−3)*] / 2. The `pre` window with baseline `none` gives *m*.
The `award` window uses *b(0)*. The `post` window averages *b(0)*, *b(1)*
and *b(2)*, weighting the three years equally.

| Baseline | Subtract from award | Subtract from post |
| --- | --- | --- |
| `pre_mean` | *m* | *m* |
| `previous` | *b(−1)* | *b(−1)* |
| `trend` | *m* + 2*s* | *m* + 3*s* |

For annual intervals, the estimator sums each firm's regression scores across
cohorts. For contrasts it also keeps the covariance across years. Each covariance
matrix uses the correction *G* / (*G* − 1) × (*N* − 1) / (*N* − *K*), where *G*
counts distinct firms, *N* counts rows, and *K* includes cell intercepts and
independent slopes. Annual estimates use annual counts. Contrasts use all six
years together. Intervals are 95% normal intervals and p-values are two-sided.

## Sample composition

The `available` sample uses eligible observations at each event time. The
`fixed` check retains recipients observed in all four years from −3 through 0
and keeps controls in cells containing those recipients. Follow-up can still
vary at +1 and +2. The estimator requires all six gaps to be identifiable.
It raises an error for an incomplete main analysis and warns when it must
omit a fixed-sample check.

| Program | Recipients at −3, −2, −1, 0, +1, +2 | Controls at 0 | Fixed recipients at 0 |
| --- | --- | ---: | ---: |
| National | 89, 129, 156, 202, 219, 226 | 6,087 | 81 |
| Regional | 50, 63, 92, 106, 101, 94 | 5,723 | 50 |

`n_treated` and `n_controls` count distinct firms. A control can contribute
more than one row to `n_obs`. The published [annual estimates](../results/events.csv)
and [award contrasts](../results/contrasts.csv) use the available sample.
Set `ULSAN_RD_EVENTS_CSV` to a local stacked input and run
`pytest tests/test_events.py` to check both samples against the study estimates.
