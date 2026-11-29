import { describe, expect, it } from 'vitest';
import {
    activeDownloads,
    finishedDownloads,
    formatBytes,
    formatEta,
    isActiveStatus,
    recordForFile,
    type DownloadRecord,
} from './downloadStore';

function rec(partial: Partial<DownloadRecord> & { id: string }): DownloadRecord {
    return {
        file: 'x.zip',
        status: 'done',
        bytes: 0,
        total: 0,
        speed: 0,
        ...partial,
    };
}

describe('downloadStore helpers', () => {
    it('isActiveStatus covers queue pipeline states only', () => {
        for (const s of ['queued', 'downloading', 'verifying', 'processing'] as const) {
            expect(isActiveStatus(s)).toBe(true);
        }
        for (const s of ['done', 'error', 'cancelled', 'interrupted'] as const) {
            expect(isActiveStatus(s)).toBe(false);
        }
    });

    it('active/finished partitions records and sorts them', () => {
        const records = {
            a: rec({ id: 'a', status: 'downloading', createdAt: 2 }),
            b: rec({ id: 'b', status: 'done', createdAt: 1, finishedAt: 5 }),
            c: rec({ id: 'c', status: 'queued', createdAt: 1 }),
            d: rec({ id: 'd', status: 'error', createdAt: 3, finishedAt: 9 }),
        };
        expect(activeDownloads(records).map((r) => r.id)).toEqual(['c', 'a']);
        expect(finishedDownloads(records).map((r) => r.id)).toEqual(['d', 'b']);
    });

    it('recordForFile matches by fileId within the same mod', () => {
        const target = rec({ id: 't', status: 'downloading', modId: 10, fileId: 99, file: 'a.zip' });
        const otherMod = rec({ id: 'o', status: 'downloading', modId: 11, fileId: 99, file: 'a.zip' });
        const records = { t: target, o: otherMod };
        expect(recordForFile(records, 10, 99, 'a.zip')?.id).toBe('t');
        expect(recordForFile(records, 12, 99, 'a.zip')).toBeUndefined();
    });

    it('recordForFile falls back to file name when ids are missing', () => {
        const target = rec({ id: 't', status: 'done', file: 'a.zip', createdAt: 1 });
        expect(recordForFile({ t: target }, 0, 0, 'a.zip')?.id).toBe('t');
        expect(recordForFile({ t: target }, 0, 0, 'b.zip')).toBeUndefined();
    });

    it('recordForFile prefers the active record over finished duplicates', () => {
        const old = rec({ id: 'old', status: 'done', modId: 1, fileId: 2, file: 'a.zip', createdAt: 1 });
        const live = rec({ id: 'live', status: 'downloading', modId: 1, fileId: 2, file: 'a.zip', createdAt: 2 });
        expect(recordForFile({ old, live }, 1, 2, 'a.zip')?.id).toBe('live');
    });

    it('formatBytes humanizes sizes', () => {
        expect(formatBytes(0)).toBe('0 B');
        expect(formatBytes(512)).toBe('512 B');
        expect(formatBytes(2048)).toBe('2 KB');
        expect(formatBytes(5 * 1024 * 1024)).toBe('5.0 MB');
        expect(formatBytes(2 * 1024 * 1024 * 1024)).toBe('2.00 GB');
    });

    it('formatEta estimates remaining time', () => {
        expect(formatEta(rec({ id: 'x', bytes: 50, total: 100, speed: 10 }))).toBe('5s');
        expect(formatEta(rec({ id: 'x', bytes: 0, total: 100, speed: 1 }))).toBe('1m40s');
        expect(formatEta(rec({ id: 'x', bytes: 0, total: 0, speed: 10 }))).toBe('');
    });
});
