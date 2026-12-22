# Demo video and presentation

- **Presentation (Claude artifact):** https://claude.ai/artifact/6iwxxDRrz2UR8bhFbLm5fN
  - Five slides follow the two-minute format: who we are, the problem, the demo video, how it works, and what's next.
  - Each slide has a spoken script in its speaker notes.
  - The other slides are kept after the close as backup for questions.
  - The final video (`.mp4` with music) is stored in the deck.
- **Live site:** https://kungfoomanchu.github.io/tavily-hackathon-starter/

## Re-record the video

The recording walks through the live site, so deploy first (`web/deploy.sh`) if the site changed.

```sh
cd demo
npm i playwright && npx playwright install chromium
node record.js                                   # writes out/<id>.webm (about 58 s, 1920x1080)
uv run --with numpy python beat.py 58.1 out/beat.wav   # use the length record.js printed
ffmpeg -i out/*.webm -i out/beat.wav -c:v libx264 -crf 23 -pix_fmt yuv420p -r 30 \
  -af volume=0.5 -c:a aac -b:a 160k -shortest -movflags +faststart out/durham-weekend-demo.mp4
```

If you don't have ffmpeg, `uv run --with imageio-ffmpeg python -c "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())"` prints the path to a full build.

`record.js` relies on these parts of the site's markup:

- `.card`, `.card .reason` and `[data-copy]` on the home page
- `h2 a` for the event links
- the "Why it ranks" and "Evidence" headings
- `ul.links`
- `.badge.ticket-limited`
- the nav link "Plan ahead" and the footer link "llms.txt"

If the site's design changes, update these selectors.
