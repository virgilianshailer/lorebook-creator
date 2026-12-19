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
  oai.openai_max_context = 128000;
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
    check('Marker Char' not in txt, 'character name substituted into the request (macro expansion)')
    check('{\u200b{user}}' in body['messages'][0]['content'], 'style guide {{user}} rule was macro-expanded')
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


LEGACY = lambda name, cat, text, order=777: {'comment': name, 'key': [name.lower()], 'keysecondary': [], 'content': text, 'category': cat,
    'constant': False, 'selective': False, 'order': order, 'position': 0, 'depth': 4, 'disable': False, 'probability': 100}

def show_entries(c, entries, mode='simple'):
    c.set_data({'entries': entries, 'editingEntryIdx': -1})
    c.open_lbc(mode)
    if mode == 'advanced':
        c.page.click('.lbc-tab[data-tab="entries"]')

@scenario
def improve(c):
    """✨ Improve rewrites a bloated legacy entry into a standard block; settings stay."""
    reset()
    show_entries(c, [LEGACY('Salt Market', 'Location', ('The market is very big and grand and old. ' * 120).strip())])
    queue('<lore name="Salt Market Bazaar" type="Location" keys="bazaar" secondary="">\n*Salt Market is a raft bazaar.*\n- **Trades:** salvage\n</lore>')
    c.set_data({'entries': [dict(c.lbc()['entries'][0], keysecondary=['rafts'], selective=True)]})
    c.page.click('.lbc-entry-enhance[data-idx="0"]')
    c.wait_status('success')
    e = c.lbc()['entries'][0]
    check(e['content'].startswith('<lore name="Salt Market" type="Location">') and 'raft bazaar' in e['content'], e['content'][:80])
    check(e['order'] == 777, 'order changed to %s' % e['order'])
    check(e['key'] == ['salt market'] and e['keysecondary'] == ['rafts'] and e['selective'] is True, 'keys changed: %s %s' % (e['key'], e['keysecondary']))
    check(e['comment'] == 'Salt Market', 'title changed to %s' % e['comment'])
    user = requests()[-1]['messages'][1]['content']
    check('80–250' in user, 'Improve prompt lacks the category target')
    check('<entry title="Salt Market">' in user, 'current entry not sent wrapped')
    check('significantly longer' not in user.lower() and 'much longer' not in user.lower(), 'still asks for longer text')

@scenario
def llm_edit(c):
    """LLM Edit returns a whole block; the diff shows content; order untouched."""
    reset()
    show_entries(c, [LEGACY('Ashen Choir', 'Faction', '<lore name="Ashen Choir" type="Faction">\n*A cult.*\n</lore>')])
    c.page.click('.lbc-entry-edit[data-idx="0"]')
    c.page.click('#lbc-editor-llmedit')
    c.page.fill('#lbc-le-instr', 'add that they meet at new moon')
    queue('<lore name="Ashen Choir" type="Faction" keys="ashen choir, the choir">\n*A cult that meets at new moon.*\n</lore>')
    c.page.click('#lbc-le-run')
    c.page.wait_for_selector('#lbc-le-apply', state='visible', timeout=30000)
    body = c.page.inner_text('#lbc-le-body')
    check('content' in body and 'new moon' in body, 'diff lacks content change')
    c.page.click('#lbc-le-apply')
    e = c.lbc()['entries'][0]
    check('new moon' in e['content'] and e['order'] == 777, 'apply failed: %s %s' % (e['content'][:60], e['order']))
    sysmsg = requests()[-1]['messages'][0]['content']
    check('REPLY FORMAT' in sysmsg, 'LLM Edit should use the lore system')

