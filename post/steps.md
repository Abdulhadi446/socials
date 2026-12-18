# steps.md - reusable runbook: marketing carousel + upload to all socials

**What you are advertising: the Academy - https://academy.thetrillioniar.me/**
(currently the AI Workshop, a free class by Abdulhadi). Read the site for the current
date, time and platform - never invent them. Every slide, caption and CTA serves it.

Hand this file to an agent and it owns the whole job end to end: research, idea
selection, hook, art direction, building every slide, QC, captions, and queueing
the finished carousel on every social channel through the Buffer MCP. Nobody
uploads anything by hand.

## Inputs
- Optional: a topic, product, audience, angle or brand note. If any of it is
  missing, decide it yourself and log the decision in the brief.
- Optional: a style reference (a previous carousel, screenshots, a link). Match
  its DNA if given.
- Academy facts (date, URL, socials, workshop details): take them from
  `~/Projects/academy/brag-output/` or `https://academy.thetrillioniar.me` -
  never invent a date, price or URL.
- Skills: run the `antialgorithm` skill first for art direction, then the
  `carousels` skill for carousel structure. Never use an AI image generator -
  every slide is code-generated.

## Deliverables
- `./<slug>/brief.md` - research notes, the hook ideas considered, the one
  chosen and why, the theme, and the slide-by-slide script (one line per slide).
- `./<slug>/philosophy.md` - the art direction: what the default would be, the
  single decision, ground and ink, type, structure. Written before drawing.
- `./<slug>/make_carousel.py` - one deterministic generator that writes every
  `page-NN.svg` and renders it to `page-NN.png`.
- `./<slug>/page-01.svg … page-NN.png` - the slides, 1080x1350 (4:5).
- `./<slug>/captions.md` - the caption per platform (X, LinkedIn, Instagram,
  TikTok, YouTube, Facebook).
- The carousel queued on every connected social channel through Buffer
  (step 7). **The job is not done until this is done.**

## Ground rules
- One idea per carousel. One promise, one hook, one CTA. Cut every slide that
  does not earn its swipe.
- Original, not a remake: match a reference's style DNA, never its content.
- Everything drawn from code. No downloaded images, no AI image generators, no
  stock photos. Type, rules, forms, dot-matrix, charts - whatever the theme
  needs, generated in the script.
- Same physical frame on every sheet: one series, one palette, one accent ink.
  The slide count is the only progress marker.
- The first slide is the whole ad. It must read as a hook alone, and it must
  still read when cropped to the center square in the profile grid.
- Work autonomously. Never stop for something you can decide yourself.
- Long renders run in the background; check them by opening the PNGs.

## 0. Environment check (one shell call, first)
```bash
for c in python3 rsvg-convert; do command -v "$c"; done
fc-list | grep -iE "jetbrains|instrument" | head
```
Known state at the time of writing: python3 with Pillow, `rsvg-convert`, and the
academy fonts (JetBrains Mono, Instrument Serif) exist on this machine. If a
font is missing, pick the closest installed one and say so in `philosophy.md`.

## 1. Research
Search the web for what makes marketing carousels perform, especially on
Instagram, keeping the other platforms in mind:
- carousel hook formulas for slide 1 (bold claim, question, number, before/after),
- the swipe structure that keeps people going (open loop per slide, one beat
  per slide, payoff near the end),
- slide counts that work (6-10 is the proven range), first/last slide patterns,
- caption and hashtag habits per platform,
- what makes a carousel get saved and shared (checklists, receipts, contrast).

Write the findings into `brief.md` with the 5-10 hook ideas you generated and
the one you picked, plus one line on why.

## 2. Theme and script
- Decide the theme: the single visual idea that carries all slides (e.g. the
  worked example is "six sheets of continuous form printed at night").
- Write `philosophy.md` in the antialgorithm style: what the default would be
  and why it is not used, the single decision, ground and ink, type, slide
  structure, and the facts used.
