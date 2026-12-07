/* The island's own yes/no dialog, used only when the host page has no `showDialog`. */
import { useSyncExternalStore } from 'react'

import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { pendingConfirm, settleConfirm, subscribeConfirm } from './confirm'
import { t } from './i18n'

export function ConfirmHost() {
  const request = useSyncExternalStore(subscribeConfirm, pendingConfirm, pendingConfirm)
  return (
    <Dialog open={Boolean(request)} onOpenChange={(open) => (open ? undefined : settleConfirm(false))}>
      <DialogContent data-panel="ai-confirm" showCloseButton={false} className="max-w-[min(92vw,420px)]">
        <DialogHeader>
          <DialogTitle>{t('ai.confirmDeleteTitle')}</DialogTitle>
          <DialogDescription>{request?.message || ''}</DialogDescription>
        </DialogHeader>
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={() => settleConfirm(false)}>
            {t('dialog.cancel')}
          </Button>
          <Button variant="destructive" onClick={() => settleConfirm(true)}>
            {t('ai.delete')}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  )
}
