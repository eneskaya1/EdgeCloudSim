# Deadline-Aware Three-Tier Task Offloading (CMPE583 Assignment)

## Engineering Problem

Mobile applications with very different latency tolerances (augmented reality,
health monitoring, infotainment) share the same edge infrastructure. Each task can
be executed on the **local edge server** (via WLAN), on a **remote edge server**
(via WLAN + MAN), or on the **cloud** (via WAN). Simple threshold-based orchestrators
(e.g. "edge busy -> go to cloud") ignore task deadlines and the actual network and
queueing conditions, so tasks miss their deadlines even when another tier could
have served them in time.

## Scenario

This application is derived from `tutorial3` (multi-tier workload orchestration)
and extends it with per-application deadlines.

### Application Deadlines

Deadlines are set with the optional `max_delay_requirement` element (seconds) in
`scripts/deadline_app/config/applications.xml`. A task meets its deadline if its
service time (submission until the result reaches the mobile device) is not larger
than the deadline. Rejected, failed and unfinished tasks count as deadline misses.

| Application | Task length | Upload / download | Deadline | Rationale |
| --- | --- | --- | --- | --- |
| `AUGMENTED_REALITY` | 15000 MI (1.5 s on an edge VM) | 1500 / 50 KB | 2.5 s | Compute-heavy; tight relative to its execution time. Cloud VMs help when the WAN is not congested. |
| `HEALTH_APP` | 3000 MI (0.3 s on an edge VM) | 50 / 1250 KB | 1.0 s | Large result; downloading it over the WAN usually breaks the deadline, so it should stay at the edge. |
| `INFOTAINMENT_APP` | 9000 MI (0.9 s on an edge VM) | 250 / 1000 KB | 3.0 s | Delay-tolerant; can be served by any tier. |

The values were calibrated with the baseline policies (10 min simulation, seed 1):
under light load (200 devices) they meet about 81-86% of deadlines; under heavy
load (2000 devices) only about 21-33%.

### Additional Statistics

`DeadlineStatsLogger` follows every task (warm-up tasks excluded) and writes
`SIMRESULT_<scenario>_<policy>_<N>DEVICES_DEADLINE.log` next to the standard
EdgeCloudSim result files. It holds one semicolon-separated row per application plus
an `ALL_APPS` row (the first line is a `#` header):

| Column group | Meaning |
| --- | --- |
| `total` | Tasks submitted after the warm-up period |
| `offloaded_local_edge / remote_edge / cloud` | Tier the task was sent to (remote edge = reached via MAN) |
| `rejected` | Rejected before offloading (no VM capacity / no bandwidth) |
| `failed` | Failed after offloading (WLAN/MAN/WAN bandwidth or mobility) |
| `completed`, `on_time`, `late`, `unfinished` | Final outcome (unfinished = still running at the end of the simulation) |
| `on_time_pct`, `deadline_miss_pct` | `on_time / total` and its complement |
| `avg_service_time_s`, `p95_service_time_s`, `avg_lateness_s` | Over completed tasks; lateness only over late tasks |
| `on_time_*`, `completed_*` | On-time and completed counts per tier |
| `estimated`, `est_mean_error_s`, `est_mean_abs_error_s` | ECT only: completed tasks with an estimate and the mean (absolute) estimation error |

A short summary line (`deadline: on-time ... | tiers L/R/C ...`) is also printed
to the console after each run.

Note: compared with the core logger, the totals differ slightly by design. The core
logger leaves out tasks still running when the simulation ends, and it counts tasks
rejected during warm-up, because rejected tasks never set the warm-up flag.

## Orchestration Policies

| Policy | Description |
| --- | --- |
| `RANDOM` | 50/50 random choice between edge and cloud (baseline). |
| `UTILIZATION_BASED` | Cloud if average edge utilization > 75%, otherwise edge. |
| `NETWORK_BASED` | Cloud if estimated WAN bandwidth > 5 Mbps, otherwise edge. |
| `ECT` *(proposed)* | Deadline-aware Estimated Completion Time; see below. |

