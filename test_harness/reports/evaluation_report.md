# BioKey V2 — Evaluation & Security Harness Report

- **Scorer mode**: `Stub Scorer`
- **Sessions evaluated**: 15
- **Mean FAR (False Acceptance Rate)**: `1.0000` (100.00%)
- **Mean FRR (False Rejection Rate)**: `0.0000` (0.00%)
- **Takeover detection rate**: `0/5`
- **Mean Detection Latency**: `N/A (no takeover triggered ISOLATE)`

## Per-Session Results

| Session | User | Scenario | Final Score | Final State | FAR | FRR | Detect Keys | Detect Latency (s) |
|---|---|---|---:|---|---:|---:|---:|---:|
| gen_s002 | s002 | genuine | 99.8 | AUTHORIZED |  | 0.0 |  |  |
| imp_s002_by_s003 | s002 | impostor | 99.6 | AUTHORIZED | 1.0 |  |  |  |
| takeover_s002_by_s003 | s002 | takeover | 99.5 | AUTHORIZED |  |  |  |  |
| gen_s003 | s003 | genuine | 99.3 | AUTHORIZED |  | 0.0 |  |  |
| imp_s003_by_s002 | s003 | impostor | 99.9 | AUTHORIZED | 1.0 |  |  |  |
| takeover_s003_by_s002 | s003 | takeover | 99.7 | AUTHORIZED |  |  |  |  |
| gen_s004 | s004 | genuine | 99.7 | AUTHORIZED |  | 0.0 |  |  |
| imp_s004_by_s002 | s004 | impostor | 99.9 | AUTHORIZED | 1.0 |  |  |  |
| takeover_s004_by_s002 | s004 | takeover | 99.7 | AUTHORIZED |  |  |  |  |
| gen_s005 | s005 | genuine | 99.8 | AUTHORIZED |  | 0.0 |  |  |
| imp_s005_by_s002 | s005 | impostor | 99.9 | AUTHORIZED | 1.0 |  |  |  |
| takeover_s005_by_s002 | s005 | takeover | 99.7 | AUTHORIZED |  |  |  |  |
| gen_s007 | s007 | genuine | 99.8 | AUTHORIZED |  | 0.0 |  |  |
| imp_s007_by_s002 | s007 | impostor | 99.9 | AUTHORIZED | 1.0 |  |  |  |
| takeover_s007_by_s002 | s007 | takeover | 99.7 | AUTHORIZED |  |  |  |  |
