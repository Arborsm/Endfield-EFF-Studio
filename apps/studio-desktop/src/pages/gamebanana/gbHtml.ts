/**
 * Sanitize GameBanana HTML bodies (mod descriptions, posts, update notes).
 *
 * GB serves loosely-formatted user HTML with ancient tags like <font> and
 * embedded <img> galleries. We cannot render it raw: onclick handlers,
 * javascript: URLs, iframes and scripts must never reach the webview.
 * Implemented with DOMParser (no regex parsing of HTML): parse, rebuild a
 * clean tree from an allowlist, serialize back.
 */

const ALLOWED_TAGS = new Set([
    'p', 'br', 'b', 'i', 'em', 'u', 's', 'strike', 'strong', 'sub', 'sup',
    'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
    'ul', 'ol', 'li', 'dl', 'dt', 'dd',
    'a', 'img', 'hr', 'span', 'div', 'font', 'center',
    'table', 'thead', 'tbody', 'tr', 'td', 'th', 'caption',
    'blockquote', 'pre', 'code', 'figure', 'figcaption',
]);

// Tags whose *contents* are dropped along with the element itself.
const DROP_WITH_CONTENTS = new Set([
    'script', 'style', 'iframe', 'object', 'embed', 'form', 'input', 'button',
    'textarea', 'select', 'option', 'link', 'meta', 'noscript', 'svg', 'math',
    'video', 'audio', 'source', 'canvas', 'template',
]);

function safeUrl(raw: string | null): string {
    if (!raw) return '';
    const trimmed = raw.trim();
    // Only absolute http(s) or protocol-relative GB CDN URLs survive; this
    // kills javascript:, data:, vbscript: and relative-path tricks.
    if (/^https:\/\//i.test(trimmed)) return trimmed;
    return '';
}

function cleanElement(source: Element, doc: Document): Node | null {
    const tag = source.tagName.toLowerCase();
    if (DROP_WITH_CONTENTS.has(tag)) return null;

    if (!ALLOWED_TAGS.has(tag)) {
        // Unknown wrapper (e.g. <section>, <article>): unwrap — keep children.
        const fragment = doc.createDocumentFragment();
        for (const child of Array.from(source.childNodes)) {
            const cleaned = cleanNode(child, doc);
            if (cleaned) fragment.appendChild(cleaned);
        }
        return fragment;
    }

    const el = doc.createElement(tag);

    if (tag === 'a') {
        const href = safeUrl(source.getAttribute('href'));
        if (href) {
            el.setAttribute('href', href);
            el.setAttribute('target', '_blank');
            el.setAttribute('rel', 'noopener noreferrer');
        }
    } else if (tag === 'img') {
        const src = safeUrl(source.getAttribute('src'));
        if (!src) return null; // an img without a safe src is noise
        el.setAttribute('src', src);
        el.setAttribute('loading', 'lazy');
        el.setAttribute('referrerpolicy', 'no-referrer');
        const alt = source.getAttribute('alt');
        if (alt) el.setAttribute('alt', alt.slice(0, 200));
    } else if (tag === 'font') {
        const color = source.getAttribute('color');
        if (color && /^#[0-9a-f]{3,8}$|^[a-z]{3,20}$/i.test(color)) {
            el.setAttribute('color', color);
        }
    } else if (tag === 'td' || tag === 'th') {
        for (const attr of ['colspan', 'rowspan']) {
            const v = source.getAttribute(attr);
            if (v && /^\d{1,2}$/.test(v)) el.setAttribute(attr, v);
        }
    }

    const title = source.getAttribute('title');
    if (title && tag !== 'img') el.setAttribute('title', title.slice(0, 200));

    for (const child of Array.from(source.childNodes)) {
        const cleaned = cleanNode(child, doc);
        if (cleaned) el.appendChild(cleaned);
    }
    return el;
}

function cleanNode(node: Node, doc: Document): Node | null {
    if (node.nodeType === Node.TEXT_NODE) {
        return doc.createTextNode(node.textContent ?? '');
    }
    if (node.nodeType === Node.ELEMENT_NODE) {
        return cleanElement(node as Element, doc);
    }
    return null;
}

/** Returns sanitized HTML safe for dangerouslySetInnerHTML. */
export function sanitizeGbHtml(html: string): string {
    if (!html) return '';
    const parsed = new DOMParser().parseFromString(html, 'text/html');
    const out = document.createElement('div');
    for (const child of Array.from(parsed.body.childNodes)) {
        const cleaned = cleanNode(child, document);
        if (cleaned) out.appendChild(cleaned);
    }
    return out.innerHTML;
}
