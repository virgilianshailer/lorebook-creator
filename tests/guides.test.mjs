import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
    STYLE_GUIDE_VERSION, DEFAULT_STYLE_GUIDE, DATA_GUIDE, FIELD_GUIDE, NPC_LAYOUTS, REPLY_FORMAT, buildLoreSystem,
} from '../lib/guides.js';

test('layouts verbatim from NPC Forge', () => {
    assert.ok(NPC_LAYOUTS.condensed.startsWith('<npc name="{Full name}">\n*{One sentence:'));
    assert.ok(NPC_LAYOUTS.condensed.includes('- **Secrets:** {1–2 sentences, narrator only}'));
    assert.ok(NPC_LAYOUTS.condensed.endsWith('</npc>'));
    assert.ok(NPC_LAYOUTS.full.includes('### Voice & Mannerisms'));
    assert.ok(NPC_LAYOUTS.full.includes('- **{First name} → {Other character}:** {relationship, shared history, current status}'));
});

test('guide forbids user-specific content', () => {
    assert.match(DEFAULT_STYLE_GUIDE, /\{\{user\}\}/);
    assert.match(DEFAULT_STYLE_GUIDE, /second person/i);
    assert.match(DEFAULT_STYLE_GUIDE, /persona/i);
});

test('guide never teaches position 4 or W++', () => {
    for (const s of [DEFAULT_STYLE_GUIDE, REPLY_FORMAT, buildLoreSystem(DEFAULT_STYLE_GUIDE, 'condensed')]) {
        assert.doesNotMatch(s, /position 4/i);
        assert.doesNotMatch(s, /\[ \]/);
        assert.doesNotMatch(s, /use \[/i);
    }
});

test('guide names all three block kinds as covering only their own subject', () => {
    assert.match(DEFAULT_STYLE_GUIDE, /<npc>/);
    assert.match(DEFAULT_STYLE_GUIDE, /<lore>/);
    assert.match(DEFAULT_STYLE_GUIDE, /<entry>/);
    assert.match(DEFAULT_STYLE_GUIDE, /only its own subject/i);
});

test('system includes chosen layout only', () => {
    const c = buildLoreSystem(DEFAULT_STYLE_GUIDE, 'condensed');
    assert.ok(c.includes(NPC_LAYOUTS.condensed));
    assert.ok(!c.includes('## Appearance'));
    const f = buildLoreSystem(DEFAULT_STYLE_GUIDE, 'full');
    assert.ok(f.includes(NPC_LAYOUTS.full));
});

test('system lists targets and generic keys', () => {
    const s = buildLoreSystem(DEFAULT_STYLE_GUIDE, 'condensed');
    assert.ok(s.includes('Location: 80–250'));
    assert.ok(s.includes('Character: 150–300'));
    assert.ok(buildLoreSystem(DEFAULT_STYLE_GUIDE, 'full').includes('Character: 400–700'));
    assert.ok(s.includes('city'));
});

test('system carries the reply format with metadata attributes', () => {
    const s = buildLoreSystem(DEFAULT_STYLE_GUIDE, 'condensed');
    assert.ok(s.includes(REPLY_FORMAT));
    for (const a of ['keys=', 'secondary=', 'always=', '<book']) assert.ok(REPLY_FORMAT.includes(a), a);
});

test('a user-edited guide replaces the default but keeps format, targets and layout', () => {
    const s = buildLoreSystem('MY RULES', 'condensed');
    assert.ok(s.startsWith('MY RULES'));
    assert.ok(!s.includes(DEFAULT_STYLE_GUIDE));
    assert.ok(s.includes(REPLY_FORMAT));
    assert.ok(s.includes(NPC_LAYOUTS.condensed));
});

test('data and field guides are short and persona-safe', () => {
    assert.equal(typeof STYLE_GUIDE_VERSION, 'number');
    assert.match(DATA_GUIDE, /JSON/);
    assert.match(FIELD_GUIDE, /\{\{user\}\}/);
    assert.ok(DATA_GUIDE.length < 800 && FIELD_GUIDE.length < 1200);
});