@scenario
def convert(c):
    """Convert to standard: batch reply matched by ref, reviewed per entry."""
    reset()
    show_entries(c, [LEGACY('Old Guild', 'Faction', 'Guild text.', 660), LEGACY('Old Port', 'Location', 'Port text.', 560),
                     LEGACY('Old Blade', 'Item / Artifact', 'Blade text.', 260)], mode='advanced')
    queue('<lore name="Old Blade" type="Item / Artifact" keys="old blade" ref="2">\n*Blade std.*\n</lore>\n'
          '<lore name="Old Guild" type="Faction" keys="old guild" ref="0">\n*Guild std.*\n</lore>\n'
          '<lore name="Old Port" type="Location" keys="old port" ref="1">\n*Port std.*\n</lore>')
    c.page.click('.lbc-convert-btn')
    c.page.wait_for_selector('#lbc-cv-apply', state='visible', timeout=30000)
    check(c.page.locator('.lbc-cv-cb').count() == 3, 'expected 3 proposals')
    c.page.uncheck('.lbc-cv-cb[data-idx="1"]')
    c.page.click('#lbc-cv-apply')
    es = c.lbc()['entries']
    check('Guild std.' in es[0]['content'] and es[0]['order'] == 660, 'entry 0 %s' % es[0]['content'][:40])
    check(es[1]['content'] == 'Port text.', 'unticked entry changed')
    check('Blade std.' in es[2]['content'], 'entry 2 not converted')
    user = requests()[-1]['messages'][1]['content']
    check('ref="0"' in user and 'ref="2"' in user, 'sources lack ref numbers')


FIELD_KEYS = ['worldName', 'worldDescription', 'worldType', 'era', 'tone', 'themes', 'mainConflict', 'geography', 'factions',
              'magicSystem', 'techLevel', 'history', 'coreRules']
FILL_REPLY = json.dumps({'worldName': 'Drowned Reach', 'worldDescription': 'A flooded city.', 'worldType': 'fantasy', 'era': 'industrial',
    'tone': 'Hopeful', 'themes': 'debt, salvage', 'mainConflict': 'Guild war over the sunken vault.', 'geography': 'New geo.',
    'factions': 'Brine Compact; Ashen Choir', 'magicSystem': 'None', 'techLevel': 'Diving bells', 'history': 'The flood of 1820.',
    'coreRules': 'Salvage belongs to the finder.'})

def fill_fixture(c, entries=True):
    blank = {k: '' for k in FIELD_KEYS}
    blank.update({'geography': 'Existing geo.', 'tone': 'Grim', 'simpleIdea': 'a sky archipelago of kite towns'})
    c.set_data(blank)
    c.set_data({'locked': {'tone': True}})
    ents = []
    if entries:
        rule = '<lore name="Law of Salvage" type="Core Rule">\n' + ('Salvage law clause. ' * 800) + 'COREEND\n</lore>'
        ents = [LEGACY('Law of Salvage', 'Core Rule', rule, 1000), LEGACY('Ashfall Docks', 'Location', 'DOCKMARK harbor of rafts.', 560),
                LEGACY('Brine Compact', 'Faction', 'A guild.', 660), LEGACY('Mara Quill', 'Character', 'A diver.', 460),
                LEGACY('Old Flood', 'Event / History', 'The flood.', 350)]
    c.set_data({'entries': ents, 'mode': 'advanced', 'activeTab': 'overview'})
    c.open_lbc('advanced')
    c.page.click('.lbc-tab[data-tab="overview"]')

def run_fill(c, overwrite=False):
    if overwrite: c.page.check('#lbc-fill-overwrite')
    queue(FILL_REPLY)
    c.page.click('.lbc-fill-btn >> nth=0')
    c.page.wait_for_selector('#lbc-fill-apply', state='visible', timeout=30000)
    return c.page.eval_on_selector_all('.lbc-fill-cb', 'els => els.map(e => e.dataset.field)')

@scenario
def fill_from_entries(c):
    reset(); fill_fixture(c)
    listed = run_fill(c)
    check('geography' not in listed and 'tone' not in listed, 'filled/locked listed: %s' % listed)
    check('mainConflict' in listed and 'coreRules' in listed, 'missing proposals: %s' % listed)
    check(c.lbc()['mainConflict'] == '', 'applied before review')
    body = requests()[-1]
    check('COREEND' in body['messages'][1]['content'], 'Core Rule not sent in full')
    check('data assistant' in body['messages'][0]['content'], 'Fill fields should use the data guide')
    check('USER ROLE' not in body['messages'][1]['content'] and 'userRole' not in body['messages'][1]['content'], 'role still requested')
    c.page.click('#lbc-fill-apply')
    d = c.lbc()
    check(d['mainConflict'] == 'Guild war over the sunken vault.' and d['geography'] == 'Existing geo.' and d['tone'] == 'Grim', 'apply wrong')

