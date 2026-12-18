# Status

Status of **Follow-Through** for Cortensor Hackathon #5. Every number here is from
[`docs/TEST-RESULTS.md`](docs/TEST-RESULTS.md).

**Version:** [1.1.0](RELEASE.md) · **OpenMinion:** 0.1.27 (pinned) · **Last updated:** 16 December 2026

## Done

- [x] Read-only GitHub client and snapshots (`GET` only, ETag cache)
- [x] Reader subagents with a typed thread state and the quote check
- [x] Follow-up rules from config, with a settable clock
- [x] Digest in Markdown, JSON and HTML, in English and Malay
- [x] Drafts and the approval-gated write path, shown live on the project's sandbox repository
- [x] Reminder ledger (no repeated reminders)
- [x] Diagnostics, telemetry and a scheduling proof with no daemon left
- [x] Read-only live sweep of `openminion/openminion`: 0 write requests
- [x] Label agreement measured on a held-out test set
- [x] Key-free demo from recorded model answers, run in public CI
- [x] `demo/run.sh` tested under bash 3.2 (the macOS shell) in CI; CI can be started by hand
- [x] Five OpenMinion findings with key-free reproduction scripts ([where each one stands](README.md#upstream))
- [x] External dependencies and their licences listed ([README](README.md#external-dependencies), [packages](docs/DEPENDENCIES.md))
- [x] Tagged releases `v1.0.0` (with a demo guide) and `v1.1.0` (SDK 0.1.27, label first, coverage)
- [x] November measurements on openminion 0.1.23, the newest release on 2026-11-21
- [x] Upgrade to openminion 0.1.27: demo, approval gate and the four findings measured again (2026-12-16)
- [x] The four findings filed upstream as issues #1220 to #1223 (2026-12-16; all open)
- [x] A fifth bug filed as #1245, and fixes proposed in four upstream pull requests: #1231, #1232, #1246, #1271 (2026-12-17; all open, none merged) ([where each one stands](README.md#upstream))
- [x] The Cortensor Portal finding filed as #1293: fact extraction's timeout never reaches its request (2026-12-18; open); an opt-in fix proposed in #1296 (2026-12-18; draft, not merged)

## Not done, or not met

- [ ] One live sweep of all open OpenMinion threads within 20 minutes (not met on the build host)
- [ ] Label agreement of at least 0.80 (measured 0.171, 0.204 and 0.195 after the quote check in the three test runs)
- [ ] Fix pull request upstream
- [x] Demo video published, 2:34, unlisted on YouTube: https://youtu.be/-dhE8pWmJqM (cut on 17 December (UTC) from recorded real runs; it replaces the 2:36 cut)
