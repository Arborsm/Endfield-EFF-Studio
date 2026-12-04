/** Shared helpers for rendering drop-ingest failure feedback with reasons. */

export interface DropUnknownEntry {
  path: string;
  name: string;
  reason?: string;
}

export type DropTrFn = (
  key: string,
  fallback: string,
  options?: Record<string, unknown>,
) => string;

export function dropReasonText(tr: DropTrFn, reason: string | undefined): string {
  switch (reason) {
    case 'not_mod_dir':
      return tr('library.dropReason.notModDir', '目录中没有可识别的模组内容');
    case 'unsupported_filetype':
      return tr('library.dropReason.unsupportedFiletype', '不支持的文件类型');
    case 'no_mod_in_archive':
      return tr('library.dropReason.noModInArchive', '压缩包内未找到可识别的模组');
    case 'missing':
      return tr('library.dropReason.missing', '路径不存在');
    case 'error':
      return tr('library.dropReason.error', '处理出错');
    case 'already_queued':
      return tr('library.dropReason.alreadyQueued', '已在转换队列中');
    case 'unknown':
    case '':
    case undefined:
      return tr('library.dropReason.generic', '无法识别的内容');
    default:
      return reason;
  }
}

export function dropUnknownSummary(tr: DropTrFn, entries: DropUnknownEntry[]): string {
  const details = entries
    .slice(0, 3)
    .map((e) => `${e.name || e.path.replace(/.*[\\/]/, '')}（${dropReasonText(tr, e.reason)}）`);
  const extra = entries.length - details.length;
  const detailText =
    extra > 0
      ? `${details.join('、')}${tr('library.dropReason.more', ' 等')}`
      : details.join('、');
  return tr('library.dropUnknownDetail', '未识别 {{count}} 项：{{detail}}', {
    count: entries.length,
    detail: detailText,
  });
}

export function dropDuplicateSummary(tr: DropTrFn, entries: DropUnknownEntry[]): string {
  const details = entries
    .slice(0, 3)
    .map((e) => e.name || e.path.replace(/.*[\\/]/, ''));
  const extra = entries.length - details.length;
  const detailText =
    extra > 0
      ? `${details.join('、')}${tr('library.dropReason.more', ' 等')}`
      : details.join('、');
  return tr('library.dropDuplicateDetail', '已在转换队列中，跳过 {{count}} 项：{{detail}}', {
    count: entries.length,
    detail: detailText,
  });
}
