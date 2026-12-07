"""The AI workspace's own words: providers, capabilities, refusals and agent states.

The browser catalogue carries the UI vocabulary in ``static/js/i18n/ai.js``; these entries are
what the server says when it refuses a provider, a capability, a skill or a plugin. Keeping the
two tables separate is deliberate: a provider name is echoed by the server in an API answer and
also rendered by the page, and a single missing key must be visible in both places.
"""

ZH = {
    'trace.intro': (
        '这里记录节点向模型发出的每一条提示与回答。你可以在本对话里修改内容；'
        '确认后可从该节点继续重跑。Token 数为估算，不是账单数字。'
    ),
    'trace.opened': '已为节点 {node} 打开可见追踪对话：{id}',
    'trace.finished': '节点 {node} 已完成（{rows} 行）。如不满意，可在本对话里继续调整，再确认重跑。',
    'trace.streamingPrefix': '（本次调用估算：提示 {prompt} 字 ≈ {ptokens} token，回答生成中… 非账单数字）\n',
    'trace.usageNote': (
        '（本次调用估算：提示 {prompt} 字 ≈ {ptokens} token，回答 {answer} 字 ≈ {atokens} token；非账单数字）\n'
    ),
    'trace.sampleInput': '输入样本',
    'trace.sampleOutput': '输出样本',
    'trace.resultDefault': '节点已完成；如不满意，请继续在对话里修改，再确认重跑。',
    'trace.unavailable': '追踪对话不可用，节点照常执行：{err}',
    'trace.writeFailed': '写入追踪对话失败，节点照常执行：{err}',
    'trace.finishFailed': '收尾追踪对话失败，节点结果不受影响：{err}',
    'ai.traceNoResult': '这条追踪还没有已定稿的节点结果，先让节点跑完再套用',
    'ai.provider.deepseek': 'DeepSeek 直连',
    'ai.provider.opencode_go': 'OpenCode Go',
    'ai.provider.opencode_zen': 'OpenCode Zen',
    'ai.provider.openrouter': 'OpenRouter',
    'ai.provider.ollama': '本地 Ollama',
    'ai.providerNote.deepseek': (
        '正式 API：deepseek-flash（V4.1 Flash，1M 上下文）支持深度思考、联网搜索、读链接、文件、安全审核与会话标题；'
        'deepseek-v4-pro 是纯文本模型。价格以美元计，分高峰/非高峰两档；联网搜索与抓页的服务端调用本身免费。'
    ),
    'ai.providerNote.opencode_go': (
        'OpenCode Go 订阅通道（Go / Go Plus / Go Teams），面向编码代理流量，通用分析对话可能被限流；'
        '这里只列出能用 Chat Completions 调用的模型，用量从套餐额度里扣。'
    ),
    'ai.providerNote.opencode_zen': (
        'OpenCode Console（Zen）目录：按量付费的额度，另有免费档。Zen 用 Console 自己的 Key（与 Go 订阅的 Key 不同）。'
        '免费档模型按官方说明可能需要官方客户端，网关拒绝时会原样报出原因；模型列表每次从 /zen/v1/models 实时读取，'
        '只列能用 Chat Completions 调用的模型。'
    ),
    'ai.providerNote.openrouter': '现有 OpenAI 兼容通道；免费模型可用，但没有服务端联网与文件能力。',
    'ai.providerNote.ollama': '本机守护进程；云端模式无法使用。',
    # Artifact change previews: the server describes what an apply would do, by named source.
    'ai.preview.title': '变更预览',
    'ai.preview.file': '要在查看器中打开的文件：{name}',
    'ai.preview.add': '新增',
    'ai.preview.change': '覆盖',
    'ai.preview.remove': '移除',
    'ai.preview.changeSummary': '将新增 {added} 个节点、覆盖 {changed} 个、移除 {removed} 个、新增 {wires} 条连线',
    'ai.preview.noChange': '与当前画布一致，应用不会改变任何节点',
    'ai.preview.replaceNote': '应用会用草稿替换整个画布：未出现在草稿里的节点会被移除。',
    'ai.preview.wireStep': '连线：新增 {added} 条、移除 {removed} 条',
    'ai.preview.wireDetail': '按节点 id 连接；只保留草稿里的连线',
    'ai.preview.moreSteps': '还有 {n} 项改动未列出',
    'ai.preview.typeChanged': '类型 {old} → {new}',
    'ai.preview.paramsChanged': '参数 {keys}',
    'ai.preview.titleChanged': '标题',
    'ai.preview.memory': '写入长期记忆：{text}',
    'ai.preview.memoryItem': '一条记忆',
    'ai.preview.chars': '{n} 字',
    'ai.preview.monitor': '布防监控：监听 {events}',
    'ai.preview.monitorItem': '一条监控规则',
    'ai.preview.monitorNote': '监控不会自行消耗 Token；触发时只把事件事实交给模型。',
    'ai.preview.chart': '渲染图表：{type} · 数据集 {dataset}',
    'ai.preview.chartItem': '一张图表',
    'ai.preview.noColumns': '未指定列名',
    'ai.preview.uiBlockTitle': '结构化结果',
    'ai.preview.uiBlockSummary': '将显示 {n} 个块（只读，不改变任何状态）',
    'ai.preview.uiBlockItem': '只读展示',
    'ai.uiBlockInvalid': '块结构无法绘制：{detail}',
    'ai.preview.unknown': '工件类型 {kind_name} 没有可预览的变更',
    'ai.preview.refused': '草稿未通过校验：{detail}',
    'ai.unknownProvider': '未知的 AI 供应商：{provider}',
    'ai.unauthorized': '供应商拒绝了凭据（401/403）；检查 API Key 是否有效。',
    'ai.keyMissing': '请先填写 API Key。',
    'ai.providerCoolingDown': '该供应商连续失败，已暂停 {seconds} 秒；稍后再试，或在设置里换一个供应商。',
    'ai.exportEyebrow': '采析绘 · AI 对话',
    'ai.exportYou': '你',
    'ai.exportAssistant': '助手',
    'ai.exportMessage': '消息',
    'ai.exportTrace': '过程 · {n} 条',
    'ai.exportGenerated': '导出于 {when}',
    'ai.exportFooter': '由采析绘导出 · 静态页面，可离线阅读',
    'ai.exportMessages': '{n} 条消息',
    'ai.pluginHostRefused': '插件工具只能访问它声明的主机；这次请求指向 {host}。',
    'ai.pluginNetwork': '插件工具请求失败：{detail}',
    'ai.pluginSecretMissing': '插件工具需要一个保存在环境变量里的密钥（{name}），当前没有设置。',
    'ai.mcpUnreachable': '远程 MCP 服务不可用：{detail}',
    'ai.mcpError': '远程 MCP 服务返回错误：{detail}',
    'ai.mcpBadResponse': '远程 MCP 服务返回了无法解析的数据：{detail}',
    'plugin.skipped': '插件 {plugin} 已跳过：{detail}',
    'ai.quota': '供应商账户余额不足（402）。',
    'ai.modelMissing': '供应商没有这个模型（404）：{detail}',
    'ai.rateLimit': '供应商限流（429）；稍后重试或换一个模型。',
    'ai.badRequest': '供应商拒绝了请求（400）：{detail}',
    'ai.server': '供应商服务端错误：{detail}',
    'ai.http': '供应商返回 HTTP {status}：{detail}',
    'ai.network': '连接供应商失败：{detail}',
    'ai.badResponse': '供应商返回了无法解析的数据：{detail}',
    'ai.turnFailed': '本轮没有完成：{detail}',
    'ai.workflowDraftInvalid': '工作流草稿无法载入：{detail}',
    'ai.workflowSaveFailed': '工作流无法保存到本账号的 workflows 目录：{detail}',
    'ai.auditLog': 'AI 操作审计：{action} {name}（账号 {account}，会话 {conversation}）',
    # The operation ledger line is a record, not a sentence: the same greppable key=value shape in
    # either language, so an operator can search it and a test can assert on the fields.
    'ai.operationAudit': (
        'operation={operation} caller={caller} account={account} dry_run={dry_run} result={result} args=[{args}]'
    ),
    'ai.auditLedgerFailed': '审计账本写入失败，本次操作本身已经执行。',
    'ai.agentModeUnsupported': '未知模式“{detail}”；可用 build（读写）或 plan（只读提案）。',
    'ai.turnRunning': '这个会话还有一轮在运行：等它结束，或先停止再发送。',
    'ai.turnPaused': '这一轮在等你回答上面的问题；回答完再发送新消息。',
    'ai.answerStale': '这个问题已经回答过了，或这一轮已经结束。',
    'ai.answerUnsupported': '这张卡片同时带着多个待批动作，当前面板无法一次性回答。',
    'ai.steerUnavailable': '这一轮已经结束，补充没有送出去；可以把它作为下一条消息发送。',
    'workspace.groupRefused': '这个产物分组已经是空目录或不可读，无法挂载。',
    'ai.confirmDeleteConversation': '删除这个会话？对话记录会被永久删除，无法恢复。',
    'ai.confirmDeleteTitle': '删除会话',
    'conversation.unknown': '这个会话已经不存在了（可能已在另一个窗口删除）。',
    'turn.unknown': '找不到这一轮对话。',
    'skill.unknown': '找不到这个技能。',
    'skill.idRequired': '技能需要一个小写 id（字母开头，可含 . _ -）。',
    'skill.idInvalid': '技能 id 不合法：以小写字母开头，只能含小写字母、数字、点、下划线或短横线。',
    'skill.builtinConflict': '这是内置技能，不能覆盖；请先派生。',
    'skill.codeRefused': '用户技能只能写提示词，不能包含 import/from 代码。',
    'memory.tooLong': '这条记忆太长了；请删短后再保存。',
    'memory.full': '记忆数量已达上限；先删除一些再保存。',
    'workspace.pathMissing': '工作文件夹不存在或不可读。',
    'workspace.notDirectory': '这个路径不是文件夹。',
    'workspace.needsConversation': '先打开一个会话，再设置它的工作文件夹。',
    'plugin.invalid': '插件清单不合法。',
    'plugin.duplicate': '已安装同 id 的插件。',
    'plugin.builtinConflict': '内置插件不能被替换。',
    'plugin.codeCloudRefused': '云端模式不允许本地代码插件。',
    'attachment.unknownFile': '找不到附件文件。',
    'attachment.badShape': '附件格式不正确。',
    'attachment.badData': '附件内容无法解析。',
    'recipe.none': '这个会话没有正在执行的配方。',
    'recipe.done': '这个配方已经结束。',
    'retry.noUserTurn': '没有可重跑的用户消息。',
    'ai.artifactClientApply': '这个产物需要在对话卡片里点击应用；服务端没有对应的写入器。',
    'ai.branchUnknown': '找不到要分支的消息。',
    'ai.branchFailed': '分支没有建立：{detail}',
    'ai.planReadOnly': '本轮是计划模式（只读）：写文件和执行命令被拒绝；请用 present_artifact 提出方案。',
    'ai.thinkingUnsupported': '当前供应商/模型不支持深度思考（{detail}）。关掉“深度思考”再发送。',
    'ai.commandEmpty': '命令为空。',
    'ai.commandShell': '命令里不能有 shell 字符（{char}）：这里没有 shell，只接受一个程序和它的参数。',
    'ai.commandUnparsable': '命令行无法解析：{detail}',
    'ai.commandNotAllowed': '“{name}”不在允许的命令清单里。',
    'ai.commandMissing': '在 PATH 里找不到“{name}”。',
    'ai.commandSpawnFailed': '程序启动失败：{detail}',
    'conversation.otherProject': '这条会话属于另一个项目；先打开那个项目再继续。',
    'ai.workflowNotFound': '找不到工作流“{name}”。',
    'ai.workflowNodeNotFound': '工作流“{name}”里没有节点“{node}”。',
    'ai.workflowNameTaken': '已有同名工作流“{name}”；没有覆盖。',
    'ai.workflowRunFailed': '启动工作流“{name}”失败：{detail}',
    'ai.workflowStopFailed': '停止当前运行失败：{detail}',
    'ai.exportNotFound': '导出目录里找不到“{name}”。',
    'ai.exportSaveFailed': '导出文件无法写入本账号的导出目录：{detail}',
    'ai.memoryDraftRefused': '记忆提案需要一段非空的 text，且不超过 {limit} 字；请改短后重新提议。',
    'ai.datasetTooBig': '数据超过单表上限，未导入：{detail}',
    'ai.workspaceCloud': '云端模式没有用户本机文件系统，工作文件夹、导入和命令都不可用。',
    'ai.rerunArgs': '重跑需要 run_id、workflow_name 和 node_id 三个参数。',
    'ai.rerunNoWorkflow': '找不到这次运行对应的已保存工作流：{name}。它可能从未保存，或文件已被删除、改名。',
    'ai.rerunUnsaved': '这条运行没有对应的已保存工作流，无法从文件重跑；请先保存画布。',
    'ai.rerunCanvasChanged': (
        '已保存的画布与这条运行的记录不一致（文件或画布改过了），不能在这条运行上重跑；'
        '请用“继续”运行当前画布，或打开当时的工作流。'
    ),
    'ai.rerunNoNode': '这条运行里没有这个节点：{node}',
    'ai.rerunNoRun': '找不到可重跑的运行记录。',
    'ai.rerunRunLive': '这条运行还在进行中，不能重跑它的节点；先停止或等它结束。',
    'ai.rerunNoRows': '该节点没有可重跑的结果：{node}',
    'ai.rerunStarted': '已开始重跑节点 {node}',
    'ai.workspaceNotFound': '找不到这个文件夹：{path}',
    'ai.workspaceNotFile': '这不是一个文件：{path}',
    'ai.workspaceUnreadable': '无法读取 {path}：{detail}',
    'ai.workspaceUnsupported': '不支持把这个文件导入为数据集：{name}',
    'ai.workspaceParseFailed': '无法解析 {name}：{detail}',
    'ai.workspaceMultiSheet': '“{name}”有多个工作表（{sheets}），请指明要哪一个，或先另存为单表。',
    'ai.workspace.pickTitle': '选择 AI 工作文件夹',
    'ai.pickUnavailable': (
        '这台机器没有可用的系统文件夹窗口（Windows 用 PowerShell，macOS 用 osascript，'
        'Linux 用 zenity 或 kdialog）。请在上方列表里逐层选择。'
    ),
    'ai.pickTimeout': '系统文件夹窗口超过 {seconds} 秒没有返回，已放弃；需要的话再点一次。',
    'ai.localCloud': '云端模式没有本机模型守护进程，{provider} 不可用；请改用 DeepSeek、OpenCode Go 或 OpenRouter。',
    'ai.noKey': '这个供应商需要 API Key，先在 AI 设置里填写。',
    'ai.monitorEvent': '监控事件“{event}”不存在；可用：run.started、node.finished、run.finished、run.log。',
    'ai.monitorStatus': '监控状态“{status}”不存在；可用：done、restored、partial、failed、skipped。',
    'ai.monitorOutcome': '运行结果“{outcome}”不存在；可用：completed、failed、interrupted。',
    'ai.monitorNeedle': '监控 run.log 必须给出 console_contains 关键字，否则每一行都会触发。',
    'ai.monitorRows': '监控的行数/次数阈值必须是整数。',
    'ai.pythonCloud': '共享云主机不允许执行用户 Python；请在本机网页版或桌面版使用 Python 扩展。',
    'ai.pythonDisabled': '先在设置里开启“允许 AI 执行 Python”。',
    'ai.pythonMissing': '没有检测到可用的 Python 3 解释器；请在设置里指定路径，或允许下载。',
    'ai.pythonSpawnFailed': '无法启动 Python：{detail}',
    'ai.pythonUnknown': '找不到脚本：{script}',
    'ai.pythonBadId': '脚本 id 只能是小写字母、数字、下划线，且以字母开头：{script}',
    'ai.pythonBuiltin': '内置脚本不能覆盖；请先 Fork 成自己的脚本。',
    'ai.pythonForkExists': '目标脚本已存在；换一个 id，或明确要求覆盖：{script}',
    'ai.pythonNoName': '脚本需要名称：{script}',
    'ai.pythonNoCode': '脚本需要代码：{script}',
    'ai.pythonTooLarge': '脚本超过 {kb} KB 上限：{script}',
    'ai.pythonArgs': '节点参数必须是 JSON 对象：{script}',
    'ai.pythonBadNumber': '节点参数 {field} 必须是正整数：{value}',
    'ai.pythonTimeout': '脚本运行超过 {seconds} 秒，已终止。',
    'ai.pythonFailed': '脚本退出码 {code}：{detail}',
    'ai.pythonOutput': '脚本“{label}”第 {line} 行输出不是 JSON 对象。',
    'ai.pythonNoOutput': '脚本“{script}”没有写输出文件；零行也必须创建 CIXI_OUTPUT。',
    'ai.pythonPath': '脚本工作区路径不合法：{path}',
    'ai.pythonFileLarge': '文件超过 {kb} KB：{path}',
    'ai.pythonInstallWindows': '只有 Windows 桌面版提供自动下载；其他系统请先安装 Python 3。',
    'ai.pythonInstallUrl': '下载地址不可用：{url}',
    'ai.pythonInstallSize': '下载内容超过 {mb} MB 上限，已中止。',
    'ai.pythonInstallChecksum': '下载的 Python 包校验失败，已中止；请稍后重试。',
    'ai.pythonOutputTruncated': '…（输出已截断）',
    'ai.skillUnavailable': '技能“{skill}”需要“{capability}”，而 {provider} 不提供它。',
    'ai.skillCodeLocal': '技能“{skill}”需要读取仓库源码，只在本地网页版（源码运行）可用；桌面版与云端不提供。',
    'ai.skillLocalOnly': '技能“{skill}”需要本机环境（本地 CLI 与运行时），云端不提供。',
    'ai.skillPythonLocal': '技能“{skill}”需要 Python 扩展：请在本机网页版/桌面版开启“允许 AI 执行 Python”。',
    'ai.skillUnknown': '未知技能：{skill}',
    'ai.skillKindBad': '“{kind_name}”不是能力类型；可选：{kinds}。',
    'ai.skillBadTool': '技能“{skill}”引用了不存在的工具：{tool}',
    'ai.skillBadContext': '技能“{skill}”引用了不存在的上下文来源：{source}',
    'ai.toolRefused': '工具“{tool}”被拒绝：{reason}',
    'ai.chartSpecRefused': '图表方案无法渲染：{reason}',
    'ai.cancelled': '已停止生成。',
    'ai.attachEmpty': '文件“{name}”是空的，没有可读内容。',
    'ai.attachConvert': '旧版 {format} 文件无法直接读取文字；请另存为 .docx/.pptx 或 PDF 后再上传。',
    'ai.attachTableTooBig': '表格“{name}”有 {mb} MB，超过本地解析上限 {limit} MB；请先拆小或改用数据集上传。',
    'ai.attachUnreadable': '文件“{name}”读不出文字（可能已损坏或格式不受支持）。',
    'ai.attachNoText': '文件“{name}”里没有可提取的文字（可能是扫描版 PDF）；请先转成可复制文字的 PDF。',
    'ai.attachLocked': '这个 PDF 有密码保护，无法提取文字。',
    'ai.imageTooLarge': '图片“{name}”压缩后仍有 {mb} MB，超过 {limit} MB 的内联上限。',
    'ai.searchQuery': '搜索词必须是 1～128 个字符。',
    'ai.fetchUrl': '抓取地址必须是带 host 的 HTTP/HTTPS URL，且不能带用户名或密码。',
    'ai.fetchBlocked': 'Fetch 被安全策略拒绝。',
    'ai.fetchNotFound': 'Fetch 没有取得可用的网页正文。',
    'ai.codeCloudRefused': '源码检索只在本地/桌面可用；云端模式不可读取服务端源码。',
    'ai.datasetAccessNeeded': (
        '读取数据集 {dataset} 的多行内容需要先征得同意：调用 request_dataset_access 申请；'
        'dataset_peek 仍可免费看 5 行预览。'
    ),
    'ai.datasetGrantExhausted': (
        '本会话对数据集 {dataset} 的读取授权已用完（已读 {rows_read} / {max_rows} 行）；'
        '需要更多请再次调用 request_dataset_access。'
    ),
    'ai.datasetEmpty': '这个数据集没有行可读。',
    # ── external agent runtimes (a turn can run on a CLI the owner already pays for) ──
    'ai.runtimeMissing': '找不到外部 Agent 程序“{runtime}”。请先安装，或用环境变量 {env} 指定它的完整路径。',
    'ai.runtimeCloud': '外部 Agent 只能在本机运行；云端模式不能用“{runtime}”。',
    'ai.runtimeUnknown': '没有这个外部 Agent：“{runtime}”。',
    'ai.runtimeAuth': '外部 Agent 还没有登录。先在它自己的终端里登录一次，再回来发送。',
    'ai.runtimeError': '外部 Agent 报错：{detail}',
    'ai.runtimeTimeout': '外部 Agent 超时没有回应，已结束。{detail}',
    'ai.runtimeExited': '外部 Agent 进程提前退出。{detail}',
    'ai.runtimeProtocol': '外部 Agent 的协议回答不完整：{detail}',
    'ai.runtimeRefused': '外部 Agent“{runtime}”拒绝继续这一轮。',
    'ai.runtimeEmptyPrompt': '这一轮没有可发送的内容。',
    'ai.runtimeUnsupported': '外部 Agent 请求了本客户端不提供的能力：{method}',
    'ai.mcpScope': '工具 {tool} 超出本轮权限（{scope}）；需要更高权限请在发送前改选权限档。',
    # ── the real browser (an open-world reader, local/desktop only) ──
    'ai.browserCloud': '真机浏览器只能在本机/桌面运行；云端主机没有可驱动的 Chrome。',
    'ai.browserDisabled': 'AI 真机浏览器已在设置里关闭（ai_allow_browser）。',
    'ai.browserUnavailable': '浏览器没有启动：{detail}',
    'ai.browserUrlMissing': '没有给出要打开的网址。',
    'ai.browserUrlScheme': '只能打开 http/https 网址，这里收到的是“{scheme}”。',
    'ai.browserUrlCredentials': '网址里不能带用户名或密码。',
    'ai.browserUrlPrivate': '拒绝访问本机/内网地址“{host}”：AI 浏览器不允许请求这台机器自己的服务。',
    'ai.browserTimeout': '打开“{url}”超时，页面没有在预算内到达。',
    'ai.browserUnreachable': '打不开“{url}”：{detail}',
    'ai.browserUnreadable': '页面已打开但读不到内容：{url}（{detail}）',
    'ai.browserTarget': '第 {index} 号元素不在这一页的可点列表里（序号按最近一次读取重新编号）。',
    'ai.browserTargetGone': '第 {index} 号元素已经不在了；页面可能已刷新，请重新用 browser_open 读一次。',
    'ai.browserAction': '不支持的动作“{action}”；可用：click/type/press/scroll/back/wait。',
    'ai.browserActionFailed': '执行 {action} 失败：{detail}',
    'ai.browserShotEmpty': '截图是空的，没有保存。',
    'ai.browserShotUnknown': '截图编号“{shot}”不合法。',
    'ai.browserShotGone': '截图 {shot} 不在了（可能已被清理或属于别的账号）。',
    'ai.browserSiteUnknown': '没有这个检索源：“{site}”。',
    'ai.browserSearchWall': '“{site}”返回的是登录墙或风控页（{verdict}），不是结果页；这不是“没有结果”。',
    'ai.browserSearchLayout': '“{site}”的结果页读不出条目（页面结构可能变了）：{detail}',
    'ai.browserSearchFailed': '所有检索源都没有取到结果：{tried}',
    'ai.browserScholarQuery': '文献检索词最多 {limit} 个字符。',
    'ai.browserScholarUnknown': '没有这个文献源：{source}；可用：openalex、crossref、arxiv、pubmed、cnki。',
    'ai.browserScholarFailed': '所有文献源都没有取到结果：{tried}',
    'ai.browserScholarBusy': '“{source}”正在限流（HTTP 429），稍后再试或换一个源。',
    'ai.browserScholarSource': '“{source}”没有返回可用结果：{detail}',
    'ai.browserScholarLogin': '“{source}”需要先用默认账号保存一次登录（Cookie），再让 AI 检索。',
    'ai.browserScholarEmpty': '这次检索没有取到任何记录（{query}）：{tried}',
    'ai.browserTermQuery': '术语最多 {limit} 个字符。',
    'ai.browserTermUnknown': '没有这个术语源：{source}；可用：baike、wikipedia_zh、wikipedia_en。',
    'ai.browserTermMissing': '没有查到“{term}”的释义（{tried}）。',
    'ai.browserCollectNoTargets': '没有给出要采集的检索词或网址。',
    'ai.browserCollectEmpty': '这次采集没有可用页面（{query}，失败 {failed} 个）；它们的原因在 failed 里。',
    'ai.browserWallPage': '“{url}”是登录墙或风控页（{verdict}），没有正文可存。',
    'ai.browserEmptyPage': '“{url}”没有可读正文（可能整页由脚本绘制，或仍在加载）。',
}