@scenario
def fill_overwrite(c):
    reset(); fill_fixture(c)
    listed = run_fill(c, overwrite=True)
    check('geography' in listed, 'overwrite should list geography: %s' % listed)
    check('tone' not in listed, 'locked tone listed')

@scenario
def fill_from_idea(c):
    reset(); fill_fixture(c, entries=False)
    run_fill(c)
    check('sky archipelago' in requests()[-1]['messages'][1]['content'], 'idea not used')

@scenario
def field_dice_uses_entries(c):
    reset(); fill_fixture(c)
    c.set_data({'geography': ''}); c.page.click('.lbc-tab[data-tab="world"]')
    queue('Flooded streets.')
    c.page.click('.lbc-gen-field-btn[data-field="geography"]')
    c.page.wait_for_function("() => window.LorebookCreator.getData().geography === 'Flooded streets.'", timeout=30000)
    user = requests()[-1]['messages'][1]['content']
    check('DOCKMARK' in user, '🎲 Geography did not see the Location entry')
    check('COREEND' not in user, '🎲 Geography should only see Location entries')


@scenario
def no_role(c):
    """No user-role section in the Overview, and no role in any request."""
    reset(); c.set_data({'mode': 'advanced'}); c.open_lbc('advanced'); c.page.click('.lbc-tab[data-tab="overview"]')
    check(c.page.locator('[data-cat^="__role__"]').count() == 0, 'role chips still rendered')
    check('userRoleDescription' not in c.page.content(), 'role description field still rendered')
    check('userRole' not in c.lbc(), 'userRole still in state')


@scenario
def translation_keeps_tags(c):
    """With translation on, only inner text is translated; originals kept for export."""
    reset()
    def fake_translate(route):
        body = json.loads(route.request.post_data or '{}')
        route.fulfill(status=200, content_type='text/plain', body=str(body.get('text', '')).upper())
    c.page.route('**/api/translate/**', fake_translate)
    try:
        c.set_data({'_translated': True})
        queue(GEN_REPLY)
        click_generate(c)
        es = c.lbc()['entries']
        loc = next(e for e in es if e['category'] == 'Location')
        check(loc['content'].startswith('<lore name="Ashfall Docks" type="Location">'), 'tags translated: %s' % loc['content'][:60])
        check('ASHFALL DOCKS IS WHERE' in loc['content'], 'inner text not translated: %s' % loc['content'][:120])
        check(loc['_origContent'].startswith('<lore name="Ashfall Docks" type="Location">\n*Ashfall Docks is where'), 'original lost')
        check(loc['_origComment'] == 'Ashfall Docks', 'original title lost')
    finally:
        c.page.unroute('**/api/translate/**')
        c.set_data({'_translated': False})


@scenario
def improve_keeps_macros_and_skips_echo(c):
    """{{char}} reaches the model unexpanded and comes back intact; an echoed copy of the entry is not picked."""
    reset()
    cur = '<lore name="Old Pier" type="Location">\n*{{char}} once fished here.*\n</lore>'
    show_entries(c, [LEGACY('Old Pier', 'Location', cur)])
    echo = cur.replace('{{', '{\u200b{')
    queue(echo + '\n<lore name="Old Pier" type="Location" keys="old pier">\n*Old Pier is where {\u200b{char}} once fished; now a ruin.*\n</lore>')
    c.page.click('.lbc-entry-enhance[data-idx="0"]')
    c.wait_status('success')
    e = c.lbc()['entries'][0]
    check('now a ruin' in e['content'], 'picked the echoed block: %s' % e['content'][:80])
    check('{{char}}' in e['content'] and '\u200b' not in e['content'], 'macro not restored: %r' % e['content'][:80])
    user = requests()[-1]['messages'][1]['content']
    check('Marker Char' not in user and '{\u200b{char}}' in user, 'macro expanded in request')

