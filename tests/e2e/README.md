# End-to-end checks

These run LoreBook Creator inside a real SillyTavern, against a fake OpenAI-compatible
model that records every request. They are for development only; SillyTavern never
loads anything in `tests/`.

Setup (once):

```bash
git clone --depth 1 -b release https://github.com/SillyTavern/SillyTavern.git ~/st
cd ~/st && npm install
ln -s /path/to/lorebook-creator public/scripts/extensions/third-party/lorebook-creator
pip install playwright   # uses an installed Chrome; set CHROME=/path/to/chrome if needed
```

Run:

```bash
ST_DIR=~/st python3 tests/e2e/run.py all          # every scenario
ST_DIR=~/st python3 tests/e2e/run.py isolation    # one scenario
```

The fixture gives the chat a character card, first message, persona, main prompt,
post-history instructions, Author's Note and an active lorebook, each containing a
`…MARKER` word. `harness-sanity` proves a normal generation carries all of them;
`isolation` proves the extension's own requests carry none.

Unit tests for `lib/` run without SillyTavern: `npm test`.
