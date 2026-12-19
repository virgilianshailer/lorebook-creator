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
   before the close means this block was cut off. */
function findClose(text, tag, from) {
    const lower = text.toLowerCase();
    const closeAt = lower.indexOf(`</${tag}>`, from);
    const rest = text.slice(from);
    const nextOpen = rest.search(ANY_ENTRY_OPEN_RE);
    const nextOpenAt = nextOpen === -1 ? -1 : from + nextOpen;
    if (closeAt === -1) return -1;
    if (nextOpenAt !== -1 && nextOpenAt < closeAt) return -1;
    return closeAt;
}

export function parseBlocks(text) {
    const src = String(text || '');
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
            keys: splitList(attrs.keys),
            secondary: splitList(attrs.secondary),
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
    // exactly one block: the first close tag must be the last thing
    const close = `</${m[1].toLowerCase()}>`;
    return s.toLowerCase().indexOf(close) === s.length - close.length;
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
