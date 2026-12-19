import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
    ORDER_TIERS, TIER_STEP, GENERIC_KEYS, OPT, TOKEN_TARGETS,
    estTokens, entryTokens, tierFor, targetFor, deriveSettings, standardIssues,
} from '../lib/wiring.js';

const E = (o) => Object.assign({ comment: 'X', key: ['xylophone'], keysecondary: [], content: 'short text', category: 'Location' }, o);
const words = (n) => Array.from({ length: n }, () => 'lorem').join(' '); // ~1.5 tokens per word

test('tables carried over from index.js', () => {
    assert.equal(ORDER_TIERS['Core Rule'], 1000);
    assert.equal(ORDER_TIERS['Location'], 560);
    assert.equal(TIER_STEP, 10);
    assert.ok(GENERIC_KEYS.includes('city'));
    assert.equal(OPT.bigEntryTokens, 700);
    assert.equal(OPT.constantBudget, 1200);
    assert.equal(OPT.shortKeyLen, 4);
});

test('token targets follow the spec', () => {
    assert.deepEqual(TOKEN_TARGETS['Core Rule'], [40, 150]);
    assert.deepEqual(TOKEN_TARGETS['Location'], [80, 250]);
    assert.deepEqual(TOKEN_TARGETS['RP Prompt'], [30, 100]);
    assert.deepEqual(targetFor('Character'), [150, 300]);
    assert.deepEqual(targetFor('Character', 'full'), [400, 700]);
    assert.deepEqual(targetFor('My Custom Thing'), [80, 200]);
});

test('derive: Location', () => {
    const s = deriveSettings(E({}), { alwaysOnTokens: 0, indexInTier: 0 });
    assert.equal(s.order, 560);
    assert.equal(s.position, 0);
    assert.equal(s.constant, false);
    assert.equal(s.depth, 4);
});

test('derive: RP Prompt position 1', () => {
    assert.equal(deriveSettings(E({ category: 'RP Prompt' }), { alwaysOnTokens: 0, indexInTier: 0 }).position, 1);
});

test('derive: custom category uses Supplementary tier (100)', () => {
    assert.equal(tierFor('Spaceship Classes'), 100);
    assert.equal(deriveSettings(E({ category: 'Spaceship Classes' }), { alwaysOnTokens: 0, indexInTier: 0 }).order, 100);
});

test('derive: indexInTier spaces order by 10, floor 10', () => {
    assert.equal(deriveSettings(E({}), { alwaysOnTokens: 0, indexInTier: 2 }).order, 540);
    assert.equal(deriveSettings(E({ category: 'Supplementary' }), { alwaysOnTokens: 0, indexInTier: 50 }).order, 10);
});

test('derive: always honoured only for Core Rule and within budget', () => {
    const rule = E({ category: 'Core Rule', always: true, content: words(130) });
    const tok = entryTokens(rule);
    assert.ok(tok > 150 && tok < 300, 'fixture size ' + tok);
    const over = deriveSettings(rule, { alwaysOnTokens: 1100, indexInTier: 0 });
    assert.equal(over.constant, false);
    const ok = deriveSettings(rule, { alwaysOnTokens: 0, indexInTier: 0 });
    assert.equal(ok.constant, true);
    assert.equal(ok.preventRecursion, true);
    assert.equal(deriveSettings(E({ category: 'Faction', always: true }), { alwaysOnTokens: 0, indexInTier: 0 }).constant, false);
    assert.equal(deriveSettings(E({ category: 'Core Rule' }), { alwaysOnTokens: 0, indexInTier: 0 }).constant, false);
});

test('derive: selective iff secondary keys', () => {
    assert.equal(deriveSettings(E({ keysecondary: ['harbor'] }), { alwaysOnTokens: 0, indexInTier: 0 }).selective, true);
    assert.equal(deriveSettings(E({}), { alwaysOnTokens: 0, indexInTier: 0 }).selective, false);
});

test('derive: matchWholeWords when a key is 4 chars or less', () => {
    assert.equal(deriveSettings(E({ key: ['Mara', 'Quillon'] }), { alwaysOnTokens: 0, indexInTier: 0 }).matchWholeWords, true);
    assert.equal(deriveSettings(E({ key: ['Quillon'] }), { alwaysOnTokens: 0, indexInTier: 0 }).matchWholeWords, null);
});

test('derive: preventRecursion over 700 tokens', () => {
    assert.equal(deriveSettings(E({ content: words(600) }), { alwaysOnTokens: 0, indexInTier: 0 }).preventRecursion, true);
    assert.equal(deriveSettings(E({}), { alwaysOnTokens: 0, indexInTier: 0 }).preventRecursion, false);
});

test('derive: never position 4', () => {
    for (const cat of Object.keys(ORDER_TIERS).concat(['Custom'])) {
        assert.notEqual(deriveSettings(E({ category: cat, always: true }), { alwaysOnTokens: 0, indexInTier: 0 }).position, 4, cat);
    }
});

test('issues: user_specific flags {{user}} and second person outside RP Prompt', () => {
    const a = standardIssues([E({ content: '<lore name="X" type="Location">\n{{user}} lives here.\n</lore>' })]);
    assert.equal(a.filter((i) => i.type === 'user_specific').length, 1);
    assert.equal(a.find((i) => i.type === 'user_specific').sev, 'warn');
    const b = standardIssues([E({ content: '<lore name="X" type="Location">\nYou see a harbor.\n</lore>' })]);
    assert.equal(b.filter((i) => i.type === 'user_specific').length, 1);
    const c = standardIssues([E({ category: 'RP Prompt', content: 'You wake up. {{user}} stirs.' })]);
    assert.equal(c.filter((i) => i.type === 'user_specific').length, 0);
});

test('issues: second person inside quoted dialogue is fine', () => {
    const a = standardIssues([E({ category: 'Character', content: '<npc name="M">\nMara says "You will pay for that."\n</npc>' })]);
    assert.equal(a.filter((i) => i.type === 'user_specific').length, 0);
});

test('issues: nonstandard_format is one aggregated info line', () => {
    const a = standardIssues([E({ content: 'plain' }), E({ content: '[W++ stuff]' }), E({ content: '<lore name="X" type="Location">\nok\n</lore>' })]);
    const ns = a.filter((i) => i.type === 'nonstandard_format');
    assert.equal(ns.length, 1);
    assert.equal(ns[0].sev, 'info');
    assert.equal(ns[0].idx, null);
    assert.match(ns[0].msg, /^2 entries/);
});

test('issues: over_target info for an oversized Location', () => {
    const a = standardIssues([E({ content: '<lore name="X" type="Location">\n' + words(300) + '\n</lore>' })]);
    const o = a.filter((i) => i.type === 'over_target');
    assert.equal(o.length, 1);
    assert.equal(o[0].sev, 'info');
    assert.equal(o[0].idx, 0);
});

test('issues: full-layout character judged against the full target', () => {
    const full = '<npc name="M">\n## Overview\n' + words(300) + '\n</npc>';
    assert.equal(standardIssues([E({ category: 'Character', content: full })]).filter((i) => i.type === 'over_target').length, 0);
});

test('estTokens matches the old formula', () => {
    assert.equal(estTokens('abcd'), 1);
    assert.equal(estTokens(''), 0);
    assert.equal(estTokens('ééé'), Math.ceil(3 / 2.2));
});
