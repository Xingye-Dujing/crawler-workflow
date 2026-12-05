/* Composer attachments: the browser stages the file, the send uploads it once and the turn names
 * the stored file id. The server extracts the text/image, so the panel never posts a base64 body. */
import type { AttachmentAdapter, CompleteAttachment, PendingAttachment } from '@assistant-ui/react'

import { AI_BASE } from './api'

function kindOf(file: File): 'image' | 'document' {
  return file.type.startsWith('image/') ? 'image' : 'document'
}

async function upload(file: File): Promise<{ id: string; name: string }> {
  const form = new FormData()
  form.append('file', file)
  const response = await fetch(`${AI_BASE}/files`, { method: 'POST', body: form })
  const payload = (await response.json().catch(() => ({}))) as {
    ok?: boolean
    error?: string
    attachment?: { id?: string; name?: string }
  }
  if (!response.ok || payload.ok === false) {
    throw new Error(payload.error || `HTTP ${response.status}`)
  }
  return { id: String(payload.attachment?.id || ''), name: String(payload.attachment?.name || file.name) }
}

export const attachmentAdapter: AttachmentAdapter = {
  accept: '*/*',
  async add({ file }) {
    const pending: PendingAttachment = {
      id: `${file.name}-${file.size}-${file.lastModified}`,
      type: kindOf(file),
      name: file.name,
      contentType: file.type,
      file,
      content: [],
      status: { type: 'requires-action', reason: 'composer-send' },
    }
    return pending
  },
  async remove() {
    // A staged file has no server row yet; a sent one is kept with its conversation.
  },
  async send(attachment): Promise<CompleteAttachment> {
    const stored = await upload(attachment.file)
    return {
      ...attachment,
      id: stored.id || attachment.id,
      name: stored.name || attachment.name,
      status: { type: 'complete' },
      content: [],
    }
  },
}
