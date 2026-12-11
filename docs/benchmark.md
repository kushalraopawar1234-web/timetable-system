# Solver benchmark

Seed `7` · timeout `25.0s` per run · 8 rows. Soft score is a cost (lower is better).

| Dept | Sections | Solver | Variables | Time (ms) | Nodes | Hard | Soft before | Soft after | Status |
| ---: | ---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| 1 | 4 | backtracking | 44 | 30 | 45 | 0 | 28.34 | 0.69 | ok |
| 1 | 4 | ga | 44 | 2139 | 80 | 0 | 7.69 | 0.823 | ok |
| 2 | 8 | backtracking | 88 | 94 | 89 | 0 | 43.615 | 7.09 | ok |
| 2 | 8 | ga | 88 | 5641 | 80 | 0 | 23.398 | 4.973 | ok |
| 4 | 16 | backtracking | 176 | 327 | 177 | 0 | 99.461 | 33.857 | ok |
| 4 | 16 | ga | 176 | 17186 | 80 | 0 | 59.823 | 32.319 | ok |
| 4 | 24 | backtracking | 264 | 750 | 265 | 0 | 151.779 | 79.354 | ok |
| 4 | 24 | ga | 264 | 25077 | 54 | 0 | 102.307 | 62.768 | ok |

> Soft score is a cost (lower is better). Manual timetabling is typically 30-90 minutes per section per week including clash repair; see README.

Estimated manual effort for this run: **39.0 hours**.
