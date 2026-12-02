/** Nested comment threads (`/Post/{id}/Posts`) and update changelog tabs for GameBanana detail. */
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Button, makeStyles, Spinner, Text } from '@fluentui/react-components';
import { StatusPill } from '../../components/StudioPrimitives';
import { call } from '../../rpc/client';
import type { GbPostRecord, GbUpdateRecord } from '../../rpc/schema';
import { fmtGbDate, GbAvatar } from './GbAvatar';
import { sanitizeGbHtml } from './gbHtml';

const useStyles = makeStyles({
  postCard: {
    display: 'flex',
    gap: '10px',
    padding: '10px 12px',
    borderRadius: '10px',
    border: '1px solid var(--studio-border)',
    backgroundColor: 'var(--studio-card-bg)',
    marginBottom: '8px',
  },
  updateCard: {
    padding: '10px 12px',
    borderRadius: '10px',
    border: '1px solid var(--studio-border)',
    backgroundColor: 'var(--studio-card-bg)',
    display: 'flex',
    flexDirection: 'column',
    gap: '7px',
    marginBottom: '8px',
  },
});

export function GbPostCard({ post, depth = 0 }: { post: GbPostRecord; depth?: number }) {
  const styles = useStyles();
  const { t } = useTranslation();
  const [expanded, setExpanded] = useState(post.replyCount > 0);
  const [replies, setReplies] = useState<GbPostRecord[] | null>(null);
  const [replyTotal, setReplyTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [replyError, setReplyError] = useState(false);

  const loadReplies = () => {
    if (loading) {
      return;
    }
    setLoading(true);
    setReplyError(false);
    call('gb.postReplies', { postId: post.id, page: 1 })
      .then((res) => {
        setReplies(res.posts);
        setReplyTotal(res.totalRecords);
      })
      .catch(() => setReplyError(true))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    if (post.replyCount > 0) {
      loadReplies();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const toggleReplies = () => {
    const next = !expanded;
    setExpanded(next);
    if (next && replies === null && !loading) {
      loadReplies();
    }
  };

  if (post.trashed) {
    return (
      <Text
        size={100}
        style={{ color: 'var(--studio-text-muted)', fontStyle: 'italic', padding: '4px 0' }}
      >
        {t('gb.detail.deletedPost', '[已删除]')}
      </Text>
    );
  }
  const isAuthor = (post.labels ?? []).some((l) => l.toLowerCase() === 'submitter');
  return (
    <div className={styles.postCard} style={depth > 0 ? { marginLeft: 0 } : undefined}>
      <GbAvatar url={post.posterAvatar} name={post.posterName} size={32} />
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <Text size={200} weight="semibold">
            {post.posterName || '—'}
          </Text>
          {isAuthor ? (
            <StatusPill tone="accent">{t('gb.detail.authorBadge', '作者')}</StatusPill>
          ) : null}
          {post.pinned ? (
            <StatusPill tone="accent">{t('gb.detail.pinned', '置顶')}</StatusPill>
          ) : null}
          <Text size={100} style={{ color: 'var(--studio-text-muted)' }}>
            {fmtGbDate(post.dateAdded)}
          </Text>
        </div>
        <div
          className="gb-rich-text gb-rich-comment"
          dangerouslySetInnerHTML={{ __html: sanitizeGbHtml(post.textHtml) }}
        />
        {post.replyCount > 0 ? (
          <button
            type="button"
            onClick={toggleReplies}
            style={{
              background: 'none',
              border: 'none',
              padding: '3px 0 0',
              fontSize: 11.5,
              fontWeight: 600,
              color: 'var(--studio-gold)',
              cursor: 'pointer',
            }}
          >
            {expanded
              ? t('gb.detail.hideReplies', '收起回复')
              : t('gb.detail.viewReplies', '查看 {{count}} 条回复', {
                  count: post.replyCount,
                })}
          </button>
        ) : null}
        {expanded ? (
          <div
            style={{
              marginTop: 8,
              paddingLeft: 12,
              borderLeft: '2px solid var(--studio-border)',
              display: 'flex',
              flexDirection: 'column',
              gap: 8,
            }}
          >
            {loading ? (
              <Spinner size="extra-small" />
            ) : replyError ? (
              <Text size={100} style={{ color: 'var(--studio-text-muted)' }}>
                {t('gb.detail.repliesFailed', '回复加载失败')}
                <button
                  type="button"
                  onClick={loadReplies}
                  style={{
                    background: 'none',
                    border: 'none',
                    padding: 0,
                    marginLeft: 8,
                    fontSize: 11.5,
                    fontWeight: 600,
                    color: 'var(--studio-gold)',
                    cursor: 'pointer',
                  }}
                >
                  {t('gb.detail.retry', '重试')}
                </button>
              </Text>
            ) : replies !== null && replies.length === 0 ? (
              <Text size={100} style={{ color: 'var(--studio-text-muted)' }}>
                {t('gb.detail.noVisibleReplies', '没有可见回复')}
              </Text>
            ) : (
              (replies ?? []).map((r) => (
                <GbPostCard key={r.id} post={r} depth={depth + 1} />
              ))
            )}
            {replies !== null && replyTotal > replies.length ? (
              <Text size={100} style={{ color: 'var(--studio-text-muted)' }}>
                {t('gb.detail.moreRepliesHidden', '其余 {{count}} 条回复请在网页查看', {
                  count: replyTotal - replies.length,
                })}
              </Text>
            ) : null}
          </div>
        ) : null}
      </div>
    </div>
  );
}

export function GbUpdatesTab({ updates }: { updates: GbUpdateRecord[] | null }) {
  const styles = useStyles();
  const { t } = useTranslation();

  if (updates === null) {
    return (
      <div style={{ maxWidth: 880, margin: '0 auto', textAlign: 'center', padding: 30 }}>
        <Spinner size="small" />
      </div>
    );
  }
  if (updates.length === 0) {
    return (
      <div style={{ maxWidth: 880, margin: '0 auto' }}>
        <Text style={{ color: 'var(--studio-text-muted)' }}>
          {t('gb.detail.noUpdates', '暂无更新日志。')}
        </Text>
      </div>
    );
  }
  return (
    <div style={{ maxWidth: 880, margin: '0 auto' }}>
      {updates.map((u) => (
        <div key={u.id} className={styles.updateCard}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <Text weight="semibold" size={300}>
              {u.name || t('gb.detail.updateUntitled', '更新')}
            </Text>
            {u.significant ? (
              <StatusPill tone="accent">{t('gb.detail.majorUpdate', '重要')}</StatusPill>
            ) : null}
            <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
              {fmtGbDate(u.dateAdded)}
            </Text>
          </div>
          {u.changelog.length > 0 ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              {u.changelog.map((entry, i) => (
                <div key={i} style={{ display: 'flex', gap: 8, alignItems: 'baseline' }}>
                  {entry.cat ? (
                    <StatusPill tone="info" style={{ flexShrink: 0 }}>
                      {entry.cat}
                    </StatusPill>
                  ) : null}
                  <Text size={200}>{entry.text}</Text>
                </div>
              ))}
            </div>
          ) : null}
          {u.textHtml ? (
            <div
              className="gb-rich-text"
              dangerouslySetInnerHTML={{ __html: sanitizeGbHtml(u.textHtml) }}
            />
          ) : null}
        </div>
      ))}
    </div>
  );
}

export function GbPostsTab({
  posts,
  postsTotal,
  postsLoading,
  onLoadMore,
}: {
  posts: GbPostRecord[] | null;
  postsTotal: number;
  postsLoading: boolean;
  onLoadMore: () => void;
}) {
  const { t } = useTranslation();

  if (posts === null) {
    return (
      <div style={{ maxWidth: 880, margin: '0 auto', textAlign: 'center', padding: 30 }}>
        <Spinner size="small" />
      </div>
    );
  }
  if (posts.length === 0) {
    return (
      <div style={{ maxWidth: 880, margin: '0 auto' }}>
        <Text style={{ color: 'var(--studio-text-muted)' }}>
          {t('gb.detail.noPosts', '暂无评论。')}
        </Text>
      </div>
    );
  }
  return (
    <div style={{ maxWidth: 880, margin: '0 auto' }}>
      {posts.map((p) => (
        <GbPostCard key={p.id} post={p} />
      ))}
      {posts.length < postsTotal ? (
        <div style={{ textAlign: 'center', padding: '4px 0 10px' }}>
          <Button size="small" disabled={postsLoading} onClick={onLoadMore}>
            {postsLoading ? t('common.loading', '加载中…') : t('gb.loadMore', '追加下一页')}
          </Button>
        </div>
      ) : null}
    </div>
  );
}
