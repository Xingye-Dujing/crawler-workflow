import { AssistantRuntimeProvider, Thread, useLocalRuntime } from '@assistant-ui/react'
import { productAdapter } from './adapter'

export default function App() {
  const runtime = useLocalRuntime(productAdapter)
  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <div className="shell">
        <header className="shell-head">
          <strong>采析绘 · 助手</strong>
          <span>assistant-ui 预览（/ai2）</span>
        </header>
        <Thread />
      </div>
    </AssistantRuntimeProvider>
  )
}
