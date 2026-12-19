/*
 * Tagged-block helpers for LoreBook Creator.
 *
 * Entry content standard (shared with NPC Forge):
 *   characters  → <npc name="Full Name"> … </npc>
 *   everything  → <lore name="Exact Name" type="Category"> … </lore>
 * with Markdown inside. Model replies use the same blocks, plus metadata
 * attributes (keys, secondary, always, pair, ref) that are read here and
 * stripped before the content is stored.
 */

const OPEN_RE = /<(npc|lore|book)\b([^>]*)>/gi;
const ANY_ENTRY_OPEN_RE = /<(?:npc|lore|book)\b[^>]*>/i;

export function attrText(s) {
    return String(s ?? '')
        .replace(/&/g, '&amp;')
        .replace(/"/g, '&quot;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;');
}

function unescapeAttr(s) {
    return String(s)
        .replace(/&quot;/g, '"')
        .replace(/&#39;|&apos;/g, "'")
        .replace(/&lt;/g, '<')
        .replace(/&gt;/g, '>')
        .replace(/&amp;/g, '&');
}

export function parseAttrs(s) {
    const out = {};
    const re = /([A-Za-z_][\w-]*)\s*=\s*(?:"([^"]*)"|'([^']*)')/g;
    let m;
    while ((m = re.exec(String(s || ''))) !== null) {
        out[m[1].toLowerCase()] = unescapeAttr(m[2] !== undefined ? m[2] : m[3]);
    }
    return out;
}

function splitList(s) {
    return String(s || '').split(',').map((x) => x.trim()).filter(Boolean);
}

function intOrNull(s) {
    if (s === undefined || s === null || s === '') return null;
    const n = parseInt(s, 10);
    return Number.isNaN(n) ? null : n;
}

export function buildBlock(tag, name, type, inner) {
    const typeAttr = (tag === 'lore' && type) ? ` type="${attrText(type)}"` : '';
    return `<${tag} name="${attrText(name)}"${typeAttr}>\n${String(inner ?? '').replace(/^\s*\n|\n\s*$/g, '').trim()}\n</${tag}>`;
}

/* Find the closing tag for a block opened at `from`. A new npc/lore/book opening
   before the close means this block was cut off. Searches the original string
   (never a lower-cased copy: some characters, like 'İ', change length). */
function findClose(text, tag, from) {
    const closeRe = new RegExp('</' + tag + '>', 'ig');
    closeRe.lastIndex = from;
    const cm = closeRe.exec(text);
    if (!cm) return -1;
    const nextOpen = text.slice(from).search(ANY_ENTRY_OPEN_RE);
    if (nextOpen !== -1 && from + nextOpen < cm.index) return -1;
    return cm.index;
}

const REASONING_RE = /<(think|thinking|reasoning)\b[^>]*>[\s\S]*?(?:<\/\1>|$)/gi;

function listOrNull(attrs, key) {
    return Object.prototype.hasOwnProperty.call(attrs, key) ? splitList(attrs[key]) : null;
}

export function parseBlocks(text) {
    const src = String(text || '').replace(REASONING_RE, '');
    const blocks = [];
    let book = null;
    let incomplete = 0;
    OPEN_RE.lastIndex = 0;
    let m;
    while ((m = OPEN_RE.exec(src)) !== null) {
        const tag = m[1].toLowerCase();
        const attrs = parseAttrs(m[2]);
        const innerStart = m.index + m[0].length;
        const closeAt = findClose(src, tag, innerStart);
        if (closeAt === -1) {
            if (tag !== 'book') incomplete++;
            continue; // the regex resumes after this opening tag
        }
        const inner = src.slice(innerStart, closeAt);
        OPEN_RE.lastIndex = closeAt + tag.length + 3;

        if (tag === 'book') {
            book = { name: (attrs.name || '').trim(), description: inner.trim() };
            continue;
        }

        let outTag = tag;
        let type = (attrs.type || '').trim();
        if (outTag === 'npc') type = 'Character';
        else if (type.toLowerCase() === 'character') { outTag = 'npc'; type = 'Character'; }

        const name = (attrs.name || '').trim();
        blocks.push({
            tag: outTag,
            name,
            type,
            keys: listOrNull(attrs, 'keys'),           // null = attribute missing
            secondary: listOrNull(attrs, 'secondary'),
            always: String(attrs.always || '').toLowerCase() === 'true',
            pair: intOrNull(attrs.pair),
            ref: intOrNull(attrs.ref),
            content: buildBlock(outTag, name, outTag === 'lore' ? type : null, inner),
        });
    }
    return { blocks, book, incomplete };
}

const STANDARD_RE = /^<(npc|lore)\b[^>]*>[\s\S]*<\/\1>$/i;

export function isStandardContent(content) {
    const s = String(content || '').trim();
    const m = s.match(STANDARD_RE);
    if (!m) return false;
    // exactly one block: a single close tag, at the very end
    return (s.match(new RegExp('</' + m[1] + '>', 'gi')) || []).length === 1;
}

/* The one block a single-entry action should use: never an echo of context that
   was sent, the one named like the target if there is one, else the last. */
export function pickBlock(blocks, opts) {
    const o = opts || {};
    const sent = (o.exclude || []).map((c) => String(c).trim());
    const list = (blocks || []).filter((b) => sent.indexOf(String(b.content).trim()) === -1);
    if (!list.length) return null;
    if (o.name) {
        const want = String(o.name).trim().toLowerCase();
        const hit = list.filter((b) => b.name.trim().toLowerCase() === want);
        if (hit.length) return hit[hit.length - 1];
    }
    return list[list.length - 1];
}

export function wrapForContext(entry) {
    const content = String((entry && entry.content) || '').trim();
    if (isStandardContent(content)) return content;
    return `<entry title="${attrText((entry && entry.comment) || 'Untitled')}">\n${content}\n</entry>`;
}

export async function mapInnerText(content, fn) {
    const s = String(content || '');
    if (!isStandardContent(s)) return fn(s);
    const t = s.trim();
    const open = t.match(/^<(npc|lore)\b[^>]*>/i)[0];
    const close = t.slice(t.lastIndexOf('</'));
    const inner = t.slice(open.length, t.length - close.length).trim();
    const out = await fn(inner);
    return `${open}\n${String(out ?? '').trim()}\n${close}`;
}

/* The text inside a standard block, or the whole text when it is not one. */
export function innerOf(content) {
    const s = String(content || '').trim();
    if (!isStandardContent(s)) return s;
    const open = s.match(/^<(npc|lore)\b[^>]*>/i)[0];
    return s.slice(open.length, s.lastIndexOf('</')).trim();
}
