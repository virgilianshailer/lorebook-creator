#!/usr/bin/env python3
"""End-to-end checks for LoreBook Creator in a real SillyTavern.

Usage: python3 tests/e2e/run.py <scenario> [<scenario> ...] | all
Env:   ST_DIR (default /home/claude/st), CHROME (default /usr/bin/google-chrome)

Sets up: Chat Completion -> Custom (OpenAI-compatible) -> fake server, a character
whose card, first message, persona, main prompt, post-history instructions,
Author's Note and an active lorebook each carry a MARKER word. Scenarios drive the
extension's UI and assert on what reached the model.
"""
import json, os, subprocess, sys, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ST_DIR = Path(os.environ.get('ST_DIR', '/home/claude/st'))
CHROME = os.environ.get('CHROME', '/usr/bin/google-chrome')
ST_URL = 'http://127.0.0.1:8000/'
LLM = 'http://127.0.0.1:5555'
MARKERS = ['CARDMARKER', 'CHATMARKER', 'PERSONAMARKER', 'LOREMARKER', 'MAINPROMPTMARKER', 'PHIMARKER', 'ANMARKER']

SCENARIOS = {}
def scenario(fn):
    SCENARIOS[fn.__name__.replace('_', '-')] = fn
    return fn

# ---------- helpers ----------
def http(path, data=None):
    req = urllib.request.Request(LLM + path, data=None if data is None else json.dumps(data).encode(),
                                 headers={'Content-Type': 'application/json'}, method='POST' if data is not None else 'GET')
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())

def reset(): http('/__reset', {})
def queue(*replies): http('/__queue', list(replies))
def requests(): return http('/__requests')
def msgs_text(body): return '\n'.join(m.get('content') if isinstance(m.get('content'), str) else json.dumps(m.get('content')) for m in body.get('messages', []))

def wait_port(url, timeout=60):
    t = time.time()
    while time.time() - t < timeout:
        try:
            urllib.request.urlopen(url, timeout=2); return
        except Exception:
            time.sleep(0.5)
    raise RuntimeError('not up: ' + url)

class Ctx:
    def __init__(self, page): self.page = page
    def js(self, code, arg=None): return self.page.evaluate(code, arg)
    def wait_status(self, kind='success', timeout=20000):
        self.page.wait_for_function("k => { const s = document.querySelector('#lbc-status'); return s && s.classList.contains(k) && s.style.display !== 'none'; }", arg=kind, timeout=timeout)
        return self.page.inner_text('#lbc-status')
    def lbc(self): return self.js('() => window.LorebookCreator.getData()')
    def open_lbc(self, mode='simple'):
        self.js('() => window.LorebookCreator.open()')
        self.page.click(f'.lbc-mode-btn[data-mode="{mode}"]')
    def set_data(self, patch):
        self.js('p => Object.assign(window.LorebookCreator.getData(), p)', patch)

def check(cond, msg):
    if not cond:
        raise AssertionError(msg)