The competitors pick a VM with the least-loaded rule (largest free CPU %) among
all edge VMs or all cloud VMs. Because there are 14 edge servers, the chosen edge
VM is usually on a *remote* server, reached via the MAN.

### Proposed Policy: Deadline-Aware Estimated Completion Time (ECT)

Implemented in `DeadlineEdgeOrchestrator`. For each new task and **every VM** that
can host it (same CPU-capacity admission rule as the competitors), ECT estimates
the end-to-end service time:

```
ECT = upload delay + execution time + download delay
  local edge : WLAN up                   + exec + WLAN down
  remote edge: WLAN up + MAN up          + exec + MAN down + WLAN down
  cloud      : WAN up                    + exec + WAN down
```

* **Network delays** come from the current state of the network model (number of
  active WLAN/WAN users per access point, M/M/1 model of the MAN). The MAN is
  probed with side-effect-free `estimateMan*Delay()` methods, so ECT's estimates
  do not change the MAN model's statistics.
* **Execution time** replays CloudSim's time-shared scheduler: with `k` running
  single-core tasks on a VM with `P` cores of `m` MIPS, each task runs at
  `m * min(1, P/k)`. ECT does this for the tasks already running on the VM (their
  remaining length), the tasks still uploading to it (tracked by ECT itself) and
  the new task, until the new task finishes.
* **Decision:** a candidate is *safely on time* if `ECT <= 0.8 * deadline`
  (`SAFETY_MARGIN`). Among those, ECT picks the **cheapest tier** (local edge, then
  remote edge, then cloud), which saves MAN and WAN bandwidth for other tasks. Within
  a tier it picks the smallest ECT. If no candidate is safely on time, it
  picks the candidate with the smallest ECT.
* **Online feedback correction:** when a task's result arrives, ECT compares the
  actual service time with its estimate and keeps an exponentially weighted moving
  average (weight 0.02) of the error per tier. This learned bias is added to all
  later estimates for that tier. It covers effects the model does not see, e.g.
  tasks that arrive later and slow down the running ones.
* **Admission control:** if even the best corrected estimate misses the deadline,
  the task is dropped at once instead of being offloaded. A task that would be late
  anyway only adds load and makes other tasks late too. Dropped tasks count as
  deadline misses.

Assumption: like most offloading studies, ECT knows the length (MI) and data sizes
of the task when it is created (e.g. from application profiling). The competitors
do not use this information.

The estimate of every ECT task is logged, and the `estimated`, `est_mean_error_s`
and `est_mean_abs_error_s` columns of the `_DEADLINE.log` file report the estimator's
accuracy (actual minus estimated service time).

## Running

Configuration files live in `scripts/deadline_app/config`. Compile with JDK 21+ and run:

```
java -cp "bin;lib/*" edu.boun.edgecloudsim.applications.deadline_app.MainApp \
    scripts/deadline_app/config/default_config.properties \
    scripts/deadline_app/config/edge_devices.xml \
    scripts/deadline_app/config/applications.xml \
    <output_folder> <iteration>
```

(Use `:` instead of `;` as the classpath separator on Linux/macOS.)
Add `-Dedgecloudsim.seed=<n>` for reproducible runs.

### Running Experiments (all platforms)

`scripts/deadline_app/run_experiments.py` runs every (iteration, policy, number of
devices) combination in its own JVM and spreads the jobs over the CPU cores. Within an
iteration every policy gets the same seed (`1000 + iteration`), so all policies are
compared on the same workload. Finished jobs are skipped when the command is repeated.

The final experiments (20 min simulation, 2 min warm-up, 10 iterations) were run with:

