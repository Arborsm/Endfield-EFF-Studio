/** Screenshot hero gallery, thumbnail strip, NSFW veil, and full-screen lightbox for GameBanana detail. */
import { useTranslation } from 'react-i18next';
import { Button, Dialog, DialogSurface, makeStyles } from '@fluentui/react-components';
import { ChevronRightIcon, CloseIcon, ShieldIcon } from '../../components/Icons';
import type { GbScreenshotRecord } from '../../rpc/schema';

const useStyles = makeStyles({
  galleryZone: {
    flexShrink: 0,
    display: 'flex',
    flexDirection: 'column',
    gap: '8px',
  },
  hero: {
    position: 'relative',
    width: '100%',
    height: 'min(340px, 42vh)',
    borderRadius: '10px',
    overflow: 'hidden',
    backgroundColor: 'var(--studio-card-subtle)',
    border: '1px solid var(--studio-border)',
    cursor: 'zoom-in',
    flexShrink: 0,
  },
  heroBackdrop: {
    position: 'absolute',
    inset: 0,
    width: '100%',
    height: '100%',
    objectFit: 'cover',
    filter: 'blur(26px) brightness(0.55) saturate(1.15)',
    transform: 'scale(1.15)',
  },
  heroImg: {
    position: 'relative',
    width: '100%',
    height: '100%',
    objectFit: 'contain',
    display: 'block',
  },
  thumbStrip: {
    display: 'flex',
    gap: '6px',
    overflowX: 'auto',
    paddingBottom: '2px',
    flexShrink: 0,
  },
  stripThumb: {
    width: '96px',
    height: '54px',
    borderRadius: '6px',
    objectFit: 'cover',
    cursor: 'pointer',
    flexShrink: 0,
    border: '2px solid transparent',
    opacity: 0.7,
    transition: 'opacity 0.12s ease, border-color 0.12s ease',
  },
  stripThumbActive: {
    border: '2px solid var(--studio-gold)',
    opacity: 1,
  },
  blurVeil: {
    position: 'absolute',
    inset: 0,
    display: 'flex',
    flexDirection: 'column',
    alignItems: 'center',
    justifyContent: 'center',
    gap: '6px',
    background: 'rgba(15, 23, 42, 0.5)',
    color: '#F8FAFC',
    cursor: 'pointer',
  },
});

export function GbDetailGallery({
  shots,
  shotIndex,
  onSelectShot,
  gated,
  onReveal,
  lightboxOpen,
  onChangeLightbox,
}: {
  shots: GbScreenshotRecord[];
  shotIndex: number;
  onSelectShot: (idx: number) => void;
  gated: boolean;
  onReveal: () => void;
  lightboxOpen: boolean;
  onChangeLightbox: (open: boolean) => void;
}) {
  const styles = useStyles();
  const { t } = useTranslation();

  if (shots.length === 0) {
    return null;
  }

  const safeIdx = Math.min(shotIndex, Math.max(0, shots.length - 1));
  const hero = shots[safeIdx];
  const heroSrc = gated && hero?.nsfwThumb ? hero.nsfwThumb : hero?.url;

  return (
    <>
      <div className={styles.galleryZone}>
        <div
          className={styles.hero}
          onClick={() => {
            if (gated) {
              onReveal();
            } else {
              onChangeLightbox(true);
            }
          }}
        >
          {heroSrc ? (
            <>
              <img
                src={heroSrc}
                alt=""
                aria-hidden
                className={styles.heroBackdrop}
                referrerPolicy="no-referrer"
              />
              <img
                src={heroSrc}
                alt=""
                className={styles.heroImg}
                referrerPolicy="no-referrer"
                style={
                  gated && !hero.nsfwThumb
                    ? { filter: 'blur(22px) brightness(0.7)' }
                    : undefined
                }
              />
            </>
          ) : null}
          {gated ? (
            <div className={styles.blurVeil}>
              <ShieldIcon size={22} />
              <span style={{ fontSize: 12, fontWeight: 600 }}>
                {t('gb.clickToReveal', '成人内容 · 点击查看')}
              </span>
            </div>
          ) : null}
        </div>
        {shots.length > 1 ? (
          <div className={styles.thumbStrip}>
            {shots.map((shot, i) => (
              <img
                key={shot.url}
                src={gated && shot.nsfwThumb ? shot.nsfwThumb : shot.thumb}
                alt=""
                className={`${styles.stripThumb} ${i === safeIdx ? styles.stripThumbActive : ''}`}
                referrerPolicy="no-referrer"
                loading="lazy"
                onClick={() => {
                  onSelectShot(i);
                  if (gated) {
                    onReveal();
                  }
                }}
                style={
                  gated && !shot.nsfwThumb
                    ? { filter: 'blur(8px) brightness(0.7)' }
                    : undefined
                }
              />
            ))}
          </div>
        ) : null}
      </div>

      <Dialog open={lightboxOpen} onOpenChange={() => onChangeLightbox(false)}>
        <DialogSurface
          style={{
            maxWidth: '92vw',
            maxHeight: '92vh',
            width: 'auto',
            height: 'auto',
            background: 'transparent',
            boxShadow: 'none',
          }}
        >
          <div style={{ position: 'relative' }}>
            {hero ? (
              <img
                src={hero.url}
                alt=""
                referrerPolicy="no-referrer"
                style={{
                  maxWidth: '88vw',
                  maxHeight: '88vh',
                  objectFit: 'contain',
                  borderRadius: 8,
                  display: 'block',
                }}
              />
            ) : null}
            <Button
              appearance="subtle"
              icon={<CloseIcon size={14} />}
              onClick={() => onChangeLightbox(false)}
              style={{
                position: 'absolute',
                top: 8,
                right: 8,
                background: 'rgba(15,23,42,0.6)',
                color: '#fff',
              }}
            />
            {shots.length > 1 ? (
              <>
                <Button
                  appearance="subtle"
                  icon={<ChevronRightIcon size={14} style={{ transform: 'rotate(180deg)' }} />}
                  onClick={() => onSelectShot((safeIdx - 1 + shots.length) % shots.length)}
                  style={{
                    position: 'absolute',
                    top: '50%',
                    left: 8,
                    background: 'rgba(15,23,42,0.6)',
                    color: '#fff',
                  }}
                />
                <Button
                  appearance="subtle"
                  icon={<ChevronRightIcon size={14} />}
                  onClick={() => onSelectShot((safeIdx + 1) % shots.length)}
                  style={{
                    position: 'absolute',
                    top: '50%',
                    right: 8,
                    background: 'rgba(15,23,42,0.6)',
                    color: '#fff',
                  }}
                />
              </>
            ) : null}
          </div>
        </DialogSurface>
      </Dialog>
    </>
  );
}
