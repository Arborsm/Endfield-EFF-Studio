/**
 * Delete confirmation and cover-lightbox dialogs for the Unified Mod Library.
 */
import { useTranslation } from 'react-i18next';
import {
  Button,
  Dialog,
  DialogActions,
  DialogBody,
  DialogContent,
  DialogSurface,
  DialogTitle,
} from '@fluentui/react-components';
import type { EcosystemId } from '../../ecosystems/types';
import type { LibraryItem } from './libraryTypes';

export interface LibraryDeleteDialogProps {
  ecosystem: EcosystemId;
  target: LibraryItem | null;
  onCancel: () => void;
  onConfirm: () => void;
}

export function LibraryDeleteDialog({
  ecosystem,
  target,
  onCancel,
  onConfirm,
}: LibraryDeleteDialogProps) {
  const { t } = useTranslation();
  return (
    <Dialog
      open={target != null}
      onOpenChange={(_ev, d) => {
        if (!d.open) {
          onCancel();
        }
      }}
    >
      <DialogSurface>
        <DialogBody>
          <DialogTitle>{t('library.deleteTitle', '删除模组')}</DialogTitle>
          <DialogContent>
            {ecosystem === 'eff' ? (
              <>
                {t('library.deleteConfirm', '永久删除该模组文件夹？此操作无法撤销。')}
                <br />
                <strong>{target?.name}</strong>
              </>
            ) : (
              t('library.deleteConfirmBody', '将永久删除 {{name}}，此操作不可撤销。', {
                name: target?.name ?? '',
              })
            )}
          </DialogContent>
          <DialogActions>
            <Button appearance="secondary" onClick={onCancel}>
              {t('common.cancel', '取消')}
            </Button>
            <Button appearance="primary" onClick={onConfirm}>
              {t('library.deleteTitle', '删除模组')}
            </Button>
          </DialogActions>
        </DialogBody>
      </DialogSurface>
    </Dialog>
  );
}

export interface LibraryLightboxDialogProps {
  lightbox: { title: string; url: string } | null;
  onClose: () => void;
}

export function LibraryLightboxDialog({ lightbox, onClose }: LibraryLightboxDialogProps) {
  const { t } = useTranslation();
  return (
    <Dialog
      open={lightbox != null}
      onOpenChange={(_ev, d) => {
        if (!d.open) {
          onClose();
        }
      }}
    >
      <DialogSurface style={{ maxWidth: 880, width: '90vw' }}>
        <DialogBody>
          <DialogTitle>{lightbox?.title}</DialogTitle>
          <DialogContent style={{ textAlign: 'center' }}>
            {lightbox ? (
              <img
                src={lightbox.url}
                alt={lightbox.title}
                style={{ maxWidth: '100%', maxHeight: '72vh', borderRadius: 10 }}
              />
            ) : null}
          </DialogContent>
          <DialogActions>
            <Button onClick={onClose}>{t('common.close', '关闭')}</Button>
          </DialogActions>
        </DialogBody>
      </DialogSurface>
    </Dialog>
  );
}
