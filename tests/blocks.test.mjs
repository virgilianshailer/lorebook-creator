import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
    attrText, parseAttrs, parseBlocks, isStandardContent, wrapForContext, buildBlock, mapInnerText,
} from '../lib/blocks.js';

test('parses fenced and chatty replies', () => {
    const reply = 'Sure! Here is your lorebook:\n```xml\n' +
        '<book name="X">desc</book>\n' +
        '<lore name="Ashfall Docks" type="Location" keys="ashfall docks, the docks">\n*Hook.*\n- **Controlled by:** Brine Compact\n</lore>\n' +
        '<npc name="Mara Quill" keys="mara, quill">\n*A rookie.*\n</npc>\n' +
        '```\nLet me know if you want more!';
    const r = parseBlocks(reply);
    assert.equal(r.blocks.length, 2);
    assert.deepEqual(r.book, { name: 'X', description: 'desc' });
    assert.equal(r.incomplete, 0);
    assert.equal(r.blocks[0].tag, 'lore');
    assert.equal(r.blocks[0].name, 'Ashfall Docks');
    assert.equal(r.blocks[0].type, 'Location');
    assert.deepEqual(r.blocks[0].keys, ['ashfall docks', 'the docks']);
    assert.equal(r.blocks[0].content, '<lore name="Ashfall Docks" type="Location">\n*Hook.*\n- **Controlled by:** Brine Compact\n</lore>');
    assert.equal(r.blocks[1].tag, 'npc');
    assert.equal(r.blocks[1].type, 'Character');
});

test('drops and counts a truncated final block', () => {
    const r = parseBlocks('<lore name="A" type="Location">\nfine\n</lore>\n<lore name="B" type="Item / Artifact">\nhalf writ');
    assert.equal(r.blocks.length, 1);
    assert.equal(r.blocks[0].name, 'A');
    assert.equal(r.incomplete, 1);
});

test('survives awkward names and inner angle brackets', () => {
    const inner = 'A → B is <3 and <b>x</b>. Not a tag: < lore.';
    const r = parseBlocks('<lore name="The &quot;Red&quot; &amp; Black" type="Faction">\n' + inner + '\n</lore>');
    assert.equal(r.blocks.length, 1);
    assert.equal(r.blocks[0].name, 'The "Red" & Black');
    assert.ok(r.blocks[0].content.includes(inner));
    assert.ok(r.blocks[0].content.startsWith('<lore name="The &quot;Red&quot; &amp; Black" type="Faction">'));
});

test('a nested entry tag inside content does not split the block', () => {
    const r = parseBlocks('<lore name="A" type="Location">\n<entry title="old">x</entry>\nmore\n</lore>');
    assert.equal(r.blocks.length, 1);
    assert.ok(r.blocks[0].content.includes('more'));
});

test('tag decides character category', () => {
    const a = parseBlocks('<npc name="Mara" type="Location">\nx\n</npc>').blocks[0];
    assert.equal(a.type, 'Character');
    assert.equal(a.content, '<npc name="Mara">\nx\n</npc>');
    const b = parseBlocks('<lore name="Nolan" type="Character">\ny\n</lore>').blocks[0];
    assert.equal(b.tag, 'npc');
    assert.equal(b.type, 'Character');
    assert.equal(b.content, '<npc name="Nolan">\ny\n</npc>');
});

test('keys parsed from comma list', () => {
    const b = parseBlocks('<lore name="A" type="Item / Artifact" keys="a, b ,,c" secondary=" d ">\nz\n</lore>').blocks[0];
    assert.deepEqual(b.keys, ['a', 'b', 'c']);
    assert.deepEqual(b.secondary, ['d']);
});

test('meta attributes stripped from stored content', () => {
    const b = parseBlocks('<lore name="A" type="Core Rule" keys="k" secondary="s" always="true" pair="2" ref="5">\nz\n</lore>').blocks[0];
    assert.equal(b.always, true);
    assert.equal(b.pair, 2);
    assert.equal(b.ref, 5);
    assert.equal(b.content, '<lore name="A" type="Core Rule">\nz\n</lore>');
});

test('missing type on lore falls back to empty string', () => {
    const b = parseBlocks('<lore name="A">\nz\n</lore>').blocks[0];
    assert.equal(b.type, '');
});