# ---------- one-time SillyTavern setup ----------
SETUP_JS = r"""
async () => {
  const ctx = SillyTavern.getContext();
  const H = ctx.getRequestHeaders();
  // connection
  $('#main_api').val('openai').trigger('change');
  $('#chat_completion_source').val('custom').trigger('change');
  $('#custom_api_url_text').val('http://127.0.0.1:5555/v1').trigger('input');
  $('#custom_model_id').val('fake').trigger('input');
  $('#stream_toggle').prop('checked', false).trigger('input');
  const oai = ctx.chatCompletionSettings;
  oai.stream_openai = false;
  const main = oai.prompts.find(p => p.identifier === 'main'); main.content = 'MAINPROMPTMARKER write the reply.';
  const phi = oai.prompts.find(p => p.identifier === 'jailbreak'); phi.content = 'PHIMARKER stay in character.';
  ctx.powerUserSettings.persona_description = 'PERSONAMARKER the player persona.';
  await ctx.saveSettingsDebounced();
  // character
  let idx = ctx.characters.findIndex(c => c.name === 'Marker Char');
  if (idx < 0) {
    const fd = new FormData();
    fd.append('ch_name', 'Marker Char'); fd.append('description', 'CARDMARKER card description.');
    fd.append('first_mes', 'CHATMARKER hello there.'); fd.append('personality', ''); fd.append('scenario', '');
    fd.append('mes_example', ''); fd.append('creator_notes', ''); fd.append('system_prompt', ''); fd.append('post_history_instructions', '');
    fd.append('tags', ''); fd.append('creator', ''); fd.append('character_version', ''); fd.append('talkativeness', '0.5'); fd.append('fav', 'false');
    fd.append('world', ''); fd.append('depth_prompt_prompt', ''); fd.append('depth_prompt_depth', '4'); fd.append('depth_prompt_role', 'system');
    fd.append('extensions', '{}');
    const h = Object.assign({}, H); delete h['Content-Type'];
    await fetch('/api/characters/create', { method: 'POST', headers: h, body: fd });
    await ctx.getCharacters();
    idx = SillyTavern.getContext().characters.findIndex(c => c.name === 'Marker Char');
  }
  // lorebook with a constant entry
  await fetch('/api/worldinfo/edit', { method: 'POST', headers: H, body: JSON.stringify({ name: 'MarkerBook', data: { entries: {
    0: { uid: 0, key: ['zebra'], keysecondary: [], comment: 'marker', content: 'LOREMARKER constant lore.', constant: true, selective: false, order: 100, position: 0, disable: false, probability: 100, useProbability: true, depth: 4 } } } }) });
  return idx;
}
"""

def setup_page(page):
    page.goto(ST_URL)
    page.wait_for_function('() => window.SillyTavern && window.LorebookCreator && document.querySelector("#lbc-panel")', timeout=60000)
    time.sleep(2)
    try:  # first-run welcome / persona-name popup
        page.locator('dialog[open] .popup-button-ok').first.click(timeout=5000)
        time.sleep(1)
    except Exception:
        pass
    idx = page.evaluate(SETUP_JS)
    page.evaluate("() => $('#api_button_openai').trigger('click')")
    page.wait_for_function("() => SillyTavern.getContext().onlineStatus && SillyTavern.getContext().onlineStatus !== 'no_connection'", timeout=20000)
    page.evaluate('async i => { await SillyTavern.getContext().selectCharacterById(i); }', idx)
    time.sleep(2)
    page.evaluate("async () => { const c = SillyTavern.getContext(); await c.executeSlashCommandsWithOptions('/world silent=true MarkerBook'); await c.executeSlashCommandsWithOptions('/note ANMARKER authors note.'); $('#extension_floating_prompt').val('ANMARKER authors note.').trigger('input'); }")
    time.sleep(1)

# ---------- scenarios ----------
@scenario
def harness_sanity(c):
    """A normal quiet generation carries every marker; proves the fixture is real."""
    reset(); queue('fine')
    c.js("async () => SillyTavern.getContext().generateQuietPrompt({ quietPrompt: 'say hi' })")
    body = requests()[-1]; txt = msgs_text(body)
    missing = [m for m in MARKERS if m not in txt]
    check(not missing, 'normal generation lacks markers: %s' % missing)

SIMPLE_REPLY = '<lore name="Ashfall Docks" type="Location" keys="ashfall docks">\n*x*\n</lore>'

@scenario
def isolation(c):
    """Simple Generate sends only the extension's system + user messages."""
    reset(); queue(SIMPLE_REPLY)
    c.open_lbc('simple')
    c.page.fill('.lbc-simple-idea', 'a drowned city of salvage guilds')
    c.page.click('#lbc-f-generate')
    c.page.wait_for_function('() => !document.querySelector("#lbc-f-generate").disabled', timeout=30000)
    reqs = requests(); check(reqs, 'no request reached the model')
    body = reqs[-1]
    roles = [m['role'] for m in body['messages']]
    check(roles == ['system', 'user'], 'roles were %s' % roles)
    txt = msgs_text(body)
    leaked = [m for m in MARKERS if m in txt]
    check(not leaked, 'leaked into extension request: %s' % leaked)
    check('drowned city' in txt, 'idea missing from prompt')
    check('REPLY FORMAT' in body['messages'][0]['content'], 'style guide not in system message')
    check(body.get('max_tokens') == 4096, 'max_tokens %s' % body.get('max_tokens'))


