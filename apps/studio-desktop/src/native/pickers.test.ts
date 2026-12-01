import { describe, expect, it } from 'vitest';

import { composeDefaultPath, convertFilterSpec } from './pickers';

describe('convertFilterSpec', () => {
    it('converts the backend filter spec into plugin filters', () => {
        const filters = convertFilterSpec('Images (*.png;*.jpg)|*.png;*.jpg|All files (*.*)|*.*');
        expect(filters).toEqual([{ name: 'Images (*.png;*.jpg)', extensions: ['png', 'jpg'] }]);
    });

    it('drops the all-files entry and empty specs', () => {
        expect(convertFilterSpec('All files (*.*)|*.*')).toEqual([]);
        expect(convertFilterSpec('')).toEqual([]);
        expect(convertFilterSpec(undefined)).toEqual([]);
    });

    it('accepts extension patterns without a leading star-dot', () => {
        expect(convertFilterSpec('Archives|zip;7z')).toEqual([
            { name: 'Archives', extensions: ['zip', '7z'] },
        ]);
    });
});

describe('composeDefaultPath', () => {
    it('joins with the separator style of the directory', () => {
        expect(composeDefaultPath('/home/user/out', 'report.json')).toBe('/home/user/out/report.json');
        expect(composeDefaultPath('/home/user/out/', 'report.json')).toBe('/home/user/out/report.json');
        expect(composeDefaultPath('C:\\Users\\me\\out', 'report.json')).toBe('C:\\Users\\me\\out\\report.json');
    });

    it('handles missing pieces', () => {
        expect(composeDefaultPath('/tmp', '')).toBe('/tmp');
        expect(composeDefaultPath(undefined, 'report.json')).toBe('report.json');
        expect(composeDefaultPath(undefined, undefined)).toBeUndefined();
    });
});
