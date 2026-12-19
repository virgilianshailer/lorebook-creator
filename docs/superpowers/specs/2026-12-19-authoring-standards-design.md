# LoreBook Creator: authoring standards, isolated generation, edit/expand — design

Date: 2026-12-19 · Branch: `feature/authoring-standards` · Base: v1.16.0 (`9ab0e38`)

## Intent

LoreBook Creator should produce and maintain lorebooks that are **token-efficient, correctly wired, persona-agnostic, and written in the XML-wrapped Markdown standard shared with NPC Forge**, so books full of character profiles stay unambiguous when many entries fire at once. Today it does the opposite in several places: its prompts push for "longer, artistic" text, mis-teach World Info positions, ask for W++-style `[ ]` blocks, assume a {{user}} role, and every call carries the user's live chat context.

## Goals

1. Every LLM call sends only the extension's own instructions and task — no character card, persona, chat history, World Info, Author's Note, main prompt or post-history instructions.
2. One shared, editable **style guide** governs every lore-writing call: format, token targets, keywords, recursion, persona-agnosticism, what to avoid.
3. Entry `content` uses a single standard: characters as `<npc name="…">` blocks (NPC Forge layout), everything else as `<lore name="…" type="…">` blocks, Markdown inside.
4. Editing and expanding existing books works in that standard, including converting older entries with review.
5. One **Fill fields** action derives the Overview / World / Lore fields from an existing book, with review before anything changes.
6. The {{user}} role is removed; books are persona-agnostic by design.

## Non-goals

- The exported file format does not change: it stays SillyTavern World Info JSON. `content` simply holds the tagged Markdown.
- No automatic conversion of existing entries. Conversion only happens when the user runs it and approves the diff.
- No changes to the Merge Workspace's pairing logic, the Optimizer's LLM stage logic, or the panel layout beyond what is listed here.
- No move to `SillyTavern.getContext()` across the whole codebase; only where this work touches it.

## Anti-goals (failure even if it "works")

- Any generation that still leaks the user's persona, card, chat or active lorebooks.
- Enhance / Improve that grows entries on every press.
- Generated entries that define {{user}} (appearance, role, rank, history, relationships) or address "you".
- Silent overwrites of user-written fields or entries.
- Breaking import/export round-trip or existing saved drafts.

## Approaches considered (reply format between model and extension)

- **A. JSON replies everywhere.** Smallest change, but long multi-line Markdown inside JSON strings is the commonest parse failure, and one bad escape loses a whole batch.
- **B. Tagged replies everywhere.** Robust for Markdown and per-entry failure, but forces small structured calls (category assignments, optimizer patches) into an awkward format.
- **C. Mixed (chosen by the user).** Tagged replies for calls that write lore; JSON for small structured-data calls. Each call gets the format it suits.

## Design

### 1. Isolated generation

- Replace `lbcGenQuiet(prompt)` with `lbcGen({ system, prompt, responseLength })`, calling SillyTavern's `generateRaw({ systemPrompt, prompt, responseLength })` (from `SillyTavern.getContext()`, falling back to the `script.js` import). `generateRaw` builds its request from those two parts only and runs no World Info scan.
- On Text Completion, SillyTavern still applies the user's instruct template formatting — formatting only, no card/persona/chat content. Documented in README.
- New setting **Response length for LoreBook Creator calls** (default 4096 tokens; 0 = use the connection preset). *Builder's call:* RP presets are often 300–800 tokens, which truncates batch generation today.
- All "CRITICAL: IGNORE any existing user persona…" lines are removed from prompts; they are no longer needed.
- The `_lbcOwnGeneration` flag stays (other extensions may read it).

### 2. Style guide (system message)

A single text, `LBC_STYLE_GUIDE`, sent as `system` on every lore-writing call (and a short variant for field calls). Editable in the extension's settings with **Restore default**. Stored with a version stamp: if the user never edited it, a newer default replaces it on update; if edited, it is kept and a one-time notice points to Restore default.

Contents (default text written by the builder, following these rules):