```
# main comparison: proposed ECT vs. the competitors
python scripts/deadline_app/run_experiments.py --name final --sim-time 20 --warmup 2 \
    --devices 200 500 800 1100 1400 1700 2000 --iterations 10 --parallel 7 \
    --policies ECT NETWORK_BASED UTILIZATION_BASED RANDOM

# ablation: ECT without feedback, without both mechanisms, without task-size knowledge
python scripts/deadline_app/run_experiments.py --name final --sim-time 20 --warmup 2 \
    --devices 800 1400 2000 --iterations 10 --parallel 7 \
    --policies ECT_NO_FB ECT_BASIC ECT_AVG

python scripts/deadline_app/python/summarize.py scripts/deadline_app/output/final \
    --csv scripts/deadline_app/results/final_summary.csv
```

`--tag` and `--java-opt` let you run variants side by side, e.g.
`--tag m0.6 --java-opt=-Dect.margin=0.6`. `summarize.py` prints the mean and 95%
confidence interval over iterations of the on-time rate, failure rate, service time
and tier shares (`--app` selects a single application).

### ECT Variants (ablation)

Each variant removes one ingredient of the proposed `ECT`:

| Policy | Difference from `ECT` |
| --- | --- |
| `ECT_BASIC` | Neither feedback correction nor admission control (estimate-based selection only). |
| `ECT_NO_FB` | No feedback correction (admission control only). |
| `ECT_NO_AC` | No admission control (feedback correction only). |
| `ECT_GREEDY` | Ignores the tier preference: always picks the candidate with the smallest ECT. |
| `ECT_AVG` | Does not know the task's actual length / data sizes; uses the application's average values. |

The safety margin (default 0.8) can be changed with `-Dect.margin=<value>`.
Tasks dropped by admission control are counted in the `dropped` column of the
`_DEADLINE.log` file, and as misses in `on_time_pct`. The core SimLogger records them
as VM-capacity rejections.

### Tuning Results

Short runs (5 min simulation, 1 min warm-up, 2 iterations, seeds 1001-1002); full
table in `scripts/deadline_app/results/tuning_summary.txt`. The tuning was done before
the final naming: there, `ECT` is today's `ECT_BASIC`, `ECT_AC` is `ECT_NO_FB`,
`ECT_FB` is `ECT_NO_AC`, `ECT_FB_AC` is today's `ECT`, and `ECT_GREEDY` / `ECT_AVG`
were built on `ECT_BASIC`. The table below uses the final names. On-time rate, ALL_APPS:

| Policy | 400 devices | 1200 devices | 2000 devices |
| --- | --- | --- | --- |
| NETWORK_BASED | 78.1% | 68.9% | 40.9% |
| UTILIZATION_BASED | 80.3% | 44.0% | 21.7% |
| RANDOM | 83.8% | 54.7% | 33.9% |
| ECT_BASIC (margin 0.6 / 0.8 / 1.0) | 97.8 / 97.9 / 98.0% | 95.2 / 95.9 / 94.2% | 53.5 / 54.5 / 51.2% |
| ECT_BASIC, greedy | 97.4% | 92.8% | 52.9% |
| ECT_BASIC, average task profile | 84.3% | 72.4% | 16.8% |
| ECT_NO_AC | 97.9% | 95.8% | 49.3% |
| ECT_NO_FB | 98.0% | 96.4% | 88.5% (5.2% dropped) |
| **ECT** | **98.0%** | **96.4%** | **91.0%** (5.7% dropped) |

Observations:
* The safety margin hardly matters (0.8 kept). Preferring the cheapest tier helps a
  little over pure greedy at medium load and uses much less cloud/MAN bandwidth.
* Knowing the actual task size is essential: `ECT_AVG` is worse than the competitors
  under high load.
* Under overload, `ECT_BASIC`'s estimates become optimistic (+1.2 s), because tasks
  arriving later slow down running ones. Admission control prevents this overload
  collapse: by dropping about 5% of hopeless tasks it keeps the estimation error at
  0.13 s and raises the on-time rate from 54% to 91%. Both mechanisms were therefore
  added to the proposed `ECT`. Feedback correction alone does
  not help, but it adds a little on top of admission control.

## Final Results

