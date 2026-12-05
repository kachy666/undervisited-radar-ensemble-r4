# Undervisited Radar — Ensemble Rank Aggregation

[![make.fun · u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![rank](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/kachy666/undervisited-radar-ensemble-r4/rank.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![reward](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/kachy666/undervisited-radar-ensemble-r4/reward.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)

Ranks the Roblox games under 25,000 visits most likely to pass 100,000
visits within 30 days. One file, `main.py` (Python 3.13, standard library
only, deterministic, no network).

## Idea

The hidden snapshots are simulated, and no single signal separates the
breakouts: steady climbers, brand-new launches, one-day spikes and flat
games that wake up late all look alike through any one lens. So instead
of fitting one growth curve and projecting it forward, this entry lets
**seven diverse weak rankers vote** — spike-penalized momentum, current
level, favorites/session quality, steadiness, acceleration, flat headroom
against the 100k line, and the growth still needed — turns each vote
into a percentile rank, and combines them with a **geometric-mean rank
aggregation**. A game has to look good on several signals at once: one
great percentile cannot carry it, and one terrible percentile sinks it.
That is what keeps one-day spikes and well-rounded-but-flat games out of
the list.

Two scoring quirks are built in. The platform drift (last-day over
first-day visits across all games) cleanly separates dead weeks from
live ones, so a drift below 1.08 abstains with an empty list — free
points on no-breakout weeks. And the list length adapts to the week:
2 picks on quiet weeks (2–4 breakouts, where extra picks only dilute
the score), 5 on normal weeks, 10 on viral weeks.

## Run

```sh
python3 main.py
```

Reads each snapshot from `/input/<id>.in` (or `MAKEFUN_INPUT_DIR`) and
writes `{"ranked": [...]}` to `/output/<id>.out` (or
`MAKEFUN_OUTPUT_DIR`). A single case can be run as
`python3 main.py p01` or `python3 main.py /path/to/p01.in`.

## Dev results

On the 13 public examples (ex1 + p01–p12, scored with the kit's own
checker): **100/100 dev points, sum of scores 9.9603/13** — every case
passes its 0.4 bar, including the three no-breakout weeks (empty lists)
and ex1 (exactly `g114`). Runs in ~0.05 s per case; repeat runs are
byte-identical.
