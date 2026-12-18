# main.md - the daily driver

One agent session per day owns the whole socials operation. This file is the loop;
`note.md` is its memory. Read both before doing anything.

## Wake-up (always, in this order)

1. `note.md` - what happened on previous days, open threads, what is queued, which
   experiments were already tried, what "next run should" do.
2. The three runbooks - `post/steps.md`, `second-vid/steps.md`, `first-vid/steps.md`.
   They are updated daily and may differ from what you remember.
3. `AGENTS.md` for the workspace rules.
4. Today's date. Every entry in `note.md` is dated `YYYY-MM-DD`.

## 1. Analytics sweep - views and everything on all posts

Use the Buffer MCP; never guess numbers.

1. `get_account` -> `organizations[].organizationId` and `currentTime` with its UTC
   offset. Reuse that organization id for every call today.
2. `list_channels` -> the channel id of every connected account.
3. `list_posts` -> everything published, queued and drafted, per channel.
4. `get_aggregated_post_metrics` per channel for the last 7 and the last 28 days.
5. Record the raw numbers in today's `note.md` entry as a table:
   `channel | window | views | likes | comments | shares | ...`
   - only the fields the tool actually returned; never invent fields,
   - a post younger than a day may still read zero - record it anyway, it gets
     re-checked tomorrow,
   - one day is noise; conclusions come from the 7/28-day windows.
6. Rank posts: best 3 and worst 3, each with its hook line. That ranking chooses
   today's experiment.

If Buffer is unavailable: log the failure in `note.md`, do the production work
anyway, retry before writing the evening entry. Never fabricate metrics.

## 2. Learn -> update all three runbooks

For each of the three `steps.md`:

- Append (never delete) dated bullets under a `## Lessons` section at the end.
- A lesson must be durable and generalizable: a hook pattern, a timing rule, a
  platform habit, a renderer gotcha. One-off noise stays in `note.md`.
- If a new lesson contradicts an old one, mark the old bullet
  `(superseded YYYY-MM-DD)` instead of deleting it.
- Keep each file readable: at most ~10 active lessons; fold weak ones together.

## 3. Pick today's experiment - exactly one

- Check the "Experiments tried" list in `note.md`; never repeat one.
- Candidates: hook formula, script length, per-platform caption, font/accent,
  posting time, slide count, voice rate, CTA wording, end card, platform order.
- Write it down before producing anything:
  `Experiment YYYY-MM-DD: change X, because Y, success = Z`.
- One variable at a time, so tomorrow's numbers mean something.

## 4. Produce today's content

- Pick the pipeline: rotate `post` -> `second-vid` -> `first-vid`, or take whichever
  one today's experiment targets. Skip a pipeline only if its output cannot be
  queued today.
- Follow that folder's `steps.md` end to end (research, script, render, QC, upload).
- Apply only today's experiment on top; everything else stays at runbook defaults.
- Keep deliverables under `<folder>/<slug>/` exactly as the runbook says.

## 5. Queue everything

- Upload each asset once, reuse the ids; `create_post` with mode `addToQueue` per
  channel, caption per platform (see the runbook).
- `dueAt` only when a time was requested, ISO 8601 in the account timezone,
  strictly after `currentTime`.
- Verify with `list_posts`, then copy the queued list into `note.md`.

## 6. Evening write-back - this is what tomorrow's agent has

Append to `note.md`:

- date, pipeline, slug, files and durations,
- the experiment set today and what success will look like,
- the metrics snapshot (raw table),
- what was queued where: organization, channels, post ids,
- what broke and what to retry,
- one line: tomorrow's candidate experiment.

Then compress: entries older than 7 days become one summary line each, while
"Experiments tried", "Lessons that stuck" and "Open threads" stay current.

## note.md rules

- It is memory, not a diary. Every entry must be usable by an agent with no other
  context.
- Always keep at the top: `Last run`, `Next run should`, `Open threads`,
  `Experiments tried`.
- Never delete history; compress it.
- Times in the account timezone with UTC offset (from `get_account`).

## Done criteria for the day

- [ ] metrics pulled and recorded for all channels
- [ ] all three `steps.md` updated, or an explicit "no durable lesson"
- [ ] exactly one experiment logged and applied
- [ ] today's content produced, QC'd and queued
- [ ] `note.md` written and compressed
- [ ] final report to the human: numbers, experiment, files, what was queued where,
      anything skipped and why
