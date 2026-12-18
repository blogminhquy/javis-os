# Local AI storage

Open System > Machine resources > Storage to see the measured groups on the Javis data disk.
Codex figures cover session logs, SQLite files including sidecars, generated images, cache and any
rollback copy. Claude Code and Grok Build show their local account directories. Antigravity reports
the CLI-specific directory under .gemini. API-only providers have no separate local CLI home.
A partial scan can undercount. Limits use decimal MB and apply to individual accounts, even when
the page shows a combined size. The overall disk view keeps its existing units.

## Controls

| Environment variable | Default | Effect |
|---|---:|---|
| JAVIS_CODEX_EPHEMERAL | 1 | Use temporary sessions for the one-shot text jobs listed in claude_cli._codex_one_shot |
| JAVIS_CODEX_LOG_DAYS | 7 | Age threshold for session logs |
| JAVIS_CODEX_LOG_MAX_GB | unset | An explicit value takes precedence over the 1 GB budget. Zero disables size-based log deletion |
| JAVIS_CODEX_DB_MB | 2000 | Combined database threshold per account. Zero disables database maintenance |
| JAVIS_CODEX_IMAGES_MB | 300 | Generated image warning |
| JAVIS_CODEX_CACHE_MB | 500 | Cache warning |
| JAVIS_CLAUDE_MB, JAVIS_GROK_MB, JAVIS_AGY_MB | 2000 each | Warning per local CLI account |
| JAVIS_CODEX_LOG_CLEANUP | 1 | Zero disables the daily janitor and automatic database checks |
| JAVIS_CODEX_REBUILD | managed in Docker, 0 elsewhere | managed for standard Compose volumes, auto for private homes, 1 for startup only, 0 for inspection only |

The 3.8 GB sum of Codex targets is a planning figure. The existing daily janitor refreshes usage,
then removes the oldest rollout logs first. Files written during the last hour stay. A removed log
cannot resume in Codex. Javis can seed a new thread from its own chat history, which may omit tool
outputs. The other warnings protect caches, pictures and backups from automatic deletion.
A text-only one-shot call records usage totals by model and hour, without its messages.
Set JAVIS_CODEX_EPHEMERAL=0 for older Codex versions without the flag.

## Database maintenance

The standard Docker image uses managed mode for named Compose volumes ending in
`_codex-auth` or `_javis-data` at their standard mounts. Custom directories, symlinks,
bind mounts and standalone installations stay on inspection by default. Use
`JAVIS_CODEX_REBUILD=auto` only for a private home on a single server with a single
worker. Set `JAVIS_CODEX_REBUILD=0` before sharing a volume with another worker,
container or external client. A container cannot detect clients on other hosts.

After the daily log sweep, the server checks each over-budget account. It waits for
Codex to exit and for five minutes without database activity. Busy accounts retry
every 30 minutes until the next daily pass. A new Javis Codex launch cancels the
pending swap. Long-running clients and nonempty WAL files can defer maintenance
indefinitely. Allow Codex to close cleanly. Never delete a sidecar by hand.
Look for `[codex storage]` in the server log for deferrals, skips, removed sessions
and the sizes of the original pair, compacted pair and recovery archive.

Mode 1 retains the startup-only behavior and needs enough health check time for the
entire copy. For an explicit offline operation use the commands below.

Run as the owner of the files. The first command only inspects. For a rebuild or restore, stop Javis
and all Codex clients first and leave them stopped throughout the operation. Use the actual account
directory in place of the example.

```sh
python server/codex_rebuild.py "$HOME/.codex" inspect
python server/codex_rebuild.py "$HOME/.codex" rebuild
```

Only completed, non-archived exec threads older than seven days with no matching rollout are candidates.
Pinned, grouped, attached and linked sessions are protected. The supported pair is state_5.sqlite and
thread_history_1.sqlite. A linked database, active sidecar or unexpected schema can block the operation.
Do not remove WAL or SHM files manually. Leave at least three times the pair size plus 64 MB free.

The tool works on isolated copies, verifies integrity and foreign keys, and checks a compressed
SHA-256 rollback copy before replacing either file. It skips a rebuild that would not save space
after including the compressed data. Keep .javis-codex-rollback private. The archive contains chat
history. Manual and restored archives block future rebuilds until exported by the operator.
Automatic archives stay for at least seven days and rotate only upon another successful
compaction with a verified new archive. If a switch is interrupted, keep both the rollback
and any `.javis-codex-rollback-previous` directory for recovery.

For immediate rollback before the next Codex write, run the following command.

```sh
python server/codex_rebuild.py "$HOME/.codex" restore
```

A restore refuses to overwrite changed data. The two file replacements are individually atomic.
If the second fails the first is rolled back. After a power failure keep clients stopped, preserve the
whole home including the backup, and check that no maintenance process remains. Remove only an empty
stale .javis-codex-maintenance lock directory before running restore. The manifest checks both files
against the old and new hashes so that an interrupted pair can be restored. If either hash is unknown,
retain both versions for manual recovery. Do not force an older snapshot over newer conversations.
