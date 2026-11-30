// Bump this version when retargeting, face compensation or the sample rate changes.
const DATABASE = 'eff-baked-clips';
const STORE = 'v1';
const LIMIT = 96 * 1024 * 1024;

export interface BakedClip {
    name: string;
    duration: number;
    authoredFace: boolean;
    resolved: number;
    aux: number;
    tracks: {name: string; times: Float32Array; values: Float32Array}[];
}

let database: Promise<IDBDatabase> | undefined;
function openStore(): Promise<IDBDatabase> {
    if (!database) {
        database = new Promise<IDBDatabase>((resolve, reject) => {
            const request = indexedDB.open(DATABASE, 1);
            request.onupgradeneeded = () => {
                const store = request.result.createObjectStore(STORE);
                store.createIndex('written', 'written');
            };
            request.onerror = () => reject(request.error);
            request.onsuccess = () => {
                const db = request.result;
                db.onversionchange = () => { db.close(); database = undefined; };
                resolve(db);
            };
        }).catch(error => { database = undefined; throw error; });
    }
    return database;
}

export async function digest(bytes: ArrayBuffer): Promise<string> {
    const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
    return Array.from(hash, n => n.toString(16).padStart(2, '0')).join('');
}

export async function readBake(key: string): Promise<BakedClip | undefined> {
    const db = await openStore();
    return new Promise((resolve, reject) => {
        const request = db.transaction(STORE).objectStore(STORE).get(key);
        request.onsuccess = () => resolve(request.result?.clip);
        request.onerror = () => reject(request.error);
    });
}

export async function writeBake(key: string, clip: BakedClip): Promise<void> {
    const bytes = clip.tracks.reduce((sum, t) => sum + t.times.byteLength + t.values.byteLength, 0);
    if (bytes > LIMIT) return;
    const db = await openStore();
    await new Promise<void>((resolve, reject) => {
        const tx = db.transaction(STORE, 'readwrite');
        const store = tx.objectStore(STORE);
        store.put({ clip, written: Date.now(), bytes }, key);
        // Keep a small metadata store so eviction never reads animation payloads.
        const sizes = store.get('__sizes__');
        sizes.onsuccess = () => {
            const entries: [string, number][] = (sizes.result ?? []).filter(([id]: [string, number]) => id !== key);
            entries.push([key, bytes]);
            let total = entries.reduce((sum, entry) => sum + entry[1], 0);
            while (total > LIMIT) {
                const [old, size] = entries.shift()!;
                store.delete(old);
                total -= size;
            }
            store.put(entries, '__sizes__');
        };
        tx.oncomplete = () => resolve();
        tx.onabort = () => reject(tx.error);
    });
}