- **Format.** Characters: one `<npc name="Full Name">` block in the character layout (§4). Everything else: one `<lore name="Exact Name" type="Category">` block. Inside `<lore>`: an italic one-sentence hook line; facts as `- **Label:** value` bullets; prose paragraphs start with the entry's name, never a pronoun; `##` headings only when the entry exceeds ~200 tokens.
- **Token targets per category** (also used by the Audit, §8): Core Rule 40–150 · Core Concept 100–250 · Character (Condensed) 150–300, (Full) 400–700 · Faction / Organization 120–300 · Location 80–250 · Item / Artifact 60–150 · Event / History 80–200 · Magic / Technology 120–300 · Creature / Species 80–200 · Culture / Custom 80–200 · Lore / Legend 80–200 · RP Prompt 30–100 · Supplementary 50–150. Custom categories: 80–200.
- **Efficiency.** State each fact once in the whole book; refer to other entities by their exact entry name instead of re-describing them. No restating the world premise. No meta lines ("This entry describes…"). No stacked adjectives or purple prose; concrete, usable details only.
- **Keywords.** 2–5 primary keys: the name, its short forms, aliases and distinctive plural/possessive forms. Never generic words (shares `LBC_GENERIC_KEYS`). Secondary keys only to narrow a broad primary key.
- **Recursion.** Mention other entities by exact name only when the link matters, because names are keys and recursive scanning will pull those entries in.
- **Persona-agnostic.** Never define {{user}}: no appearance, background, role, rank, possessions or relationships. No second person ("you") outside RP Prompt entries. Do not use {{user}} or {{char}} macros in new text; preserve existing ones when editing.
- **Avoid.** Code fences, preambles, commentary outside the blocks, W++ / `[ ]` blocks, contradictions with entries given as canon.

### 3. Extension-set entry settings

The model now supplies only **name, category, keys, secondary keys and content** (plus an optional `always="true"` hint, honoured only for Core Rule). A new `lbcDeriveSettings(entry)` sets everything else, using the existing Audit tables so generator and Audit agree:

- `order`: `LBC_ORDER_TIERS[category]` (custom categories → Supplementary tier), spaced by `LBC_TIER_STEP` in creation order.
- `position`: 0 (before character definitions) for all lore; RP Prompt → 1 (after character definitions). No generated entry uses position 4 (@Depth) — the old prompts called it "system prompt", which it is not.
- `constant`: only Core Rule entries with `always="true"`, and only while total always-on tokens stay within `LBC_OPT.constantBudget`; otherwise the entry stays keyed and the status line says so.
- `selective`: true iff secondary keys exist. `matchWholeWords`: true when any key is ≤ `LBC_OPT.shortKeyLen` characters.
- `preventRecursion`: true for constant entries and for entries over `LBC_OPT.bigEntryTokens`.
- Applies to **newly generated or regenerated** entries only. Imported entries keep their settings until the user runs Auto-Fix (which uses the same function).

### 4. Entry content standard

- **Characters** (`category = Character`): `<npc name="Full Name">` … `</npc>`, using NPC Forge's **Full** and **Condensed** layouts verbatim (hook line, Overview, Appearance, Abilities, Personality / Voice & Mannerisms, Background, Goals, Secrets *narrator only*, Relationships as `**A → B:**`). Relationship lines name both parties; never {{user}}. A new setting **Character layout** (Condensed / Full) picks the default for generated characters — **default Condensed** (user's decision); Full is used only when the user picks it, globally or for one entry in the per-entry editor. Layout text is taken from the NPC Forge source in the user's GitHub (`SillyTavern-NPC-Forge`, `schema.js`), not reconstructed.
- **Everything else:** `<lore name="Exact Name" type="Category">` … `</lore>`.
- The `name` attribute equals the entry title (`comment`). Quotes inside names are written `&quot;`.

### 5. Reply formats (approach C)

**Tagged replies** for: simple generate, advanced generate, single entry, from parents, regenerate, Improve (was Enhance) entry, expand (+N, per category), build from lore, full merge, merge pairs, LLM Edit, Convert.

The model writes each entry as its content block with metadata as extra attributes:

```
<lore name="Ashfall Docks" type="Location" keys="ashfall docks, the docks, ashfall" secondary="">
*Ashfall Docks is the salvage port where the divers' guilds settle debts.*
- **Controlled by:** Brine Compact
...
</lore>
<npc name="Mara Quill" keys="mara, quill, mara quill" secondary="">
...
</npc>
```

- The parser (`lbcParseBlocks`) strips preambles and code fences, extracts every top-level `<npc …>…</npc>` / `<lore …>…</lore>`, reads attributes, and stores the content with only `name` (and `type` for lore) left on the opening tag. Extra per-call attributes: `pair="N"` (merge pairs), `ref="N"` (Convert / Improve, to map back to the source entry), `always="true"`, and a top-level `<book name="…">description</book>` block for calls that also name the world.
- A block cut off by Stop or length is dropped; the status line reports "N entries parsed, M incomplete skipped". One malformed block never loses the others.
- Context sent *to* the model (existing entries, parents, merge sources) uses the same blocks: `<npc>` and `<lore>` entries go in as-is; older entries are wrapped exactly as NPC Forge wraps them, `<entry title="…">` … `</entry>`, with their text unchanged. The style guide tells the model that each `<npc>`, `<lore>` or `<entry>` block describes only its own subject.

