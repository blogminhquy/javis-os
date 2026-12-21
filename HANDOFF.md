# Cloud and Local execution

Base c92bcc2e on feature/cloud-local-execution. No publication or deployment.
Evidence uses isolated development data. No provider sandbox or production secrets.

- 0. Checked CLI help and official docs. Installed Codex alpha lacks exec Cloud. Stable 0.179.0 uses --env and supports exec resume --cloud. Claude 2.1.353 supports --cloud but is signed out. No verified sandbox, keep remote submission disabled unless explicitly configured.
- 1. Red test with python tests/python/test_cloud_execution.py, missing cloud_store. Next add transactional selection and dispatch.
- Baseline python tests/run.py github --jobs 4 and project_repos passed 23 + 2 files.
- 1. SessionStore migration, admission, owner routes and guards added. Three execution and two policy cases passed. test_cloud_http.py passed against fixture GitHub with real Git develop worktree. Route access test caught sorting, corrected via its --update command. Next integrate composer.
- 2. Added composer integration and eight-connection JS matrix. GitHub regression group 23/23. Initial browser click closed the menu via the document handler, now stopped on the shortcut. First full JS run 498/501. Fixed the turn_done hook, dynamic i18n key and deferred the execution module outside the core bundle. Retest in progress.
- 3. Codex JSONL contract handles split UTF-8, resume UUID, approval, recovered text and public events. Adapter tests passed using fixtures. No live submission.
- 4. Claude bootstrap and stdin follow-up, bounded process worker and replay. test_cloud_adapters.py passed 3 fixtures, test_cloud_process.py passed two turns per adapter via fixture executables. No Claude transcript inferred. JS suite rerun 501/501 files passed. Next verify remote GitHub results and restricted logs.
- 5. Cloud GitHub results verified by branch and full SHA supplied by the owner. The watcher reads CI only, no Local ship queue. Two fixture tests cover PR reuse, draft, red checks, wrong SHA and fork. Setup fingerprints use manifest object IDs and explicitly verified recipe labels only. Live PR creation and provider setup untested.
- 6. Optional one-time local HTTP status counts. No shell, remote target, raw log text or automatic delivery. test_cloud_gate.py covered denial, scope, expiry, replay and untrusted log fields. Next review and acceptance.
- 7a. Reviewed the picker with the reference offline at all four sizes. In the real dashboard, 46 Playwright captures covered the sidebar, reduced mobile viewport, Gate deny/allow, lock, new chat and restore. Fixed the missing Cloud icon, dialog scope, queued send path, identity binding, replay, an inherited-project bypass and initial Local failure rollback. Cloud group 9/9 files. Two voice source guards found the extra queued call in a later JS run (499/501). Reused guiTinCho, rerun underway. tools/cloud_smoke.py in probe mode verified Codex 0.179.0, Claude returned login. No sandbox submissions.
