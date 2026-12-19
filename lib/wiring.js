/*
 * Wiring rules shared by the generator, the Audit and Auto-Fix:
 * order tiers, generic keys, thresholds, token targets, and the settings
 * the extension (not the model) assigns to each new entry.
 */
import { isStandardContent } from './blocks.js';

/* Category → order tier. Higher = higher priority = survives budget truncation
   (SillyTavern sorts activated entries by order, descending, before applying
   the World Info budget). */
export const ORDER_TIERS = {
    'Core Rule': 1000,
    'Core Concept': 940,
    'Creature / Species': 880,
    'Magic / Technology': 820,
    'Culture / Custom': 740,
    'Faction': 660,
    'Organization': 650,
    'Location': 560,
    'Character': 460,
    'Lore / Legend': 400,
    'Event / History': 350,
    'Item / Artifact': 260,
    'RP Prompt': 120,
    'Supplementary': 100,
};
export const TIER_STEP = 10;

/* Keys too common to be safe triggers. */
export const GENERIC_KEYS = [
    'man', 'men', 'woman', 'women', 'human', 'humans', 'people', 'person', 'society', 'world',
    'city', 'town', 'house', 'home', 'room', 'door', 'food', 'water', 'fire', 'light', 'dark',
    'time', 'life', 'death', 'love', 'hate', 'fear', 'war', 'peace', 'power', 'god', 'magic',
    'name', 'work', 'game', 'body', 'sex', 'group', 'new', 'old', 'big', 'small', 'the', 'and',
    'club', 'bar', 'size', 'growth', 'drug', 'sport', 'device', 'measure', 'scanner', 'history',
    'prompt', 'event', 'item', 'thing', 'place', 'area', 'system', 'rule', 'law', 'order',
];

export const OPT = {
    bigEntryTokens: 700,      // above this → preventRecursion, needs gating
    collisionTokenAlarm: 800, // one keyword pulling more than this = alarm
    shortKeyLen: 4,           // keys this short get matchWholeWords
    constantBudget: 1200,     // always-on tokens we consider acceptable
    dupeKeyOverlap: 0.6,      // ≥60% shared keys = suspected duplicate pair
};

/* Token targets [min, max] per category. */
export const TOKEN_TARGETS = {
    'Core Rule': [40, 150],
    'Core Concept': [100, 250],
    'Character': { condensed: [150, 300], full: [400, 700] },
    'Faction': [120, 300],
    'Organization': [120, 300],
    'Location': [80, 250],
    'Item / Artifact': [60, 150],
    'Event / History': [80, 200],
    'Magic / Technology': [120, 300],
    'Creature / Species': [80, 200],
    'Culture / Custom': [80, 200],
    'Lore / Legend': [80, 200],
    'RP Prompt': [30, 100],
    'Supplementary': [50, 150],
};
export const CUSTOM_TARGET = [80, 200];

export function estTokens(str) {
    if (!str) return 0;
    const s = String(str);
    const nonAscii = (s.match(/[^\x00-\x7F]/g) || []).length;
    const ascii = s.length - nonAscii;
    return Math.ceil(ascii / 4 + nonAscii / 2.2);
}

export function entryTokens(e) {
    return estTokens((e._origContent || e.content || '')) + estTokens(e.comment || '') + 8;
}

export function tierFor(category) {
    const t = ORDER_TIERS[category];
    return t === undefined ? ORDER_TIERS['Supplementary'] : t;
}

export function targetFor(category, layout = 'condensed') {
    const t = TOKEN_TARGETS[category];
    if (!t) return CUSTOM_TARGET;
    if (Array.isArray(t)) return t;
    return t[layout === 'full' ? 'full' : 'condensed'];
}

/* Settings the extension assigns to a newly generated entry. */
export function deriveSettings(entry, ctx) {
    const c = ctx || {};
    const category = entry.category || 'Supplementary';
    const tokens = entryTokens(entry);
    const keys = (entry.key || []).map(String);
    const constant = category === 'Core Rule' && !!entry.always &&
        ((c.alwaysOnTokens || 0) + tokens) <= OPT.constantBudget;
    return {
        order: Math.max(10, tierFor(category) - (c.indexInTier || 0) * TIER_STEP),
        position: category === 'RP Prompt' ? 1 : 0,
        depth: 4,
        constant,
        selective: (entry.keysecondary || []).length > 0,
        matchWholeWords: keys.some((k) => k.trim().length > 0 && k.trim().length <= OPT.shortKeyLen) ? true : null,
        preventRecursion: constant || tokens > OPT.bigEntryTokens,
    };
}

function stripQuoted(s) {
    return String(s).replace(/"[^"\n]*"|“[^”\n]*”/g, ' ');
}

const USER_MACRO_RE = /\{\{user\}\}/i;
const SECOND_PERSON_RE = /\b(you|your|yours|yourself|yourselves)\b/i;

/* Report-only checks for the entry standard. */
export function standardIssues(entries) {
    const list = entries || [];
    const issues = [];
    let nonStandard = 0;
    list.forEach((e, i) => {
        const content = e._origContent || e.content || '';
        const name = e._origComment || e.comment || '?';
        const cat = e.category || 'Supplementary';
        if (cat !== 'RP Prompt' && (USER_MACRO_RE.test(content) || SECOND_PERSON_RE.test(stripQuoted(content)))) {
            issues.push({ sev: 'warn', type: 'user_specific', idx: i, fix: null,
                msg: '"' + name + '": mentions {{user}} or addresses "you". Books should work with any persona — rewrite it with LLM Edit.' });
        }
        const standard = isStandardContent(content);
        if (!standard) nonStandard++;
        const layout = (cat === 'Character' && /^##\s+Overview\b/m.test(content)) ? 'full' : 'condensed';
        const max = targetFor(cat, layout)[1];
        const tok = estTokens(content);
        if (standard && tok > max) {
            issues.push({ sev: 'info', type: 'over_target', idx: i, fix: null,
                msg: '"' + name + '": ~' + tok + ' tokens, above the ' + max + '-token target for ' + cat + '. Improve (✨) can tighten it.' });
        }
    });
    if (nonStandard > 0) {
        issues.push({ sev: 'info', type: 'nonstandard_format', idx: null, fix: null,
            msg: nonStandard + ' entries are not in the <npc>/<lore> format. Use "Convert to standard" to rewrite them (with review).' });
    }
    return issues;
}
