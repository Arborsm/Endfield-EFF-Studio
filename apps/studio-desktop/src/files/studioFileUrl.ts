/**
 * Build a URL into the `studiofs` custom protocol.
 *
 * This is the ONLY place studiofs URLs may be constructed: on Windows (and
 * Android) the webview maps custom schemes onto an http(s) origin, so
 * hardcoding `studiofs://` strings anywhere else breaks silently. The app
 * targets Windows x64 only, so the http mapping is unconditional here.
 *
 * Each relative-path segment is percent-encoded individually; slashes
 * between segments are preserved.
 */
export function studioFileUrl(rootId: string, relativePath: string): string {
    const segments = relativePath
        .split(/[\\/]+/)
        .filter((segment) => segment.length > 0)
        .map(encodeURIComponent)
        .join('/');
    return `http://studiofs.localhost/${encodeURIComponent(rootId)}/${segments}`;
}
