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

SIMPLE_REPLY = '{"worldName":"W","worldDescription":"D","entries":[{"comment":"Ashfall Docks","key":["ashfall"],"content":"x","category":"Location"}]}'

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
