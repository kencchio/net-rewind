# Evidence

Screenshots for the report and the video (sprint guide, Step 5). Numbers follow the
guide's checklist order, so the files sort in the order the report uses them.
## Where each guide item is

| Guide item | Files |
|---|---|
| Jenkins: a red build and a green build | 01 to 04 (red), 06 and 08 (green), 09 to 13 (dev) |
| Webex: build messages | 05, 07, 10 (to add) |
| Webex: success and rollback incident from the tool | 30, 31, 31b (terminal and router: 32 to 34) |
| A PR conversation with a review and an approval, one per person | 14 (Christian), 15 (Ken), 16 (Miko), 17 (release) |
| The merge conflict | 18, 18b (resolved result), 29 (banner, to add) |
| Insights: Network and Contributors | 19, 20 |
| Meeting notes with a problem and how it was solved | 21, 21b |
| Board at the start and end of each sprint | 23 to 28 (to add) |
| The release | 22 |

## Files

### Red build, then fix (throw-away branch `ci/deliberate-red-build`, since deleted)

| File | Shows |
|---|---|
| [01-red-build-page.png](01-red-build-page.png) | Build #1 is red: 1 test failure, revision `910526e` |
| [02-red-stages.png](02-red-stages.png) | Unit Tests failed; the assertion and `1 failed, 129 passed` in the log |
| [02b-red-stage-graph.png](02b-red-stage-graph.png) | Stage graph: Unit Tests red, Integration Tests and Mock Smoke Run skipped |
| [03-red-tests.png](03-red-tests.png) | Tests page: 1 failed, 129 passed |
| [04-red-console.png](04-red-console.png) | Post Actions: the FAILURE result posted to Webex (HTTP 200) |
| [06-green-stages.png](06-green-stages.png) | Build #2 after the revert (`de40b76`): all stages green, SUCCESS posted to Webex (HTTP 200) |
| [08-branch-red-to-green.png](08-branch-red-to-green.png) | Branch page: #1 red, #2 green, test trend 129 to 146 |

### `dev` and the Jenkins job

| File | Shows |
|---|---|
| [09-dev-stages.png](09-dev-stages.png) | `dev` build #4 (`f615a74`): all seven stages green, SUCCESS posted to Webex (HTTP 200) |
| [11-dev-tests.png](11-dev-tests.png) | `dev` build #4: 146 tests passed |
| [13-job-page.png](13-job-page.png) | The `net-rewind` multibranch job: `dev` and `main` green |

### First Jenkins run, 2026-12-21 (these builds are no longer in Jenkins; these images are the record)

| File | Shows |
|---|---|
| [13b-scan-log.png](13b-scan-log.png) | Scan Repository Log: `dev`, `fix/pre-release-cleanup` and `main` each found with a Jenkinsfile |
| [13a-dev-branch-history.png](13a-dev-branch-history.png) | `dev` history: #1 and #2 failed, #3 green |
| [09a-dev3-first-green.png](09a-dev3-first-green.png) | `dev` #3 (`549492f`), first green build: stages and the Integration Tests log (146 collected, 17 integration, 85 % gate) |
| [09c-dev3-build-page.png](09c-dev3-build-page.png) | `dev` #3 build page: artifacts, revision, no test failures |
| [11a-dev3-tests-first-run.png](11a-dev3-tests-first-run.png) | `dev` #3 Tests page: 146 passed |
| [P1-ratelimit-stalled.png](P1-ratelimit-stalled.png) | Problem 1: the build stalled on GitHub's anonymous API limit; fixed with a read-only token |
| [P2-webex-401-before-credentials.png](P2-webex-401-before-credentials.png) | Problem 2: `Webex answered HTTP 401` while the Jenkins credentials were placeholders |
| [P3-dev3-stages-webex-401.png](P3-dev3-stages-webex-401.png) | The same 401 in the stage view of `dev` #3 |

### GitHub

| File | Shows |
|---|---|
| [14-pr25-you.png](14-pr25-you.png) | #25: Christian's approval with a written comment, merged into `dev` |
| [14a-pr25-before-review.png](14a-pr25-before-review.png) | #25 before the review: "Review required", merging blocked |
| [15-pr24-ken.png](15-pr24-ken.png) | #24: Ken's approval with his corrections list, merged |
| [16-pr13-miko.png](16-pr13-miko.png) | #13: Miko's approval and resolved comment on `exceptions.py`, the merge commit in the list, the exchange about the Jenkins build |
| [17-pr27-release.png](17-pr27-release.png) | #27 (`dev` into `main`): approved and merged |
| [17a-pr27-before-review.png](17a-pr27-before-review.png) | #27 before the review |
| [18-conflict-commit.png](18-conflict-commit.png) | Merge commit `8ce4db2`: `# Conflicts: netrewind/exceptions.py`, two parents |
| [18b-conflict-exceptions.png](18b-conflict-exceptions.png) | The resolved `exceptions.py`: the NETCONF errors and the Webex error both kept |
| [19-insights-network.png](19-insights-network.png) | Insights, Network graph |
| [20-insights-contributors.png](20-insights-contributors.png) | Insights, Contributors: commits per person on `main`, excluding merge commits |
| [21-meeting-notes.png](21-meeting-notes.png) | Meeting notes, 2026-12-21: problems and how each was resolved |
| [21b-meeting-notes-table.png](21b-meeting-notes-table.png) | Meeting notes: the per-member table |
| [22-release-v1.png](22-release-v1.png) | Release v1.0.0 |

### Sandbox rehearsal, 2026-12-22 (DevNet Catalyst 8000V Always-On)

| File | Shows |
|---|---|
| [30-app-success.png](30-app-success.png) | Webex: CR-1001 applied successfully, both health checks passed |
| [31-app-rollback.png](31-app-rollback.png) | Webex: CR-1002 incident. The router rejected change 3; all changes rolled back and verified |
| [31b-app-rollback-health-check.png](31b-app-rollback-health-check.png) | Webex: CR-1003 incident. The route was not installed, so the health check failed; rolled back and verified. The backup checksum matches the one in 31 (`1998654a871d`), so the CR-1002 rollback left the configuration unchanged |
| [32-terminal-device-reject.png](32-terminal-device-reject.png) | Terminal: the CR-1002 run, outcome ROLLED_BACK |
| [33-terminal-health-check.png](33-terminal-health-check.png) | Terminal: the CR-1003 run, outcome ROLLED_BACK |
| [34-router-before-after-cleanup.png](34-router-before-after-cleanup.png) | Router: clean, then Loopback8101, the banner and the Null0 route present, then clean again |

## Still to add

| File | Who | What |
|---|---|---|
| `05-red-webex.png` | Ken | Webex message for the failed build #1 on `ci/deliberate-red-build` |
| `07-green-webex.png` | Ken | Webex message for build #2 of the same branch |
| `10-dev-webex.png` | Ken | Webex message for `dev` build #4 |
| `23` to `28` `board-sprintN-start/end.png` | Ken | Project board at the start and end of each sprint |
| `29-conflict-banner.png` | Ken | GitHub's conflict banner on #13, if he kept one |