GEN_REPLY = """Here you go:
```xml
<book name="Drowned Reach">A flooded city run by salvage guilds.</book>
<lore name="Ashfall Docks" type="Location" keys="ashfall docks, the docks, ashfall" secondary="">
*Ashfall Docks is where the guilds settle debts.*
- **Controlled by:** Brine Compact
</lore>
<npc name="Mara Quill" keys="mara, quill, mara quill">
*A rookie diver with something to prove.*
- **Basics:** woman, 24, diver
</npc>
```
Enjoy!"""

def click_generate(c, idea='a drowned city of salvage guilds'):
    c.open_lbc('simple')
    c.page.fill('.lbc-simple-idea', idea)
    c.page.click('#lbc-f-generate')
    c.page.wait_for_function('() => !document.querySelector("#lbc-f-generate").disabled', timeout=30000)

@scenario
def generate(c):
    """Tagged reply → entries with extension-set settings and a world name."""
    reset(); queue(GEN_REPLY)
    click_generate(c)
    d = c.lbc(); es = d['entries']
    check(len(es) == 2, 'entries %d' % len(es))
    loc = next(e for e in es if e['category'] == 'Location')
    npc = next(e for e in es if e['category'] == 'Character')
    check(loc['order'] == 560 and loc['position'] == 0 and not loc['constant'], 'location settings %s' % {k: loc[k] for k in ('order', 'position', 'constant')})
    check(loc['key'] == ['ashfall docks', 'the docks', 'ashfall'], 'keys %s' % loc['key'])
    check(loc['content'].startswith('<lore name="Ashfall Docks" type="Location">'), loc['content'][:60])
    check(npc['content'].startswith('<npc name="Mara Quill">'), npc['content'][:60])
    check(npc['matchWholeWords'] is True, 'short key "mara" should set matchWholeWords')
    check(d['worldName'] == 'Drowned Reach', 'worldName %s' % d['worldName'])
    sysmsg = requests()[-1]['messages'][0]['content']
    check('<npc name="{Full name}">' in sysmsg and '- **Basics:**' in sysmsg, 'condensed layout missing from system')
    user = requests()[-1]['messages'][1]['content']
    check('ONLY JSON' not in user and '"order"' not in user and 'position' not in user.lower(), 'user prompt still asks for JSON/order/position')

@scenario
def truncated(c):
    """A block cut off mid-way is skipped and counted; the rest are kept."""
    reset(); queue('<lore name="A Place" type="Location" keys="a place">\n*Ok.*\n</lore>\n<lore name="B Place" type="Location" keys="b place">\n*Half')
    click_generate(c)
    es = c.lbc()['entries']
    check(len(es) == 1 and es[0]['comment'] == 'A Place', 'entries %s' % [e['comment'] for e in es])
    st = c.page.inner_text('#lbc-status')
    check('incomplete' in st, 'status: %s' % st)

@scenario
def expand(c):
    """Expand appends entries whose order continues the category tier."""
    reset(); queue(GEN_REPLY); click_generate(c)
    queue('<lore name="Salt Market" type="Location" keys="salt market">\n*Stalls on rafts.*\n</lore>')
    c.page.click('#lbc-f-expand')
    c.page.wait_for_function('() => !document.querySelector("#lbc-f-expand").disabled', timeout=30000)
    es = c.lbc()['entries']
    new = next((e for e in es if e['comment'] == 'Salt Market'), None)
    check(new is not None, 'expanded entry missing: %s' % [e['comment'] for e in es])
    check(new['order'] == 550, 'second Location should be 550, got %s' % new['order'])

