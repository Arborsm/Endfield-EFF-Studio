// @vitest-environment jsdom
import { describe, expect, it } from 'vitest';
import { sanitizeGbHtml } from './gbHtml';

describe('sanitizeGbHtml', () => {
    it('keeps basic formatting tags and text', () => {
        const out = sanitizeGbHtml('<p>Hello <b>bold</b> <em>italic</em></p>');
        expect(out).toContain('<p>');
        expect(out).toContain('<b>bold</b>');
        expect(out).toContain('<em>italic</em>');
    });

    it('strips script tags and their contents entirely', () => {
        const out = sanitizeGbHtml('<p>safe</p><script>alert(1)</script>');
        expect(out).not.toContain('script');
        expect(out).not.toContain('alert');
        expect(out).toContain('safe');
    });

    it('strips event handler attributes', () => {
        const out = sanitizeGbHtml('<p onclick="alert(1)" onmouseover="x()">text</p>');
        expect(out).not.toContain('onclick');
        expect(out).not.toContain('onmouseover');
        expect(out).toContain('text');
    });

    it('drops javascript: hrefs but keeps the link text', () => {
        const out = sanitizeGbHtml('<a href="javascript:alert(1)">click</a>');
        expect(out).not.toContain('javascript:');
        expect(out).toContain('click');
    });

    it('allows https hrefs and forces safe link attributes', () => {
        const out = sanitizeGbHtml('<a href="https://gamebanana.com/mods/1">mod</a>');
        expect(out).toContain('href="https://gamebanana.com/mods/1"');
        expect(out).toContain('target="_blank"');
        expect(out).toContain('rel="noopener noreferrer"');
    });

    it('keeps https images with lazy loading, drops data-uri images', () => {
        const good = sanitizeGbHtml('<img src="https://images.gamebanana.com/img/ss/mods/x.jpg">');
        expect(good).toContain('src="https://images.gamebanana.com/img/ss/mods/x.jpg"');
        expect(good).toContain('loading="lazy"');
        const bad = sanitizeGbHtml('<img src="data:image/png;base64,AAAA">');
        expect(bad).not.toContain('<img');
    });

    it('drops iframes with their contents', () => {
        const out = sanitizeGbHtml('<iframe src="https://evil.example">inner</iframe><p>keep</p>');
        expect(out).not.toContain('iframe');
        expect(out).toContain('keep');
    });

    it('unwraps unknown containers but preserves children', () => {
        const out = sanitizeGbHtml('<section><article><p>nested</p></article></section>');
        expect(out).not.toContain('section');
        expect(out).not.toContain('article');
        expect(out).toContain('<p>nested</p>');
    });

    it('preserves font color attributes used by gb authors', () => {
        const out = sanitizeGbHtml('<font color="#6ee16c">green</font>');
        expect(out).toContain('color="#6ee16c"');
    });

    it('strips inline styles', () => {
        const out = sanitizeGbHtml('<p style="background:url(javascript:x)">text</p>');
        expect(out).not.toContain('style=');
    });

    it('handles gb-typical messy html', () => {
        const messy = '<h2><em><u>Title</u></em></h2><hr><img src="https://filecache31.gamebanana.com/img/ss/mods/a.jpg"><br><font color="#fff">note</font>';
        const out = sanitizeGbHtml(messy);
        expect(out).toContain('<h2>');
        expect(out).toContain('<hr>');
        expect(out).toContain('img');
        expect(out).toContain('note');
    });

    it('returns empty string for empty input', () => {
        expect(sanitizeGbHtml('')).toBe('');
    });
});
