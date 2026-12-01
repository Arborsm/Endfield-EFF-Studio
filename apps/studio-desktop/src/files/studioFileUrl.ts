/**
 * Build a URL into the `studiofs` custom protocol.
 *
 * This is the ONLY place studiofs URLs may be constructed, because the URL
 * form depends on the webview engine: WebView2 on Windows (and Android) maps a
 * custom scheme onto an http origin (`http://studiofs.localhost`), while
 * WebKitGTK on Linux and WKWebView on macOS address the scheme directly
 * (`studiofs://localhost`). Hardcoding either form anywhere else breaks the
 * other platform silently.
 *
 * Each relative-path segment is percent-encoded individually; slashes
 * between segments are preserved.
 */
const WINDOWS_WEBVIEW =
    typeof navigator !== 'undefined' && /Windows/i.test(navigator.userAgent);

export function studioFileUrl(rootId: string, relativePath: string): string {
    const segments = relativePath
        .split(/[\\/]+/)
        .filter((segment) => segment.length > 0)
        .map(encodeURIComponent)
        .join('/');
    const origin = WINDOWS_WEBVIEW
        ? 'http://studiofs.localhost'
        : 'studiofs://localhost';
    return `${origin}/${encodeURIComponent(rootId)}/${segments}`;
}