- Lock the slide script in `brief.md`: `01 hook -> 02 ... -> 0N CTA`. Each slide
  is one sentence you could screenshot alone.
- The last slide carries the CTA, the date and the URL, exactly as the academy
  prints them.

## 3. Build the carousel as code
Proven architecture (see the worked example):
- One `make_carousel.py`. `W, H = 1080, 1350`. A palette of 2-3 neutral tones
  plus one accent. Brand fonts by name, big display sizes, mono for machine text.
- A drawing kit of small helpers: `T()` text with tracking/weight/opacity,
  `line()`, `rect()`, `circ()`, `path()`, and a 5x7 dot-matrix alphabet if the
  brand's dotted letters fit the theme.
- A `frame(i, label)` function reused on every sheet (margins, rules, form head,
  form foot with `SHEET 0N OF 0N`), so the series reads as one run of paper.
- One `pageN()` function per slide, then `main()` writes `page-NN.svg` and runs
  `rsvg-convert -w 1080 ... -o page-NN.png`.
- Keep the content column inside ~110 px margins (the example uses `L, R = 110,
  970`). Nothing critical near the edges.
- Build the slides one by one, checking each PNG as you go.

## 4. QC (all of it, every run)
- Open every `page-NN.png` and actually look at it. No exceptions.
- Check: nothing clipped or overlapping, no stray glyphs, minimum text size
  readable on a phone, contrast holds at 100% zoom-out, margins respected.
- Slide 1 alone must make sense and must survive the center-square grid crop.
- Last slide: CTA, correct date and URL, readable in 2 seconds.
- The set must read as one series: same frame, same count, same ink.
- Fix in `make_carousel.py` and regenerate - never hand-edit a PNG.

## 5. Captions per platform
Write `captions.md` before uploading. Style per platform:
- X: one-line hook + a few hashtags.
- LinkedIn: 2-3 short paragraphs + the academy link.
- Instagram / TikTok / YouTube / Facebook: hook line, short body, CTA.
- Every caption ends with the academy CTA and URL.

## 6. Upload to socials (Buffer MCP)
Not optional. Queue everything before reporting done.
1. `get_account` -> `organizations[].organizationId` plus `currentTime` with its
   UTC offset. Reuse that organization id for every call. Say which
   organization you used in the summary.
2. `list_channels` -> the `channelId` of every connected social account in that
   organization.
3. Upload every PNG once: `upload_asset` (or `upload_client_file` when the
   client can send files) -> asset ids. If it reports processing, poll
   `list_assets` until ready. Reuse the ids, never upload twice.
4. `create_post` per channel, mode `addToQueue`, with the platform caption.
   On Instagram (and any carousel-capable channel) put the whole set in one
   post: all image asset ids in `assets`, in slide order - a carousel is one
   post, not N posts. Single-image channels get slide 1 (or the best slide).
   Only set `dueAt` when a specific time was requested: ISO 8601 in the account
   timezone, strictly after `currentTime` - never in the past.
5. Check the queue afterwards with `list_posts` and report exactly what was
   queued where.

## Final checklist
- [ ] research done, hook chosen on purpose, ideas logged in `brief.md`
- [ ] theme decided, `philosophy.md` written before drawing
- [ ] slide script locked: hook -> build -> payoff -> CTA
- [ ] every slide rendered at 1080x1350 from code, one series, one accent
- [ ] every PNG opened and checked; slide 1 survives the grid crop
- [ ] last slide has the correct date, URL and CTA
- [ ] captions per platform written to `captions.md`
- [ ] queued on all connected channels through Buffer, full carousel in one post
- [ ] final report: files, org used, channels queued, anything skipped and why

## Worked example
`~/Projects/academy/carousel-ai-workshop/` is a completed run of this pipeline:
six sheets of continuous form, `make_carousel.py`, `philosophy.md`,
`page-01.svg/png` … `page-06.svg/png`, 1080x1350, one accent ink. Steal its
structure, not its content.