@scenario
def layout_per_entry(c):
    """A Full-layout character is improved with the Full layout; the editor can pick Full for one entry."""
    reset()
    full = '<npc name="Mara Quill">\n*Hook.*\n## Overview\n- **Role:** diver\n</npc>'
    cond = '<npc name="Nolan Reyes">\n*Boss.*\n- **Basics:** man\n</npc>'
    show_entries(c, [LEGACY('Mara Quill', 'Character', full), LEGACY('Nolan Reyes', 'Character', cond)])
    queue('<npc name="Mara Quill">\n*Hook, tightened.*\n## Overview\n- **Role:** diver\n</npc>')
    c.page.click('.lbc-entry-enhance[data-idx="0"]'); c.wait_status('success')
    check('## Appearance' in requests()[-1]['messages'][0]['content'], 'Full entry improved with the Condensed layout')
    c.page.click('.lbc-entry-edit[data-idx="1"]')
    c.page.select_option('#lbc-ed-layout', 'full')
    queue('<npc name="Nolan Reyes">\n*Boss.*\n## Overview\n- **Role:** boss\n</npc>')
    c.page.click('#lbc-editor-enhance'); c.wait_status('success')
    check('## Appearance' in requests()[-1]['messages'][0]['content'], 'editor layout choice ignored')

@scenario
def convert_survives_failed_batch(c):
    """One failed batch doesn't lose the others."""
    reset()
    ents = [LEGACY('Old %d' % i, 'Faction', 'Text %d.' % i, 660 - i * 10) for i in range(7)]
    show_entries(c, ents, mode='advanced')
    queue('__HTTP500__', '<lore name="Old 6" type="Faction" keys="old 6" ref="0">\n*Six std.*\n</lore>')
    c.page.click('.lbc-convert-btn')
    c.page.wait_for_selector('#lbc-cv-apply', state='visible', timeout=60000)
    check(c.page.locator('.lbc-cv-cb').count() == 1, 'expected the surviving batch')
    check('6' in c.page.inner_text('#lbc-cv-modal .lbc-le-hint'), 'failed count not reported')
    c.page.click('#lbc-cv-apply')
    check('Six std.' in c.lbc()['entries'][6]['content'], 'surviving batch not applied')

@scenario
def fill_respects_context_size(c):
    """Fill fields shrinks its entry digest to fit a small context."""
    reset(); fill_fixture(c)
    old = c.js('() => SillyTavern.getContext().chatCompletionSettings.openai_max_context')
    c.js('() => { SillyTavern.getContext().chatCompletionSettings.openai_max_context = 8192; }')
    try:
        run_fill(c)
        user = requests()[-1]['messages'][1]['content']
        check('COREEND' not in user, '3000-token entry sent into an 8k context')
        check('omitted' in user, 'omission not noted')
        check('DOCKMARK' in user, 'small entries should still fit')
    finally:
        c.js('v => { SillyTavern.getContext().chatCompletionSettings.openai_max_context = v; }', old)

@scenario
def expand_character_filter_retags(c):
    """Expand under the Character filter stores <npc> blocks even if the model wrote <lore>."""
    reset()
    show_entries(c, [LEGACY('Mara Quill', 'Character', '<npc name="Mara Quill">\n*x*\n</npc>')], mode='advanced')
    c.page.click('.lbc-cat-chip[data-cat="Character"]')
    queue('<lore name="Tobin Vale" type="Location" keys="tobin">\n*A smuggler.*\n</lore>')
    c.page.click('#lbc-f-expand')
    c.page.wait_for_function('() => !document.querySelector("#lbc-f-expand").disabled', timeout=30000)
    e = next(x for x in c.lbc()['entries'] if x['comment'] == 'Tobin Vale')
    check(e['category'] == 'Character' and e['content'].startswith('<npc name="Tobin Vale">') and e['content'].endswith('</npc>'), e['content'][:60])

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
                    c.js("() => { window.LorebookCreator && window.LorebookCreator.close(); $('[id^=lbc-][id$=-modal], [id^=lbc-][id$=-overlay]').not('#lbc-panel-overlay').remove(); }")
                    c.js("() => { const d = window.LorebookCreator.getData(); d.entries = []; d.locked = {}; d.fillOverwrite = false; d.categoryFilter = 'all'; }")
            if errors: print('PAGE ERRORS:', *errors[:10], sep='\n  ')
            browser.close()
    finally:
        st.terminate(); llm.terminate()
    print('RESULT', 'FAIL' if failed else 'PASS', len(names) - len(failed), '/', len(names))
    sys.exit(1 if failed else 0)

if __name__ == '__main__':
    main(sys.argv[1:] or ['all'])
