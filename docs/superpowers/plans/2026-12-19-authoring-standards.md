# Authoring Standards Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** LoreBook Creator 1.17.0 — isolated generation, a shared style guide, `<npc>`/`<lore>` XML-wrapped Markdown entries, standard-aware edit/expand/convert, a reviewed Fill fields action, no {{user}} role; plus NPC Forge 0.3.1 passing `<lore>` blocks through.

**Architecture:** Pure logic moves into small ES modules under `lib/` (block parsing, wiring/settings derivation, guides and layouts) that `index.js` imports statically and Node tests import directly. `index.js` keeps all UI and SillyTavern glue; every LLM call goes through one `lbcGen()` wrapper over `generateRaw`. End-to-end checks run a real SillyTavern against a fake OpenAI-compatible server that records each request.

**Tech Stack:** Vanilla JS ES modules (SillyTavern loads `index.js` as `type="module"`), jQuery (global), `node:test` + `node:assert`, Python Playwright + Chrome for e2e, SillyTavern `release` (1.19.1).

**Spec:** `docs/superpowers/specs/2026-12-19-authoring-standards-design.md`

## Global Constraints

- Exported file stays SillyTavern World Info JSON; only `content` text changes shape.
- Every LLM call: `generateRaw({ systemPrompt, prompt, responseLength })`; no other context.
- Response length setting default **4096**; 0 = use connection preset.
- Character layout setting default **Condensed**; layouts copied verbatim from NPC Forge `schema.js` `DEFAULT_FULL_FORMAT` / `DEFAULT_CONDENSED_FORMAT`.
- Older entries sent as context are wrapped `<entry title="…">…</entry>` (NPC Forge's form); `<npc>` / `<lore>` pass through.
- Model supplies only name, category, keys, secondary keys, content (+ `always="true"` honoured for Core Rule only).
- No generated entry uses position 4. RP Prompt → position 1; all other lore → 0.
- Token targets (min–max) per category as in spec §2; custom categories 80–200.
- No {{user}} role anywhere: state, UI, prompts, Fill fields.
- Version **1.17.0** in `manifest.json`, header banner, `window.LorebookCreator.version`. NPC Forge **0.3.1**.
- Commits on `feature/authoring-standards` (LBC) and `feature/lore-passthrough` (NPC Forge); author `Claude <noreply@anthropic.com>`.

## Review Focus

1. Model reply wrapped in ```` ```xml ```` fences, or with a preamble / trailing chatter → every complete block still parses (Task 1 test `parses fenced and chatty replies`).
2. Reply cut off mid-block by Stop or length → complete blocks kept, the partial one skipped and counted (Task 1 test `drops and counts a truncated final block`).
3. Names with quotes, `&`, `<`; Markdown with `→`, `<3`, inline `<b>`; a nested `<entry>` inside content → attributes round-trip and the parser does not split on inner text (Task 1 test `survives awkward names and inner angle brackets`).
4. Model uses the wrong tag for the category (`<npc>` for a Location, `<lore type="Character">`) → the tag wins: `<npc>` ⇒ Character, `<lore type="Character">` rewritten to `<npc>` (Task 1 test `tag decides character category`).
5. Translation display active while new tagged entries arrive → tags untouched, export uses untranslated originals (Task 9 test `translation keeps tags` in e2e and Task 1 test for `mapInnerText`).

---

### Task 1: Block parser and context wrapping (`lib/blocks.js`)

**Files:**
- Create: `lib/blocks.js`, `tests/blocks.test.mjs`, `package.json` (`{"private":true,"type":"module","scripts":{"test":"node --test tests/"}}`)

**Interfaces:**
- Produces:
  - `attrText(s: string) -> string` (escapes `& " < >`), `parseAttrs(s: string) -> object` (unescapes)
  - `parseBlocks(text: string) -> { blocks: Block[], book: {name, description}|null, incomplete: number }` where `Block = { tag: 'npc'|'lore', name, type, keys: string[], secondary: string[], always: boolean, pair: number|null, ref: number|null, content: string }` and `content` is the stored form (opening tag keeps only `name`, plus `type` for lore)
  - `isStandardContent(content: string) -> boolean` (whole trimmed content is one closed `<npc>` or `<lore>` block)
  - `wrapForContext(entry: {comment, content, category}) -> string` (standard → as-is; else `<entry title="…">\n…\n</entry>`)
  - `buildBlock(tag, name, type|null, inner) -> string`
  - `mapInnerText(content: string, fn: async (string)=>string) -> Promise<string>` (applies fn to inner text only)

- [ ] **Step 1: Write failing tests** in `tests/blocks.test.mjs`: `parses fenced and chatty replies` (two blocks + `<book name="X">desc</book>` inside ```` ```xml ```` with text before/after → 2 blocks, book `{name:'X',description:'desc'}`); `drops and counts a truncated final block` (→ 1 block, `incomplete === 1`); `survives awkward names and inner angle brackets` (`name="The &quot;Red&quot; &amp; Black"` → `'The "Red" & Black'`; content containing `A → B`, `<3`, `<b>x</b>` intact; stored content re-escapes name); `tag decides character category` (`<npc>` → `type 'Character'`; `<lore type="Character">` → `tag 'npc'`, content starts `<npc name=`); `keys parsed from comma list` (`keys="a, b ,,c"` → `['a','b','c']`); `meta attributes stripped from stored content` (`keys/secondary/always/pair/ref` absent in `content`); `wrapForContext passes standard and wraps legacy`; `mapInnerText leaves tags alone` (fn uppercases → tags unchanged).
- [ ] **Step 2:** `node --test tests/` → FAIL (module missing).
- [ ] **Step 3: Implement `lib/blocks.js`.** Scan with `/<(npc|lore|book)\b([^>]*)>/gi`; for each opening tag find the next matching `</tag>` (not regex-lazy across tags of the other kind); no close → `incomplete++`. Ignore anything outside blocks.
- [ ] **Step 4:** `node --test tests/` → PASS.
- [ ] **Step 5: Commit** `lib/blocks.js tests/blocks.test.mjs package.json` — "Add tagged-block parser for model replies".

### Task 2: Wiring tables, settings derivation, new audit checks (`lib/wiring.js`)

**Files:**
- Create: `lib/wiring.js`, `tests/wiring.test.mjs`
- Modify: `index.js` (remove `LBC_ORDER_TIERS`, `LBC_TIER_STEP`, `LBC_GENERIC_KEYS`, `LBC_OPT`, `lbcEstTokens` definitions; import them; append new issues in `lbcAudit`; Auto-Fix order ladder unchanged)

**Interfaces:**
- Consumes: `isStandardContent` (Task 1)
- Produces: `ORDER_TIERS`, `TIER_STEP`, `GENERIC_KEYS`, `OPT`, `TOKEN_TARGETS` (category → `[min,max]`, spec §2 values; `'Character'` → `{condensed:[150,300], full:[400,700]}`), `estTokens(str) -> number`, `targetFor(category, layout='condensed') -> [min,max]`, `deriveSettings(entry, { alwaysOnTokens: number, indexInTier: number }) -> { order, position, constant, selective, matchWholeWords, preventRecursion, depth: 4 }`, `standardIssues(entries) -> Issue[]` with `Issue = { sev, type, idx, msg, fix: null }`.

- [ ] **Step 1: Write failing tests:** `derive: Location` → `{order: 560, position: 0, constant: false}`; `derive: RP Prompt position 1`; `derive: custom category uses Supplementary tier (100)`; `derive: indexInTier spaces order by 10`; `derive: always honoured only for Core Rule and within budget` (Core Rule, always, 200 tokens, `alwaysOnTokens: 1100` → constant false; `alwaysOnTokens: 0` → true, `preventRecursion: true`; Faction+always → false); `derive: selective iff secondary keys`; `derive: matchWholeWords when a key ≤ 4 chars`; `derive: preventRecursion over 700 tokens`; `derive: never position 4`; `issues: user_specific` (`{{user}}` or ` you ` in a Location → warn; same in RP Prompt → none); `issues: nonstandard_format info`; `issues: over_target info` (Location with ~400 tokens).
- [ ] **Step 2:** `node --test tests/` → wiring tests FAIL.
- [ ] **Step 3: Implement `lib/wiring.js`;** move table values verbatim from `index.js`. In `index.js` add `import { ORDER_TIERS as LBC_ORDER_TIERS, TIER_STEP as LBC_TIER_STEP, GENERIC_KEYS as LBC_GENERIC_KEYS, OPT as LBC_OPT, estTokens as lbcEstTokens, … } from './lib/wiring.js';` at the top so existing references keep working; push `standardIssues(entries)` into `lbcAudit`'s list; add the three types to the Audit's label/description table.
- [ ] **Step 4:** `node --test tests/` → PASS; `cp index.js /tmp/c.mjs && node --check /tmp/c.mjs` → no output.
- [ ] **Step 5: Commit** — "Move wiring tables to lib/wiring.js; derive entry settings; add standard audit checks".

### Task 3: Style guide, data guide, character layouts (`lib/guides.js`)

**Files:**
- Create: `lib/guides.js`, `tests/guides.test.mjs`

**Interfaces:**
- Consumes: `TOKEN_TARGETS`, `GENERIC_KEYS` (Task 2)
- Produces: `STYLE_GUIDE_VERSION = 1`, `DEFAULT_STYLE_GUIDE: string`, `DATA_GUIDE: string` (for JSON calls: "reply with JSON only; ignore anything not in the task"), `FIELD_GUIDE: string` (plain-text field calls, concise, persona-agnostic), `NPC_LAYOUTS = { full, condensed }`, `REPLY_FORMAT: string` (the tagged-reply grammar incl. `keys`, `secondary`, `always`, `<book>`), `buildLoreSystem(styleGuide: string, layout: 'condensed'|'full') -> string` (guide + targets table rendered from `TOKEN_TARGETS` + generic-key list + the chosen layout + `REPLY_FORMAT`).

- [ ] **Step 1: Write failing tests:** `layouts verbatim from NPC Forge` (`NPC_LAYOUTS.condensed` starts `<npc name="{Full name}">\n*{One sentence:` and contains `- **Secrets:** {1–2 sentences, narrator only}`; `full` contains `### Voice & Mannerisms`); `guide forbids user-specific content` (mentions `{{user}}` rule and second person); `guide never teaches position 4 or W++` (no `position 4`, no `[ ]`); `system includes chosen layout only` (condensed system lacks `## Appearance`); `system lists targets` (contains `Location: 80–250`); `guide names all three block kinds` (`<npc>`, `<lore>`, `<entry>` each described as covering only its own subject).
- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3: Implement `lib/guides.js`.** Layout strings copied verbatim from `jrmoontech/SillyTavern-NPC-Forge` `schema.js` (`DEFAULT_FULL_FORMAT`, `DEFAULT_CONDENSED_FORMAT`). Guide text covers spec §2 bullets: format, efficiency, keywords, recursion, persona-agnostic, avoid-list.
- [ ] **Step 4:** run → PASS.
- [ ] **Step 5: Commit** — "Add style guide, data/field guides and NPC Forge layouts".

### Task 4: Isolated generation, settings, e2e harness

**Files:**
- Modify: `index.js` (`lbcGen`, settings defaults + panel, every call site, remove all `CRITICAL: IGNORE` lines)
- Create: `tests/e2e/fake_llm.mjs` (OpenAI-compatible `/v1/chat/completions` + `/v1/models`, returns queued replies, appends each request body to `requests.jsonl`), `tests/e2e/run.py` (Playwright: start ST with the extension linked into `public/scripts/extensions/third-party/lorebook-creator`, set Chat Completion → Custom (OpenAI-compatible) → fake server, open a character chat with a persona, card text and an active lorebook containing a marker word, then drive scenarios given on the command line), `tests/e2e/README.md` (how to run)

**Interfaces:**
- Consumes: `DEFAULT_STYLE_GUIDE`, `STYLE_GUIDE_VERSION`, `DATA_GUIDE`, `FIELD_GUIDE`, `buildLoreSystem` (Task 3)
- Produces (in `index.js`): `async lbcGen({ system: string, prompt: string, responseLength?: number }) -> string`; `lbcLoreSystem() -> string` (= `buildLoreSystem(lbcSettings.styleGuide, lbcSettings.characterLayout)`); `lbcHasLLM() -> boolean`; settings keys `responseLength` (4096), `styleGuide` (default text), `styleGuideVersion` (1), `styleGuideEdited` (false), `characterLayout` ('condensed').

- [ ] **Step 1: Build the harness and a failing isolation scenario** `isolation`: click Fill fields-equivalent existing action (Simple Generate) with a stub reply; assert the recorded request has exactly 2 messages (`system`, `user`), and none of: persona text, card description, chat message text, lorebook marker word, main prompt text, post-history text.
- [ ] **Step 2:** `python3 tests/e2e/run.py isolation` → FAIL (request contains card/persona/chat).
- [ ] **Step 3: Implement.** `lbcGen` uses `SillyTavern.getContext().generateRaw` (fallback `scriptModule.generateRaw`), `responseLength: lbcSettings.responseLength || null`, keeps the `_lbcOwnGeneration` flag. Replace `genQuiet` checks with `lbcHasLLM()`. Each call site picks `system`: lore-writing → `lbcLoreSystem()`, JSON calls → `DATA_GUIDE`, field calls → `FIELD_GUIDE`. Settings panel: number input (response length), select (character layout), textarea (style guide) + Restore default; on load, if `!styleGuideEdited && styleGuideVersion < STYLE_GUIDE_VERSION` replace text, if edited and older show one toastr notice.
- [ ] **Step 4:** `python3 tests/e2e/run.py isolation` → PASS; `node --test tests/` → PASS; `node --check` OK.
- [ ] **Step 5: Commit** — "Isolate generation via generateRaw; add style-guide and response-length settings; e2e harness".

### Task 5: Lore-writing calls reply in tagged blocks

**Files:**
- Modify: `index.js` (PROMPTS: `simpleGenerate`, `advancedGenerate`, `generateSingleEntry`, `generateFromParents`, `regenerateEntry`, `expandEntries`, `expandSpecificCategory`, `lorebookFromLore`, `mergeLorebooks`, `mergePair`; their callers; context builders `getExistingEntriesBlock`, `getExistingEntriesSummary`, `buildParentsBlock`, `buildMergeSourceBlock`, `lbcFLSourceBlock`, merge-pair block builder)
- Modify: `tests/e2e/run.py` (scenarios)

**Interfaces:**
- Consumes: `parseBlocks`, `wrapForContext` (Task 1); `deriveSettings`, `estTokens` (Task 2); `lbcGen`, `lbcLoreSystem` (Task 4)
- Produces: `blocksToEntries(blocks: Block[]) -> Entry[]` (normalizeEntry + deriveSettings, tracking always-on tokens and per-tier index across the existing book); `lbcReportParse(parsed) -> string` status suffix ("N entries, M incomplete skipped").

- [ ] **Step 1: Failing e2e scenarios** `generate` (stub reply: 1 `<lore>` + 1 `<npc>` + `<book>`, fenced; assert 2 entries, Location order 560 / position 0, Character content starts `<npc name=`, world name set from `<book>`), `expand` (existing legacy entry is sent wrapped `<entry title="…">`), `merge-pairs` (`pair="0"` maps to the right pair), `truncated` (status shows `1 incomplete`).
- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3: Implement.** Prompts keep their task text (counts, categories, modes) but drop JSON field lists, order/position numbers and "detailed" wording; the format comes from the system message. Merge-pair caller matches blocks by `pair`; a pair without a block keeps both entries (existing behaviour).
- [ ] **Step 4:** run e2e scenarios + `node --test tests/` → PASS.
- [ ] **Step 5: Commit** — "Lore-writing calls use tagged replies and standard context blocks".

### Task 6: Improve, LLM Edit, Convert to standard

**Files:**
- Modify: `index.js` (`enhanceEntry` prompt → `improveEntry`; `doEnhanceEntry` → `doImproveEntry`; `doLLMEditEntry`; new `doConvertEntries(idxs)`, `lbcShowConvertModal(results)`; Entries tab button "Convert to standard"; UI label ✨ "Improve")
- Modify: `tests/e2e/run.py`

**Interfaces:**
- Consumes: Tasks 1, 2, 4; existing diff helpers used by `lbcShowLLMEditModal`
- Produces: `doImproveEntry(idx) -> {changes}`; `doLLMEditEntry(idx, instruction) -> changes` (now from one block, keys only: `comment`, `key`, `keysecondary`, `content`); `doConvertEntries(idxs: number[], batch = 6) -> [{idx, before, after}]` matched by `ref`.

- [ ] **Step 1: Failing e2e scenarios** `improve` (bloated 900-token legacy Location + stub block of ~150 tokens → content replaced, settings unchanged), `llm-edit` (diff modal shows old/new content; Apply writes it; `order` untouched), `convert` (3 legacy entries, batch reply with `ref` 0–2 in shuffled order → modal lists 3, unticking one leaves it unchanged).
- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3: Implement.** Improve task text: "rewrite into the standard within this category's target (`targetFor`), keep every fact, fill missing layout sections, may shorten". Convert sends `<entry title ref="N">` per source entry; only selected entries (or all `!isStandardContent`) are sent.
- [ ] **Step 4:** run → PASS.
- [ ] **Step 5: Commit** — "Add Improve and Convert to standard; LLM Edit returns whole blocks".

### Task 7: Fill fields

**Files:**
- Modify: `index.js` (remove `doGenerateAllFields`, `doReconstructWorld`, their buttons and strings; add `doFillFields({ overwrite })`, `lbcShowFillModal(proposals)`, `lbcEntriesDigest(budgetTokens, categories|null) -> string`; `doGenerateField` / `doEnhanceField` / `doAddMoreField` include `lbcEntriesDigest(2000, FIELD_SOURCES[key])`; prompts `generateField`, `enhanceField`, `addMoreField`, `fillFields`)
- Modify: `tests/e2e/run.py`

**Interfaces:**
- Consumes: Tasks 2, 4
- Produces: `FIELD_SOURCES` map (spec §7); `doFillFields({overwrite:boolean}) -> [{field, old, new}]`.

- [ ] **Step 1: Failing e2e scenarios** `fill-from-entries` (book of 5 entries, one 3000-token Core Rule, `geography` pre-filled, `tone` locked; stub JSON fills all → modal lists only empty, unlocked fields; prompt contains the Core Rule's full text, not 150 chars; nothing applied until Apply), `fill-overwrite` (checkbox on → `geography` listed, `tone` still not), `fill-from-idea` (no entries → idea used), `field-dice-uses-entries` (🎲 Geography prompt contains a Location entry's text).
- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3: Implement.** Digest order: Core Rule, Core Concept, Faction, Organization, Location, Magic / Technology, Event / History, rest; full content until the budget (default 12000 for Fill fields), then `[truncated]` marker; ✨ field cap: current length × 1.5.
- [ ] **Step 4:** run → PASS.
- [ ] **Step 5: Commit** — "Replace Generate All / Reconstruct with reviewed Fill fields; field tools read entries".

### Task 8: Remove the {{user}} role

**Files:**
- Modify: `index.js` (state keys, `USER_ROLES`, `getUserRoleText`, Overview section + handler at the `__role__` chip, `{{USER_ROLE}}` lines, strings `userRoleLabel`, `roleDetails*`)
- Modify: `tests/e2e/run.py`

**Interfaces:** none new.

- [ ] **Step 1: Failing check:** `grep -nE "userRole|USER_ROLE|__role__" index.js` returns lines; e2e `no-role` asserts the Overview tab has no role section and no request body contains `USER ROLE`.
- [ ] **Step 2:** confirm both fail.
- [ ] **Step 3: Implement** deletions; `window.LorebookCreator.getData()` simply lacks the keys.
- [ ] **Step 4:** grep returns nothing; `python3 tests/e2e/run.py no-role isolation generate` → PASS.
- [ ] **Step 5: Commit** — "Remove the user role; books are persona-agnostic".

### Task 9: Translation safety, version, README, full run

**Files:**
- Modify: `index.js` (`translateEntryIfNeeded`, `translateEntriesIfNeeded` use `mapInnerText`; version strings), `manifest.json` (`"version": "1.17.0"`), `README.md`
- Modify: `tests/e2e/run.py`

- [ ] **Step 1: Failing e2e scenario** `translation keeps tags` (stub Chat Translation `translate` to uppercase; generate → displayed content tags lowercase `<lore name=`, exported JSON content equals untranslated original).
- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3: Implement**; bump versions; README: remove "Your place in the world" and role rows, add sections for the entry standard, style guide settings, Improve, Convert, Fill fields, isolation (incl. Text Completion note), new Audit checks, 1.17.0 history.
- [ ] **Step 4:** `node --test tests/` and `python3 tests/e2e/run.py all` → PASS; `node --check`; `python3 -c "import json;json.load(open('manifest.json'))"`.
- [ ] **Step 5: Commit** — "1.17.0: translation keeps tags; docs and version".

### Task 10: NPC Forge 0.3.1 — pass `<lore>` through

**Files (repo `jrmoontech/SillyTavern-NPC-Forge`, branch `feature/lore-passthrough`):**
- Modify: `logic.js` (add `isPassThroughBlock(body: string) -> boolean`: whole body is one closed `<npc>` or `<lore>` block), `index.js` (setting-reference builder ~line 311 uses it), `schema.js` (`DEFAULT_SYSTEM_PROMPT` rule names `<entry>`, `<npc>` or `<lore>`; previous text added to `LEGACY_DEFAULTS` so unedited prompts upgrade), `manifest.json` 0.3.1, `README.md` note
- Create: `tests/logic.test.mjs`

- [ ] **Step 1: Failing tests:** `lore block passes through`, `npc block passes through`, `unclosed lore is wrapped`, `plain text is wrapped`, `system prompt mentions lore`, `old system prompt is a legacy default`.
- [ ] **Step 2:** `node --test tests/` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4:** run → PASS; `node --check` on each module.
- [ ] **Step 5: Commit** and push both branches (`git -c push.negotiate=true push -u origin <branch>`).