EN = {
    'trace.intro': (
        'Every prompt and answer this node sends to the model appears here. '
        'You can edit the content and resume the run from the node after confirming. '
        'Token counts are estimates, not billed units.'
    ),
    'trace.opened': 'Opened a visible trace conversation for node {node}: {id}',
    'trace.finished': (
        'Node {node} finished ({rows} rows). If you want changes, keep talking here, then confirm and rerun.'
    ),
    'trace.streamingPrefix': '(Estimated: prompt {prompt} chars ~ {ptokens} tokens, answering... not billed)\n',
    'trace.usageNote': (
        '(Estimated: prompt {prompt} chars ~ {ptokens} tokens, answer {answer} chars ~ {atokens} tokens; not billed)\n'
    ),
    'trace.sampleInput': 'Input sample',
    'trace.sampleOutput': 'Output sample',
    'trace.resultDefault': 'Node finished; keep talking here to adjust it, then confirm and rerun.',
    'trace.unavailable': 'Trace conversation unavailable; the node runs as usual: {err}',
    'trace.writeFailed': 'Writing the trace failed; the node runs as usual: {err}',
    'trace.finishFailed': 'Closing the trace failed; the node result is unaffected: {err}',
    'ai.traceNoResult': 'This trace has no settled node result yet; let the node finish before applying one',
    'ai.provider.deepseek': 'DeepSeek API',
    'ai.provider.opencode_go': 'OpenCode Go',
    'ai.provider.opencode_zen': 'OpenCode Zen',
    'ai.provider.openrouter': 'OpenRouter',
    'ai.provider.ollama': 'Local Ollama',
    'ai.providerNote.deepseek': (
        'Official API: deepseek-flash (V4.1 Flash, 1M context) adds thinking, web search, link reading, '
        'files, safety and titles; deepseek-v4-pro is text-only. USD pricing at peak/off-peak rates; '
        'server-side search and fetch calls are free.'
    ),
    'ai.providerNote.opencode_go': (
        'OpenCode Go subscription (Go / Go Plus / Go Teams), tuned for coding-agent traffic; general '
        'analysis chat may be rate-limited. Only Chat Completions models are listed; usage draws on '
        'the plan allowance.'
    ),
    'ai.providerNote.opencode_zen': (
        'OpenCode Console (Zen): pay-per-use credits plus a free tier. Zen takes its own Console key, '
        "not the Go subscription's. The official docs say free-tier models may require the OpenCode "
        "client, and a refusal is the gateway's own sentence. The list is read live from "
        '/zen/v1/models; only Chat Completions models are listed.'
    ),
    'ai.providerNote.openrouter': (
        'The existing OpenAI-compatible route; free models work, but there is no server-side web or file capability.'
    ),
    'ai.providerNote.ollama': 'The local daemon; unavailable in cloud mode.',
    # Artifact change previews: the server describes what an apply would do, by named source.
    'ai.preview.title': 'Changes to apply',
    'ai.preview.file': 'File to open in the viewer: {name}',
    'ai.preview.add': 'Add',
    'ai.preview.change': 'Overwrite',
    'ai.preview.remove': 'Remove',
    'ai.preview.changeSummary': 'Adds {added} node(s), overwrites {changed}, removes {removed}, adds {wires} wire(s)',
    'ai.preview.noChange': 'This workflow matches the canvas; applying it changes nothing.',
    'ai.preview.replaceNote': 'Applying the draft replaces the whole canvas: a node it omits is removed.',
    'ai.preview.wireStep': 'Wires: {added} added, {removed} removed',
    'ai.preview.wireDetail': "Joined by node id; only the draft's wires survive",
    'ai.preview.moreSteps': '{n} more change(s) not listed',
    'ai.preview.typeChanged': 'type {old} → {new}',
    'ai.preview.paramsChanged': 'params {keys}',
    'ai.preview.titleChanged': 'title',
    'ai.preview.memory': 'Store in long-term memory: {text}',
    'ai.preview.memoryItem': 'One memory',
    'ai.preview.chars': '{n} chars',
    'ai.preview.monitor': 'Arm a monitor for: {events}',
    'ai.preview.monitorItem': 'One monitor rule',
    'ai.preview.monitorNote': (
        'A monitor never spends a token on its own; a trigger only hands event facts to the model.'
    ),
    'ai.preview.chart': 'Render chart: {type} · dataset {dataset}',
    'ai.preview.chartItem': 'One chart',
    'ai.preview.noColumns': 'No columns named',
    'ai.preview.uiBlockTitle': 'Structured result',
    'ai.preview.uiBlockSummary': 'Shows {n} block(s); read-only, it changes nothing',
    'ai.preview.uiBlockItem': 'Read-only display',
    'ai.uiBlockInvalid': 'The block cannot be drawn: {detail}',
    'ai.preview.unknown': 'Artifact kind {kind_name} has no preview',
    'ai.preview.refused': 'The draft failed validation: {detail}',
    'ai.unknownProvider': 'Unknown AI provider: {provider}',
    'ai.unauthorized': 'The provider rejected the credentials (401/403); check the API key.',
    'ai.keyMissing': 'Add an API key first.',
    'ai.providerCoolingDown': (
        'This provider failed repeatedly; paused for {seconds}s. Try again later or switch provider.'
    ),
    'ai.exportEyebrow': 'CaiXiHui · AI conversation',
    'ai.exportYou': 'You',
    'ai.exportAssistant': 'Assistant',
    'ai.exportMessage': 'Message',
    'ai.exportTrace': 'Process · {n} entries',
    'ai.exportGenerated': 'Exported {when}',
    'ai.exportFooter': 'Exported by CaiXiHui · a static page, readable offline',
    'ai.exportMessages': '{n} messages',
    'ai.pluginHostRefused': 'A plugin tool may only reach the hosts it declares; this call names {host}.',
    'ai.pluginNetwork': 'The plugin tool request failed: {detail}',
    'ai.pluginSecretMissing': 'This plugin tool needs a secret from the environment ({name}); it is not set.',
    'ai.mcpUnreachable': 'The remote MCP server is unreachable: {detail}',
    'ai.mcpError': 'The remote MCP server returned an error: {detail}',
    'ai.mcpBadResponse': 'The remote MCP server returned data this client cannot parse: {detail}',
    'plugin.skipped': 'Plugin {plugin} was skipped: {detail}',
    'ai.quota': 'The provider account is out of quota (402).',
    'ai.modelMissing': 'The provider does not have that model (404): {detail}',
    'ai.rateLimit': 'The provider rate-limited the request (429); retry later or switch models.',
    'ai.badRequest': 'The provider rejected the request (400): {detail}',
    'ai.server': 'The provider failed on its side: {detail}',
    'ai.http': 'The provider answered HTTP {status}: {detail}',
    'ai.network': 'Could not reach the provider: {detail}',
    'ai.badResponse': 'The provider returned unreadable data: {detail}',
    'ai.turnFailed': 'This turn did not finish: {detail}',
    'ai.workflowDraftInvalid': 'The workflow draft cannot be loaded: {detail}',
    'ai.workflowSaveFailed': 'The workflow could not be written to this account’s workflows folder: {detail}',
    'ai.auditLog': 'AI audit: {action} {name} (account {account}, conversation {conversation})',
    # A record, not prose: identical in both languages so `grep operation=` keeps working.
    'ai.operationAudit': (
        'operation={operation} caller={caller} account={account} dry_run={dry_run} result={result} args=[{args}]'
    ),
    'ai.auditLedgerFailed': 'The audit ledger could not be written; the operation itself already ran.',
    'ai.agentModeUnsupported': 'Unknown mode “{detail}”; use build (read/write) or plan (read-only proposals).',
    'ai.turnRunning': 'This conversation already has a turn running: wait for it, or stop it and send again.',
    'ai.turnPaused': 'This turn is waiting for your answer above; answer it before sending another message.',
    'ai.answerStale': 'This question was already answered, or the turn has ended.',
    'ai.answerUnsupported': 'This card carries several decisions at once, and the panel cannot answer them together.',
    'ai.steerUnavailable': 'That turn has already ended; the note was not sent. Send it as the next message instead.',
    'workspace.groupRefused': 'The artifact group is empty or unreadable, so it cannot be mounted.',
    'ai.confirmDeleteConversation': (
        'Delete this conversation? Its transcript is removed permanently and cannot be restored.'
    ),
    'ai.confirmDeleteTitle': 'Delete conversation',
    'conversation.unknown': 'That conversation no longer exists (it may have been deleted in another window).',
    'turn.unknown': 'That turn no longer exists.',
    'skill.unknown': 'That skill no longer exists.',
    'skill.idRequired': 'A skill needs a lowercase id (start with a letter; . _ - are allowed).',
    'skill.idInvalid': (
        'That skill id is invalid: start with a lowercase letter and use only lowercase letters, '
        'digits, dots, underscores or dashes.'
    ),
    'skill.builtinConflict': 'A built-in skill cannot be overwritten; fork it first.',
    'skill.codeRefused': 'A user skill is prompt text only; import/from code is not allowed.',
    'memory.tooLong': 'That memory is too long; shorten it and save again.',
    'memory.full': 'The memory list is full; delete one before saving another.',
    'workspace.pathMissing': 'The working folder does not exist or cannot be read.',
    'workspace.notDirectory': 'That path is not a folder.',
    'workspace.needsConversation': 'Open a conversation before choosing its working folder.',
    'plugin.invalid': 'The plugin manifest is invalid.',
    'plugin.duplicate': 'A plugin with that id is already installed.',
    'plugin.builtinConflict': 'A built-in plugin cannot be replaced.',
    'plugin.codeCloudRefused': 'Cloud mode does not allow local code plugins.',
    'attachment.unknownFile': 'That attachment could not be found.',
    'attachment.badShape': 'The attachment has the wrong shape.',
    'attachment.badData': 'The attachment could not be read.',
    'recipe.none': 'This conversation has no running recipe.',
    'recipe.done': 'This recipe has already finished.',
    'retry.noUserTurn': 'There is no user message to retry.',
    'ai.artifactClientApply': (
        'This artifact is applied from its card in the conversation; the server has no writer for it.'
    ),
    'ai.branchUnknown': 'That message is no longer in this conversation.',
    'ai.branchFailed': 'The branch could not be created: {detail}',
    'ai.planReadOnly': (
        'This turn is plan mode (read-only): writes and commands are refused; propose an artifact instead.'
    ),
    'ai.thinkingUnsupported': (
        'The selected provider/model does not support deep thinking ({detail}). Turn it off and send again.'
    ),
    'ai.commandEmpty': 'The command is empty.',
    'ai.commandShell': (
        'A shell character ({char}) is not allowed: there is no shell here — pass one program and its arguments.'
    ),
    'ai.commandUnparsable': 'The command line could not be parsed: {detail}',
    'ai.commandNotAllowed': '“{name}” is not on the command allowlist.',
    'ai.commandMissing': '“{name}” was not found on PATH.',
    'ai.commandSpawnFailed': 'The program could not be started: {detail}',
    'conversation.otherProject': 'This conversation belongs to another project; open that project and continue there.',
    'ai.workflowNotFound': 'No saved workflow named “{name}”.',
    'ai.workflowNodeNotFound': 'Workflow “{name}” has no node “{node}”.',
    'ai.workflowNameTaken': 'A workflow named “{name}” already exists; nothing was overwritten.',
    'ai.workflowRunFailed': 'The workflow “{name}” could not start: {detail}',
    'ai.workflowStopFailed': 'The live run could not be stopped: {detail}',
    'ai.exportNotFound': 'No exported file named “{name}”.',
    'ai.exportSaveFailed': 'The export could not be written to this account’s export folder: {detail}',
    'ai.memoryDraftRefused': (
        'A memory proposal needs non-empty text of at most {limit} characters; shorten it and propose it again.'
    ),
    'ai.datasetTooBig': 'The table is above the single-table limit and was not imported: {detail}',
    'ai.workspaceCloud': (
        'A cloud host has no user filesystem, so the working folder, local imports and commands are unavailable.'
    ),
    'ai.rerunArgs': 'A rerun needs all three: run_id, workflow_name and node_id.',
    'ai.rerunNoWorkflow': (
        'No saved workflow matches this run: {name}. It may never have been saved, or the file was deleted or renamed.'
    ),
    'ai.rerunUnsaved': 'This run has no saved workflow to rerun from; save the canvas first.',
    'ai.rerunCanvasChanged': (
        'The saved canvas no longer matches this run (the file or the canvas changed), so it cannot be rerun '
        'there. Use 继续 on the current canvas, or open the workflow as it was.'
    ),
    'ai.rerunNoNode': 'This run has no such node: {node}',
    'ai.rerunNoRun': 'No rerunnable run record was found.',
    'ai.rerunRunLive': 'This run is still going, so its nodes cannot be rerun; stop it or wait for it to finish.',
    'ai.rerunNoRows': 'That node has no stored result to rerun: {node}',
    'ai.rerunStarted': 'Started rerunning node {node}',
    'ai.workspaceNotFound': 'No such folder: {path}',
    'ai.workspaceNotFile': 'That is not a file: {path}',
    'ai.workspaceUnreadable': 'Could not read {path}: {detail}',
    'ai.workspaceUnsupported': 'This file cannot be imported as a dataset: {name}',
    'ai.workspaceParseFailed': 'Could not parse {name}: {detail}',
    'ai.workspaceMultiSheet': '“{name}” has several sheets ({sheets}). Name the one to import, or save it as one.',
    'ai.workspace.pickTitle': 'Choose the AI working folder',
    'ai.pickUnavailable': (
        'This machine has no usable system folder window (PowerShell on Windows, osascript on macOS, '
        'zenity or kdialog on Linux). Walk the list above instead.'
    ),
    'ai.pickTimeout': 'The system folder window did not answer within {seconds} seconds; try again if you need it.',
    'ai.localCloud': (
        'A cloud host has no local model daemon, so {provider} is unavailable. Use DeepSeek, OpenCode Go or OpenRouter.'
    ),
    'ai.noKey': 'This provider needs an API key. Fill it in under AI settings first.',
    'ai.monitorEvent': 'Unknown monitor event “{event}”; use run.started, node.finished, run.finished or run.log.',
    'ai.monitorStatus': 'Unknown node status “{status}”; use done, restored, partial, failed or skipped.',
    'ai.monitorOutcome': 'Unknown run outcome “{outcome}”; use completed, failed or interrupted.',
    'ai.monitorNeedle': 'A run.log monitor needs console_contains; otherwise every line would trigger it.',
    'ai.monitorRows': 'A monitor row/trigger threshold must be an integer.',
    'ai.pythonCloud': 'A shared cloud host does not execute user Python; use the local web app or the desktop app.',
    'ai.pythonDisabled': 'Enable “Allow AI Python execution” in settings first.',
    'ai.pythonMissing': 'No usable Python 3 interpreter was found; set its path in settings or allow the download.',
    'ai.pythonSpawnFailed': 'Python could not be started: {detail}',
    'ai.pythonUnknown': 'No such script: {script}',
    'ai.pythonBadId': (
        'A script id may only contain lowercase letters, digits and underscores, starting with a letter: {script}'
    ),
    'ai.pythonBuiltin': 'A built-in script cannot be overwritten; fork it into your own script first.',
    'ai.pythonForkExists': 'That target script already exists; choose another id or ask to overwrite: {script}',
    'ai.pythonNoName': 'A script needs a name: {script}',
    'ai.pythonNoCode': 'A script needs code: {script}',
    'ai.pythonTooLarge': 'The script exceeds the {kb} KB limit: {script}',
    'ai.pythonArgs': 'The node parameters must be a JSON object: {script}',
    'ai.pythonBadNumber': 'Node parameter {field} must be a positive integer: {value}',
    'ai.pythonTimeout': 'The script ran longer than {seconds}s and was terminated.',
    'ai.pythonFailed': 'The script exited with code {code}: {detail}',
    'ai.pythonOutput': 'Script “{label}” wrote a non-object JSON line at {line}.',
    'ai.pythonNoOutput': 'Script “{script}” wrote no output file; zero rows still means creating CIXI_OUTPUT.',
    'ai.pythonPath': 'Illegal script workspace path: {path}',
    'ai.pythonFileLarge': 'The file exceeds {kb} KB: {path}',
    'ai.pythonInstallWindows': (
        'Only the Windows desktop app offers the automatic download; install Python 3 elsewhere.'
    ),
    'ai.pythonInstallUrl': 'The download URL is unavailable: {url}',
    'ai.pythonInstallSize': 'The download exceeded the {mb} MB limit and was stopped.',
    'ai.pythonInstallChecksum': 'The downloaded Python archive failed its checksum and was discarded; try again later.',
    'ai.pythonOutputTruncated': '… (output truncated)',
    'ai.skillUnavailable': 'Skill “{skill}” needs “{capability}”, which {provider} does not offer.',
    'ai.skillCodeLocal': (
        'Skill “{skill}” needs the repository source, which only the local web checkout provides; '
        'the desktop app and a cloud host do not offer it.'
    ),
    'ai.skillLocalOnly': (
        'Skill “{skill}” needs a local machine (a local CLI and runtime), which a cloud host does not offer.'
    ),
    'ai.skillPythonLocal': (
        'Skill “{skill}” needs the Python extension; enable “Allow AI Python execution” on a local web or desktop host.'
    ),
    'ai.skillUnknown': 'Unknown skill: {skill}',
    'ai.skillKindBad': '"{kind_name}" is not a capability kind; choose one of: {kinds}.',
    'ai.skillBadTool': 'Skill “{skill}” names a tool that does not exist: {tool}',
    'ai.skillBadContext': 'Skill “{skill}” names a context source that does not exist: {source}',
    'ai.toolRefused': 'Tool “{tool}” was refused: {reason}',
    'ai.chartSpecRefused': 'The chart spec cannot be rendered: {reason}',
    'ai.cancelled': 'Generation stopped.',
    'ai.attachEmpty': 'The file “{name}” is empty; there is nothing to read.',
    'ai.attachConvert': (
        'A legacy {format} file cannot be read as text; save it as .docx/.pptx or PDF and upload again.'
    ),
    'ai.attachTableTooBig': (
        'The table “{name}” is {mb} MB, over the {limit} MB local parsing limit; split it or upload it as a dataset.'
    ),
    'ai.attachUnreadable': 'The file “{name}” could not be read as text (it may be corrupt or unsupported).',
    'ai.attachNoText': (
        'The file “{name}” contains no extractable text (possibly a scanned PDF); convert it to a text PDF first.'
    ),
    'ai.attachLocked': 'This PDF is password-protected, so its text cannot be extracted.',
    'ai.imageTooLarge': 'The image “{name}” is still {mb} MB after compression, over the {limit} MB inline limit.',
    'ai.searchQuery': 'The search query must be 1–128 characters.',
    'ai.fetchUrl': 'The fetch URL must be an HTTP/HTTPS URL with a host and no credentials.',
    'ai.fetchBlocked': 'Fetch was refused by the safety policy.',
    'ai.fetchNotFound': 'Fetch found no usable page content.',
    'ai.codeCloudRefused': (
        'Source search is available on a local/desktop host only; cloud mode cannot read server source.'
    ),
    'ai.datasetAccessNeeded': (
        'Reading more than a preview of dataset {dataset} needs the user’s permission: call '
        'request_dataset_access first. dataset_peek still shows five rows for free.'
    ),
    'ai.datasetGrantExhausted': (
        'This conversation’s grant for dataset {dataset} is used up ({rows_read} of {max_rows} rows); '
        'call request_dataset_access again if more rows are needed.'
    ),
    'ai.datasetEmpty': 'This dataset has no rows to read.',
    # ── external agent runtimes (a turn can run on a CLI the owner already pays for) ──
    'ai.runtimeMissing': 'The external agent “{runtime}” is not installed. Install it, or set {env} to its full path.',
    'ai.runtimeCloud': 'External agents run on this machine only; cloud mode cannot use “{runtime}”.',
    'ai.runtimeUnknown': 'No such external agent: “{runtime}”.',
    'ai.runtimeAuth': 'The external agent is not signed in. Sign in once in its own terminal, then send again.',
    'ai.runtimeError': 'The external agent failed: {detail}',
    'ai.runtimeTimeout': 'The external agent did not answer in time and was stopped. {detail}',
    'ai.runtimeExited': 'The external agent exited early. {detail}',
    'ai.runtimeProtocol': 'The external agent answered an incomplete protocol message: {detail}',
    'ai.runtimeRefused': 'The external agent “{runtime}” refused to continue this turn.',
    'ai.runtimeEmptyPrompt': 'This turn has nothing to send.',
    'ai.runtimeUnsupported': 'The external agent asked for a capability this client does not offer: {method}',
    'ai.mcpScope': 'The tool {tool} is outside this turn’s scope ({scope}); pick a higher scope before sending.',
    'ai.browserCloud': 'The real browser runs on a local/desktop host only; a cloud host has no Chrome to drive.',
    'ai.browserDisabled': 'The AI real browser is switched off in settings (ai_allow_browser).',
    'ai.browserUnavailable': 'The browser did not start: {detail}',
    'ai.browserUrlMissing': 'No address was given to open.',
    'ai.browserUrlScheme': 'Only http/https addresses may be opened; this one uses “{scheme}”.',
    'ai.browserUrlCredentials': 'An address may not carry a username or password.',
    'ai.browserUrlPrivate': (
        'Refused the local/private address “{host}”: the AI browser may not request services on this machine.'
    ),
    'ai.browserTimeout': 'Opening “{url}” timed out; the page did not arrive within the budget.',
    'ai.browserUnreachable': 'Could not open “{url}”: {detail}',
    'ai.browserUnreadable': 'The page opened but nothing could be read from it: {url} ({detail})',
    'ai.browserTarget': (
        'Element #{index} is not in this page’s clickable list (indices are numbered by the latest read).'
    ),
    'ai.browserTargetGone': (
        'Element #{index} is gone — the page may have re-rendered; read it again with browser_open.'
    ),
    'ai.browserAction': 'Unsupported action “{action}”; use click/type/press/scroll/back/wait.',
    'ai.browserActionFailed': 'The {action} action failed: {detail}',
    'ai.browserShotEmpty': 'The screenshot was empty and was not saved.',
    'ai.browserShotUnknown': 'The screenshot id “{shot}” is malformed.',
    'ai.browserShotGone': 'Screenshot {shot} is gone (cleaned up, or it belongs to another account).',
    'ai.browserSiteUnknown': 'There is no such search source: “{site}”.',
    'ai.browserSearchWall': (
        '“{site}” answered a login or risk page ({verdict}), not a result page; this is not “no results”.'
    ),
    'ai.browserSearchLayout': (
        'The result page from “{site}” had no readable entries (its markup may have changed): {detail}'
    ),
    'ai.browserSearchFailed': 'No search source returned results: {tried}',
    'ai.browserScholarQuery': 'A literature query may be at most {limit} characters.',
    'ai.browserScholarUnknown': (
        'There is no such literature source: {source}; use openalex, crossref, arxiv, pubmed or cnki.'
    ),
    'ai.browserScholarFailed': 'No literature source returned records: {tried}',
    'ai.browserScholarBusy': '“{source}” is rate-limiting (HTTP 429); retry later or ask another source.',
    'ai.browserScholarSource': '“{source}” did not answer with usable records: {detail}',
    'ai.browserScholarLogin': (
        '“{source}” needs a saved login (cookie) on the default account before the AI may search it.'
    ),
    'ai.browserScholarEmpty': 'This search returned no records ({query}): {tried}',
    'ai.browserTermQuery': 'A term may be at most {limit} characters.',
    'ai.browserTermUnknown': 'There is no such term source: {source}; use baike, wikipedia_zh or wikipedia_en.',
    'ai.browserTermMissing': 'No definition was found for “{term}” ({tried}).',
    'ai.browserCollectNoTargets': 'No search query or URLs were given to collect.',
    'ai.browserCollectEmpty': (
        'This collection had no usable page ({query}; {failed} failed) — the reasons are in failed.'
    ),
    'ai.browserWallPage': '“{url}” is a login or risk page ({verdict}), so it has no text to store.',
    'ai.browserEmptyPage': '“{url}” had no readable text (the page may be canvas-drawn, or still loading).',
}
