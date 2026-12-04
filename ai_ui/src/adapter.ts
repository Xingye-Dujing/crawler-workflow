import type { ChatModelAdapter } from '@assistant-ui/react'

const CONVERSATION_KEY = 'cixi.ai.conversation'

function textOf(message: { content?: readonly { type: string; text?: string }[] }): string {
  return (message.content ?? [])
    .filter((part) => part.type === 'text')
    .map((part) => part.text ?? '')
    .join('')
}

/**
 * The one piece of glue between assistant-ui and the product: POST /chat and translate its SSE
 * events into assistant-ui content deltas. Everything else (message list, composer, streaming,
 * tool cards, attachments) comes from the library.
 */
export const productAdapter: ChatModelAdapter = {
  async *run({ messages, abortSignal }) {
    const text = textOf(messages[messages.length - 1] as never)
    const response = await fetch('/api/ai/ws/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        text,
        conversation_id: localStorage.getItem(CONVERSATION_KEY) ?? '',
        provider: localStorage.getItem('cixi.ai.provider') ?? 'ollama',
        model: localStorage.getItem('cixi.ai.model') ?? 'qwen3.5:4b',
        stream: true,
      }),
      signal: abortSignal,
    })
    if (!response.ok || !response.body) {
      throw new Error(`请求失败：${response.status}`)
    }

    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    let full = ''

    while (true) {
      const { done, value } = await reader.read()
      if (done) return
      buffer += decoder.decode(value, { stream: true })
      let boundary = buffer.indexOf('\n\n')
      while (boundary >= 0) {
        const frame = buffer.slice(0, boundary)
        buffer = buffer.slice(boundary + 2)
        boundary = buffer.indexOf('\n\n')
        for (const line of frame.split('\n')) {
          if (!line.startsWith('data:')) continue
          const event = JSON.parse(line.slice(5).trim())
          if (event.type === 'meta' && event.conversation_id) {
            localStorage.setItem(CONVERSATION_KEY, event.conversation_id)
          } else if (event.type === 'text') {
            full += event.text
            yield { content: [{ type: 'text' as const, text: full }] }
          } else if (event.type === 'thinking') {
            // Reasoning is shown as a collapsed note until the shell has a dedicated part.
            full += event.text
            yield { content: [{ type: 'text' as const, text: full }] }
          } else if (event.type === 'error') {
            throw new Error(event.error || event.message || '模型调用失败')
          } else if (event.type === 'done') {
            return
          }
        }
      }
    }
  },
}