@scenario
def context_wrap(c):
    """Build-from-lore sends legacy sources as <entry title> and standard ones as-is."""
    reset()
    c.js("""() => window.LorebookCreator.createFromLore({ world: 'Src', entries: [
        { title: 'Old Guild', keys: ['guild'], content: 'Plain old text about the guild.' },
        { title: 'New Dock', keys: ['dock'], content: '<lore name="New Dock" type="Location">\\n*Hook.*\\n</lore>' } ] })""")
    queue('<book name="Derived">d</book>\n<lore name="X" type="Faction" keys="x faction">\n*x*\n</lore>')
    c.page.click('#lbc-fl-gen')
    c.page.wait_for_function('() => !document.querySelector("#lbc-fl-modal")', timeout=30000)
    user = requests()[-1]['messages'][1]['content']
    check('<entry title="Old Guild">' in user, 'legacy not wrapped')
    check('<lore name="New Dock" type="Location">' in user and '<entry title="New Dock">' not in user, 'standard not passed through')
    check(c.lbc()['worldName'] == 'Derived', 'world name from <book>')

@scenario
def merge_pairs(c):
    """Merge Workspace: pair="N" maps the merged block to the right pair."""
    reset()
    c.js("""async () => { const H = SillyTavern.getContext().getRequestHeaders();
      const mk = (n, e) => fetch('/api/worldinfo/edit', { method: 'POST', headers: H, body: JSON.stringify({ name: n, data: { entries: e } }) });
      await mk('MergeA', { 0: { uid: 0, key: ['harbor'], comment: 'Harbor', content: 'A harbor text.', category: 'Location', order: 100, position: 0 } });
      await mk('MergeB', { 0: { uid: 0, key: ['harbor'], comment: 'Harbor', content: 'B harbor text.', category: 'Location', order: 100, position: 0 } }); }""")
    c.js("() => window.LorebookCreator.openMerge({ worldA: 'MergeA', worldB: 'MergeB' })")
    c.page.wait_for_selector('#lbc-mg-run', timeout=15000)
    c.page.wait_for_function('() => !document.querySelector("#lbc-mg-run").disabled', timeout=15000)
    queue('<lore name="Harbor" type="Location" keys="harbor, the harbor" pair="0">\n*Merged harbor.*\n</lore>')
    c.page.once('dialog', lambda d: d.accept())
    c.page.click('#lbc-mg-run')
    c.page.wait_for_function('() => !document.querySelector("#lbc-mg-modal")', timeout=30000)
    es = c.lbc()['entries']
    check(len(es) == 1, 'entries %s' % [e['comment'] for e in es])
    check('Merged harbor' in es[0]['content'] and es[0]['content'].startswith('<lore name="Harbor"'), es[0]['content'][:80])
    user = requests()[-1]['messages'][1]['content']
    check('<entry title="Harbor">' in user, 'merge sources not wrapped')

# ---------- runner ----------
def main(names):
    if names == ['all']: names = list(SCENARIOS)
    llm = subprocess.Popen(['node', str(HERE / 'fake_llm.mjs'), '5555'], stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    st = subprocess.Popen(['node', 'server.js', '--port', '8000'], cwd=ST_DIR, stdout=open('/tmp/st_e2e.log', 'w'), stderr=subprocess.STDOUT)
    failed = []
    try:
        wait_port(LLM + '/v1/models'); wait_port(ST_URL, 90)
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROME, headless=True)
            page = browser.new_page(viewport={'width': 1400, 'height': 900})
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)) if 'lorebook-creator' in (e.stack or '') else None)
            page.on('console', lambda m: errors.append(m.text) if m.type == 'error' and '[LBC]' in m.text else None)
            setup_page(page)
            c = Ctx(page)
            for n in names:
                try:
                    SCENARIOS[n](c); print('PASS', n)
                except Exception as e:
                    failed.append(n); print('FAIL', n, '-', str(e).splitlines()[0][:400])
                    page.screenshot(path=f'/tmp/e2e-{n}.png')
                finally:
                    c.js("() => { window.LorebookCreator && window.LorebookCreator.close(); $('.lbc-modal, .lbc-optimizer-modal').remove(); }")
                    c.js("() => { const d = window.LorebookCreator.getData(); d.entries = []; d.locked = {}; }")
            if errors: print('PAGE ERRORS:', *errors[:10], sep='\n  ')
            browser.close()
    finally:
        st.terminate(); llm.terminate()
    print('RESULT', 'FAIL' if failed else 'PASS', len(names) - len(failed), '/', len(names))
    sys.exit(1 if failed else 0)

if __name__ == '__main__':
    main(sys.argv[1:] or ['all'])