**JSON replies stay** for: auto-categorize, Optimizer patches, merge analysis, Fill fields. Per-field 🎲 / ✨ / ➕ stay plain text.

### 6. Editing and expanding existing books

- **Improve** (replaces ✨ Enhance on entries): rewrites one entry into the standard format within its category's token target, fills missing layout sections, keeps every fact, never invents contradictions. It shrinks bloated entries as readily as it grows thin ones.
- **Regenerate**, **Expand (+N)**, **per-category add**, **Build from lore**, **Merge**: all produce standard blocks and receive existing entries as blocks.
- **LLM Edit**: the model returns the whole edited entry as one block; the existing before/after diff UI compares old vs new content and keys. Order/position/flags are no longer LLM-editable (manual or Auto-Fix).
- **Convert to standard** (new, Entries tab): runs on selected entries or all non-standard ones, in batches (default 6 per call, *builder's call*), and opens the same diff review with per-entry checkboxes. Settings and categories are untouched.
- Relationship sections are preserved through every rewrite.

### 7. Overview / World / Lore fields

- **Fill fields** replaces both *Generate All Fields* and *Reconstruct Fields*.
  - With entries present: derives fields from **full entry content** up to a budget (default ~12k tokens, *builder's call*), prioritized Core Rule → Core Concept → Faction / Organization → Location → Magic / Technology → Event / History → the rest; truncated entries are noted to the model.
  - Without entries: generates from the idea and filled fields (old Generate All behaviour).
  - Fills **empty fields only** by default; an "Also replace filled fields" checkbox widens it. Locked fields are never touched.
  - Results open in a review list with a checkbox per field (old → new) before applying.
  - Covers custom era text as well as the existing fields.
- **Per-field 🎲 / ✨ / ➕** also receive a digest of the entries relevant to that field (geography → Location; factions → Faction, Organization; magicSystem → Magic / Technology; history → Event / History; coreRules → Core Rule, Core Concept; others → all, truncated) so they stay consistent with an imported book.
- Field prompts drop "detailed, artistic, significantly longer"; ✨ becomes "tighten and clarify, add what is missing", capped to roughly the field's current length plus 50%.

### 8. Remove the {{user}} role

- Delete `userRole`, `userRoleDescription`, `USER_ROLES`, `getUserRoleText`, the Overview section, its prompt lines and Fill fields keys. Old drafts carrying these keys load fine; the keys are ignored and dropped on next save.
- Persona-agnostic rule lives in the style guide (§2).

### 9. Audit additions (report-only)

- `user_specific` (warn): content mentions {{user}} or addresses "you/your" outside RP Prompt entries.
- `nonstandard_format` (info): content not wrapped in `<npc>` / `<lore>` — points to Convert.
- `over_target` (info): entry above its category's token ceiling — points to Improve.

### 10. Compatibility, version, docs

- Version 1.17.0 in `manifest.json`, the header banner and `window.LorebookCreator.version`.
- Settings merge new defaults into old saves. Existing entries, drafts and exports keep working unchanged.
- Translation display mode keeps translating for reading only; export uses originals as today. Translating tagged content must not touch the tags (translate inner text only).
- README: remove the user-role feature, document the standard, style guide, Fill fields, Convert, Improve, isolation, new Audit checks, version history.

### 11. Companion change in NPC Forge (pending the user's decision)

NPC Forge 0.3.0 passes `<npc>` entries through unchanged and wraps everything else in `<entry title="…">` (`index.js`, setting-reference builder), and its system prompt names only `<entry>` and `<npc>` blocks. A `<lore>` entry from LoreBook Creator would therefore be double-wrapped. The companion change: pass complete `<lore>` blocks through as-is and add `<lore>` to the system prompt's block rule (unedited-default migration as in 0.3.0).

## Testing

- Node unit tests (in `tests/`, not loaded by SillyTavern): block parser (preambles, fences, truncation, quotes, nested Markdown), settings derivation, export round-trip, new Audit checks, old-draft migration.
- Load the extension in a real SillyTavern checkout with a stubbed model reply: generate, Improve, Convert, LLM Edit, Fill fields, export/import; confirm the outgoing request holds only the extension's system + user messages.
- `node --check` on `index.js`; `manifest.json` parses.

## Left to the builder

Exact style-guide wording; prompt wording per call; batch sizes and budgets marked *builder's call*; UI copy and placement of the new settings and buttons, following the panel's existing styles.