test('isStandardContent', () => {
    assert.equal(isStandardContent('<npc name="A">\nx\n</npc>'), true);
    assert.equal(isStandardContent('  <lore name="A" type="Location">\nx\n</lore>\n'), true);
    assert.equal(isStandardContent('<lore name="A" type="Location">\nx'), false);
    assert.equal(isStandardContent('[Name: A]'), false);
    assert.equal(isStandardContent('<npc name="A">x</npc>\ntrailing'), false);
});

test('wrapForContext passes standard and wraps legacy', () => {
    const std = '<lore name="A" type="Location">\nx\n</lore>';
    assert.equal(wrapForContext({ comment: 'A', content: std }), std);
    assert.equal(wrapForContext({ comment: 'Old "one"', content: 'plain text' }), '<entry title="Old &quot;one&quot;">\nplain text\n</entry>');
});

test('buildBlock and attr helpers', () => {
    assert.equal(buildBlock('npc', 'A & B', null, '\nhi\n'), '<npc name="A &amp; B">\nhi\n</npc>');
    assert.equal(buildBlock('lore', 'X', 'Location', 'y'), '<lore name="X" type="Location">\ny\n</lore>');
    assert.equal(attrText('<"&>'), '&lt;&quot;&amp;&gt;');
    assert.deepEqual(parseAttrs(' name="a &amp; b" type=\'c\''), { name: 'a & b', type: 'c' });
});

test('mapInnerText leaves tags alone', async () => {
    const out = await mapInnerText('<lore name="a" type="Location">\nhello world\n</lore>', async (s) => s.toUpperCase());
    assert.equal(out, '<lore name="a" type="Location">\nHELLO WORLD\n</lore>');
    assert.equal(await mapInnerText('plain', async (s) => s.toUpperCase()), 'PLAIN');
});

// ---- final-review fixes ----
import { pickBlock } from '../lib/blocks.js';

test('dotted capital I does not shift the close tag (I4)', () => {
    const inner = '*İstanbul İİİİ harbor.*';
    const r = parseBlocks('<lore name="İzmir" type="Location">\n' + inner + '\n</lore>');
    assert.equal(r.blocks.length, 1);
    assert.equal(r.blocks[0].content, '<lore name="İzmir" type="Location">\n' + inner + '\n</lore>');
});

test('reasoning sections are ignored (I1)', () => {
    const r = parseBlocks('<think>draft: <lore name="Draft" type="Location">\nx\n</lore></think>\n<lore name="Real" type="Location">\ny\n</lore>');
    assert.deepEqual(r.blocks.map((b) => b.name), ['Real']);
    const t = parseBlocks('<thinking>a <npc name="D">\nz\n</npc></thinking><reasoning><npc name="E">\nq\n</npc></reasoning><npc name="R">\nok\n</npc>');
    assert.deepEqual(t.blocks.map((b) => b.name), ['R']);
});

test('missing keys / secondary are null, empty ones are [] (I2)', () => {
    const a = parseBlocks('<lore name="A" type="Location">\nz\n</lore>').blocks[0];
    assert.equal(a.keys, null);
    assert.equal(a.secondary, null);
    const b = parseBlocks('<lore name="A" type="Location" keys="" secondary="">\nz\n</lore>').blocks[0];
    assert.deepEqual(b.keys, []);
    assert.deepEqual(b.secondary, []);
});

test('pickBlock prefers the target name, skips echoed context, else the last block (I1)', () => {
    const blocks = parseBlocks('<lore name="Parent" type="Faction">\nP\n</lore>\n<lore name="Child" type="Faction">\nC\n</lore>').blocks;
    const parentContent = '<lore name="Parent" type="Faction">\nP\n</lore>';
    assert.equal(pickBlock(blocks, { name: 'child' }).name, 'Child');
    assert.equal(pickBlock(blocks, { exclude: [parentContent] }).name, 'Child');
    assert.equal(pickBlock(blocks, {}).name, 'Child');
    assert.equal(pickBlock(blocks.slice(0, 1), { exclude: [parentContent] }), null);
    assert.equal(pickBlock([], {}), null);
});

test('isStandardContent with dotted capital I (I4)', () => {
    assert.equal(isStandardContent('<lore name="İzmir" type="Location">\nİİİ\n</lore>'), true);
    assert.equal(isStandardContent('<npc name="İ">\nx\n</npc>\n<npc name="B">\ny\n</npc>'), false);
});

import { innerOf } from '../lib/blocks.js';
test('innerOf returns the text inside a standard block, else the whole text', () => {
    assert.equal(innerOf('<lore name="A" type="Location">\n*x*\n- y\n</lore>'), '*x*\n- y');
    assert.equal(innerOf('plain'), 'plain');
});
