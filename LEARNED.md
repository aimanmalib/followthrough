# What we learned

Feedback on OpenMinion from building Follow-Through on 0.1.23 and moving it to 0.1.27. Each point names its evidence in this
repository; measured numbers are in `docs/TEST-RESULTS.md`, the building blocks and their gaps in
`BUILDING_BLOCKS.md`, scripts in `repro/`. Issue and fix status of each finding: [README, Upstream](README.md#upstream).

## The answer was in the pull request

On 16 December the sweep told me that 29 threads in openminion/openminion needed a follow-up. I checked each one. 7 were
right.

In 14 of them the contributor had already answered, only not on the issue. They had opened a pull request, pushed commits
to it, or replied to a review there. In 5 more, a maintainer had been active in the pull request that week. #926 is the
clearest one. A maintainer asked for a pull request on 3 December, the contributor opened #977, and my list still said
nobody had replied. A maintainer who trusted it would have chased someone who was waiting for them.

What changed:

- The rule looks at reviews, commits and comments in linked pull requests, and uses whoever acted last (ADR 0026).
- The audit script reads the same pull requests, and the old list is in its tests with the answers I checked by hand
  (Follow-up due audit).
- Still open: in #567 a maintainer acted last, but the message says the work is accepted and the merge is on hold. Only
  reading that message shows it must not be chased.

What would help in OpenMinion's process: a status label on the pull request too. All 280 open issues had one that day and
none of the 125 open pull requests did, so the only way to know whose turn it is was to read the last message.

## What worked well

- **`@tool` + approval callback is a real gate.** The callback receives the exact tool arguments, `deny`
  means no call, and a missing callback pauses the run. Follow-Through's only write to GitHub sits behind
  it (`tests/test_post.py`, Sandbox approval demo).
- **`base_url` on the built-in provider made offline testing cheap.** Pointing it at a local server lets
  the test suite run every agent path without a key, and lets a whole sweep be recorded and replayed
  (Key-free demo).
- **`openminion doctor --check-turn --json` with the `echo` provider** checks a home end to end without a
  key or spend; the JSON summary is easy to keep as evidence (Diagnostics).
- **`upsert_record` in memory** keeps one live record per key, which is the right shape for "remind once".

## What cost the most time, and what would help

1. **Typed output is checked late.** `output_type` validates only the final reply text, after several
   internal steps (entry, freshness check, act, judge, reflect); the schema is not sent to the model.
   A typed tool call that carries the schema fixed it for us (Fixture run, runs 1–4).
   *Suggestion:* send the `output_type` schema to the model, or offer a built-in "submit result" tool.
2. **Parallel children on one runtime are serial.** With decorated tools, `Agent.run` holds the
   registry lock for the whole turn; one runtime per worker cut a live sweep from 305 s to 94.5 s
   (Live sweep; `repro/shared-runtime-turns-run-one-at-a-time`; asked upstream as [#1222](https://github.com/openminion/openminion/issues/1222)).
   *Suggestion:* hold the lock for registration and unregistration only, or document "one runtime per
   thread" next to `subagent()`.
3. **Concurrent start-up races on SQLite migrations.** Several runtimes built at once on one file
   failed with `duplicate column name: canonical_event_id` (ADR 0004); concurrent first turns on one
   fresh runtime failed with `UNIQUE constraint failed: migrations.version`. Building runtimes one after
   another and one warm-up turn avoid both
   (`repro/concurrent-first-turns-race-on-migrations`; asked upstream as [#1223](https://github.com/openminion/openminion/issues/1223)).
   *Suggestion:* migrate under a lock when the runtime is built, not on first turn.
4. **Unsupported tool argument types fail at run time.** A `datetime` parameter ends the turn before the
   handler runs (`repro/tool-datetime-argument`; filed as [#1220](https://github.com/openminion/openminion/issues/1220)). *Suggestion:* serialise with a `default=` for dates, or
   reject the type when the function is decorated.
5. **The freshness classifier can swallow a tool request.** A plain request whose payload contains dates
   was answered by the runtime itself with 0 tool calls; an explicit tool request avoids it (Sandbox approval
   demo). The accepted form changed in 0.1.24, see the next section. *Suggestion:* skip the freshness check when the turn's tools can answer it,
   or make it a per-agent setting.
6. **Scheduling needs a daemon, and the CLI does not say so.** `cron run` reports ok and `queued` with no
   daemon, and the run never starts (`repro/cron-run-ok-without-daemon`; filed as [#1221](https://github.com/openminion/openminion/issues/1221)). Every home also defaults to the
   same daemon port, so a second home on one host needs its own `runtime.ipc_port` (Scheduling).
   *Suggestion:* warn in `cron run` when no daemon answers; pick a free port or name the port clash.
7. **Memory could not answer "is this reminder still valid?" on 0.1.23.** `list` and the key lookup returned expired
   records, and namespace ids reject `/` (Reminder ledger; upstream #677). Expiry works since 0.1.24. I first wrote
   that there was no exact key lookup; that was wrong, `find_record_by_normalized_key` does it on both versions.
   Follow-Through still uses its own SQLite ledger (ADR 0018).
8. **Requests are not stable across runs.** Turn and capture ids, remaining time and the working folder
   are written into prompts, so a recorder must normalise them (Key-free demo). *Suggestion:* a
   "deterministic prompts" switch for tests.

## Moving from 0.1.23 to 0.1.27

What broke and what to change, for anyone with an agent on the same versions (ADR 0018, SDK 0.1.27):

1. **Write explicit tool requests as `tool <name> <JSON arguments>`.** Since 0.1.24 "Call <name> ..." no longer skips the
   freshness classifier. The new form is better: the arguments come from your message, not from the model.
2. **Check your model against the closure judge.** It forces `tool_choice`. A model that rejects that, such as
   `claude-sonnet-5-5`, ends every turn as "unverified" since 0.1.25. Keep the result through a typed tool call.
   *Suggestion:* retry once with `tool_choice: auto`, as the runtime already does for some other providers.
3. **Keep each sentence of a message on one line, or ask the model to leave `task_update` out.** One quote that joins two
   lines ends the turn. *Suggestion:* drop a bad optional `task_update` and keep the tool call, or compare quotes with
   white space collapsed.
4. **A fake model server in tests must answer the judge.** Return `submit_output` with `satisfied` and `next_action`.

## Cortensor Portal

Status later on 17 December 2026: a Portal account and key now exist, and the first run is in the provider matrix
(BUILDING_BLOCKS.md, Provider matrix, column `cortensor-portal`). It used openminion's own `cortensor-portal` setup
preset with model `oss-20b`, one request at a time and a 480 s turn limit, one run per probe. The plain turn
completed in 105 s. The four turns that need a tool call or typed output did not finish: three hit the 480 s limit
and one ended in a provider error. More runs follow. All other results above use the built-in `anthropic` provider
or the key-free `echo` provider. The notes below are the earlier attempt, kept as written.

- **Attempt, 17 December 2026.** The organizers' Discord answers on access (read that day) say a key comes from
  signing up on the Portal website and that Portal integration is optional for this hackathon. This project has
  no Portal account, so there is no key and nothing was run.
- **Public status read the same day** (HTTP 200 for each page):
  - <https://portal.cortensor.network/> serves a page titled "Cortensor Portal" with no
    documented sign-up steps.
  - The Portal auth and API key note is marked as a draft and says sign-in is still being settled:
    <https://docs.cortensor.network/community-and-ecosystem/products-and-agents/cortensor-portal/cortensor-portal-v1/cortensor-portal-v1-auth-api-keys-usage-free-plan-and-payment-direction.md>
  - The Web2 API reference (<https://docs.cortensor.network/getting-started/web2-api-reference.md>) is marked as an
    early draft. It documents router node endpoints (`POST /api/v1/completions`) with a bearer key, not the
    Anthropic Messages shape that OpenMinion's built-in `anthropic` provider speaks.
- **What a run would need.** A key, and either an OpenMinion provider for the router API or a small adapter.
  The provider matrix would then take it as a new column: one name in `config/ops.toml [matrix] providers` and one
  branch in `run_provider` (`scripts/provider_matrix.py`), and its five probes would give the first numbers.