20 min simulation, 2 min warm-up, 10 iterations (seeds 1001-1010, identical
workloads for all policies). Mean over iterations; the 95% confidence intervals
are below +/-0.3 points for ECT and below +/-2.5 points for the competitors. Full
tables (all metrics, per application) are in `scripts/deadline_app/results/final_summary.txt`
and `final_summary.csv`.

On-time rate, ALL_APPS:

| Devices | ECT | NETWORK_BASED | RANDOM | UTILIZATION_BASED |
| --- | --- | --- | --- | --- |
| 200 | **98.5%** | 83.1% | 86.9% | 83.0% |
| 500 | **98.0%** | 76.0% | 79.1% | 78.9% |
| 800 | **97.4%** | 73.4% | 62.8% | 72.4% |
| 1100 | **96.5%** | 71.4% | 54.7% | 54.0% |
| 1400 | **95.2%** | 68.0% | 50.0% | 32.0% |
| 1700 | **93.1%** | 59.5% | 44.5% | 27.2% |
| 2000 | **90.6%** | 43.3% | 37.5% | 22.8% |

At 2000 devices, per application: AR 88.5% (best competitor 40.0%), Health 93.7%
(41.9%), Infotainment 95.5% (57.2%).

* ECT keeps the average service time at 0.76-1.06 s (p95 below 2.5 s); the
  competitors reach 1.2-7.3 s on average (p95 up to 24 s).
* ECT serves about 80% of the tasks on the local edge server and uses the MAN for
  only 0-7%; the competitors send most edge tasks over the MAN to a remote server.
* The mean absolute estimation error of ECT is 0.01-0.16 s.
* Trade-off: admission control drops 1-6% of the tasks (counted as misses). ECT's
  failure rate (1.4-6.3%) is therefore higher than NETWORK_BASED's (0.6-2.8%), but
  far below RANDOM (up to 36%) and UTILIZATION_BASED (up to 25%).

### Ablation

On-time rate, ALL_APPS:

| Policy | 800 devices | 1400 devices | 2000 devices |
| --- | --- | --- | --- |
| **ECT** | **97.4%** | **95.2%** | **90.6%** |
| ECT_NO_FB (no feedback correction) | 97.4% | 94.8% | 87.4% |
| ECT_BASIC (no feedback, no admission control) | 97.2% | 93.4% | 59.4% |
| ECT_AVG (average task profile instead of the actual task) | 66.2% | 36.0% | 30.1% |

* The estimate-based selection alone (`ECT_BASIC`) is already much better than the
  competitors up to 1400 devices, but it collapses under overload.
* Admission control is what keeps ECT stable under overload (+28 points at 2000
  devices); feedback correction adds about 3 more points at 2000 devices.
* Knowing the actual task size is essential. With average values the estimates are
  off by about 1.2 s. The feedback correction then learns a large bias, and
  admission control drops many tasks (16-58%). The results also vary strongly
  between iterations: at 800 devices some runs keep the tasks at the edge, others
  move almost all of them to the cloud.

### Figures

Generated from `final_summary.csv` with
`python scripts/deadline_app/python/plot_results.py` (needs matplotlib); PNG and PDF
versions are in `scripts/deadline_app/results/figures/`.

| Figure | Content |
| --- | --- |
| `fig1_on_time` | On-time rate vs. number of devices (ECT vs. competitors) |
| `fig2_service_time` | Average service time of completed tasks |
| `fig3_failed` | Share of tasks not completed (rejected, failed, dropped) |
| `fig4_on_time_per_app` | On-time rate per application |
| `fig5_tier_distribution` | Share of tasks executed on local edge / remote edge / cloud (800 and 2000 devices) |
| `fig6_ablation_on_time` | Ablation: on-time rate of the ECT variants |
| `fig7_ablation_estimation_error` | Ablation: mean absolute estimation error of the ECT variants |

![On-time rate](../../../../../../scripts/deadline_app/results/figures/fig1_on_time.png)
![Ablation](../../../../../../scripts/deadline_app/results/figures/fig6_ablation_on_time.png)
