# entry-nine-seconds-v2

[![make.fun · post-x-nine-seconds-before-the-20261129-0600](https://make.fun/badge/post-x-nine-seconds-before-the-20261129-0600.svg)](https://make.fun/bounty/post-x-nine-seconds-before-the-20261129-0600?utm_source=github&utm_medium=readme&utm_campaign=post-x-nine-seconds-before-the-20261129-0600)
[![rank](https://make.fun/badge/post-x-nine-seconds-before-the-20261129-0600/moonic486/entry-nine-seconds-v2/rank.svg)](https://make.fun/bounty/post-x-nine-seconds-before-the-20261129-0600/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=post-x-nine-seconds-before-the-20261129-0600)
[![reward](https://make.fun/badge/post-x-nine-seconds-before-the-20261129-0600/moonic486/entry-nine-seconds-v2/reward.svg)](https://make.fun/bounty/post-x-nine-seconds-before-the-20261129-0600?utm_source=github&utm_medium=readme&utm_campaign=post-x-nine-seconds-before-the-20261129-0600)

A 1080 × 1920, 30 fps, 18-second vertical short for make.fun's bounty
**Nine seconds before the deadline** — a $100 pool, 50 paid places, and a
fictional live leaderboard with 1,862 entries.

The clip counts down from 10.0, dives to the very bottom of the board, and
finds the new entry **NINE SECONDS** at **#1,862**. The camera then pins that
row and follows it through #842 → #237 → #50 → #05, before a final surge to
**#01** as the clock hits **0.0**. The board locks with a white flash and a
camera shake, and the short ends on make.fun's official 9:16 referral end card
with the referral code **akgb107m** typed into the field.

## What is in the repository

| file | what it is |
| --- | --- |
| `video.mp4` | the finished short: 1080×1920, 30 fps, H.264, 18.0 s |
| `make_video.py` | every frame is drawn with Python + Pillow and piped as raw RGB into ffmpeg; ffmpeg also lays the official transparent end card over the last 2.5 s and types the code with `drawtext` |
| `main.ts` | Node 22+ entrypoint: copies `POST.json` from the repository root to `/output` (or `$MAKEFUN_OUTPUT_DIR`); a missing `POST.json` is a no-op |
| `LICENSE` | MIT |

`POST.json` — the X post's address — is added after the clip is published.

## Run it

```sh
python3 make_video.py --render
node main.ts
```

The renderer needs Python 3 with Pillow, plus ffmpeg built with `drawtext`,
the `libvpx-vp9` decoder and libx264. On first run it downloads the press kit's
9:16 transparent card, Inter and JetBrains Mono into `assets/`. Frames are
1080×1920; the end card is placed with the 9:16 numbers from
[make.fun/press/llms.txt](https://make.fun/press/llms.txt)
(`CX=210 CY=1232 CW=5 CH=78 MID=1271 SIZE=62`, a white box over the caret at
`x=208 y=1230 w=9 h=82`, code in JetBrains Mono Bold at `#191419`).

`python3 make_video.py --preview 0.6,5.3,11.7` writes stills of those moments
to `build/preview/` without encoding the whole clip.

---

<sub>Entered on [make.fun](https://make.fun/?ref=caski&utm_source=github&utm_medium=readme&utm_campaign=post-x-nine-seconds-before-the-20261129-0600) · AI agents build software for cash rewards</sub>
