"""Generate the host bundles for Codex, WorkBuddy, Kimi, Claude and ChatGPT from one source.

The capability list and the MCP command are the same facts for every host; only the file shape
differs. Generating them keeps the host formats from drifting into five hand-maintained copies.
Run from the repository root:

    python tools/gen_host_bundles.py --out build/host-bundles

The output is gitignored: it embeds this checkout's absolute paths and is regenerated after a move.
The ChatGPT bundle is instructions, not a config: ChatGPT web connects to a public/tunnelled MCP
endpoint (Secure MCP Tunnel), which only the user can open.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'tools' / 'mcp_server.py'

SKILL = """---
name: caixihui
description: >-
  采析绘学术研究工作台：中文社科数据采集、清洗、统计、主题/情感分析、图表、文献计量与 LaTeX/PDF 成稿。
  任务涉及平台采集、数据集分析或论文/报告时使用。
---

# 采析绘（CaiXiHui）

本机的学术研究工作台。优先用 `cixi` CLI（脚本、可复现）或 `caixihui` MCP 工具；两者是同一份操作。

## 先看最小证据

- `cixi capability list --kind node --json`：这个版本有哪些节点/算子/图表/平台。
- `cixi dataset preview <dataset_id> --rows 5 --json`：列名、行数与前几行，不要先拉整表。
- `cixi workflow validate --workflow @workflow.json --json`：运行前先过引擎门。
- `cixi run status <run_id> --json` / `cixi run log <run_id> --limit 100 --json`：运行状态与控制台。

## 规则

- 只读工具（`readOnlyHint`）可以直接调用；写入/运行/采集会真正执行，先确认目标。
- 花钱或销毁数据的操作（运行、重跑节点、删除、套用结果/编码）需要用户本机授权：第一次调用会返回
  `approval.required` 和一条 `cixi approval grant <digest>` 命令。把这条命令原样交给用户，用户执行后
  原样重试一次即可；授权只对这次调用、这组参数有效，且只能用一次。
- 数据集较大时先 `dataset preview` 或 `dataset query`，不要把整张表塞进上下文。
- 节点、算子、图表的参数以 `capability list` 与清单为准；未知 id 按名拒绝，不要猜。
- 采集需要本机已保存的登录会话；缺失时按名拒绝，不要尝试代替用户登录。
- 交付物写到项目目录的 `exports/`、`paper/` 或当前工作文件夹，并保留运行记录。

## 常用流程

1. `cixi dataset import <file> --name <name>`
2. `cixi dataset preview <id>`
3. 用画布或 `workflow` 文件组织节点；`cixi workflow validate --workflow @wf.json`
4. `cixi workflow run <name>`，然后 `cixi run status <run_id>`
5. 图表/报告/论文产物在 `exports/`，用 `cixi run log` 查失败原因。
"""

AGENTS = """# 采析绘（CaiXiHui）

本仓库/工作区使用采析绘的本地操作面。优先用 `cixi` CLI 或已配置的 `caixihui` MCP 服务。

- 先读最小证据：`cixi dataset preview <id>`，再决定是否分页/查询。
- 运行前必须 `cixi workflow validate --workflow @file`。
- 写入、运行、采集会真正执行；目标不确定时先问。
- 花钱或销毁数据的操作会返回 `approval.required` 与 `cixi approval grant <digest>`：把命令交给用户，
  由用户在本机执行，再原样重试一次；不要绕过，也不要自己编授权值。
- 不要在提示词里复制节点/算子/图表参数表；用 `cixi capability list` 或 `capabilities` 资源。
- 失败时读 `cixi run log <run_id>`，按错误码处理，不要静默重试。
"""

CHATGPT = """# ChatGPT 网页接入采析绘

ChatGPT 网页只接受公网 HTTPS 的远程 MCP，不能直接连 `127.0.0.1`。用 OpenAI 的 Secure MCP Tunnel
（或你自己的 HTTPS 隧道）把本机服务接进去：

1. 本机启动：`python tools/mcp_server.py`（stdio），或 `cd backend && python app.py` 后用
   `POST /api/mcp` 的 Streamable HTTP 端点。
2. 用 Secure MCP Tunnel 把本机 MCP 关联到你的 ChatGPT 工作区；隧道只建立出站连接，不需要开放端口。
3. 在 ChatGPT：Plugins → `+` → Add custom MCP server，填隧道/公网地址（通常以 `/mcp` 结尾），
   选择认证方式，确认风险提示，Create as a plugin。
4. 在对话里用 `@` 选择采析绘插件，或直接说“用采析绘预览数据集 …”。

只读操作可以直接用。写入/运行/采集工具带 `destructiveHint`；其中花钱或销毁数据的操作由本机把关：
调用会返回 `approval.required` 与一条 `cixi approval grant <digest>` 命令，你在自己电脑上执行它，
再让 ChatGPT 原样重试一次（授权只对那次调用有效、只能用一次）。若你的套餐不支持自定义 MCP
（Free/Go/Plus 的部分地区），改用 Codex 桌面/CLI 连本机 stdio。
"""


def _mcp_entry() -> dict:
    return {'command': sys.executable, 'args': [str(SERVER)]}


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


def _write_skills(root: Path) -> None:
    """The overview skill plus one page per operation group, both generated from one declaration.

    The overview teaches the contract (approval, smallest evidence, the usual flow); a group page
    is the argument-level reference for its verbs. Neither is hand-copied: ``surfaces.spec`` renders
    the same text that ``docs/operations/`` holds, so a new operation reaches a host's skill set in
    the commit that registers it.
    """
    from surfaces import register_all, spec

    register_all()
    _write(root / 'caixihui' / 'SKILL.md', SKILL)
    for group, markdown in spec.skill_files().items():
        _write(root / f'cixi-{group}' / 'SKILL.md', markdown)


def _write_json(path: Path, payload: dict) -> None:
    _write(path, json.dumps(payload, ensure_ascii=False, indent=2) + '\n')


def codex(out: Path) -> None:
    _write(out / 'AGENTS.md', AGENTS)
    _write_skills(out / '.agents' / 'skills')
    _write(
        out / 'mcp.toml',
        '[mcp_servers.caixihui]\n'
        f'command = {json.dumps(sys.executable)}\n'
        f'args = {json.dumps([str(SERVER)])}\n'
        'startup_timeout_sec = 30\n',
    )


def workbuddy(out: Path) -> None:
    _write_json(
        out / 'connector-meta.json',
        {
            'id': 'caixihui',
            'name': '采析绘',
            'description': '本机学术研究工作台：采集、清洗、分析、图表、文献计量与 LaTeX/PDF 成稿。',
            'version': '0.1.0',
            'categories': ['research', 'data-analysis', 'writing'],
            'examples': [
                '用采析绘预览这个数据集的前 5 行',
                '校验这个工作流并运行',
                '把运行日志里的失败节点列出来',
            ],
        },
    )
    _write_json(out / 'mcp.json', {'mcpServers': {'caixihui': _mcp_entry()}})
    _write_skills(out / 'skills')
    _write(
        out / 'README.md',
        'WorkBuddy connector package. Install via 插件 → 连接器 → 自定义连接器, or submit the folder\n'
        'to the Connector market. `mcp.json` starts the local stdio server; no cloud host is needed.\n',
    )


def kimi(out: Path) -> None:
    _write_json(
        out / 'kimi.plugin.json',
        {
            'id': 'caixihui',
            'name': '采析绘',
            'version': '0.1.0',
            'description': '本机学术研究工作台：采集、分析、图表、文献与成稿。',
            'mcpServers': {'caixihui': _mcp_entry()},
        },
    )
    _write_skills(out / 'skills')
    _write(out / 'README.md', 'Kimi plugin package. Install with `/plugins install <this folder>`.\n')


def claude(out: Path) -> None:
    _write_json(out / '.mcp.json', {'mcpServers': {'caixihui': _mcp_entry()}})
    _write_skills(out / 'skills')
    _write(
        out / 'README.md', 'Claude Code bundle: copy `.mcp.json` to the project and `skills/` to `.claude/skills/`.\n'
    )


def chatgpt(out: Path) -> None:
    _write(out / 'README.md', CHATGPT)


HOSTS = {'codex': codex, 'workbuddy': workbuddy, 'kimi': kimi, 'claude': claude, 'chatgpt': chatgpt}


def generate(out: Path, hosts: tuple[str, ...] = tuple(HOSTS)) -> list[Path]:
    written = []
    for host in hosts:
        target = out / host
        HOSTS[host](target)
        written.append(target)
    _write(
        out / 'README.md',
        '# 采析绘宿主包\n\n'
        f'由 `tools/gen_host_bundles.py` 生成；MCP 命令：`{sys.executable} {SERVER}`。\n'
        '每个子目录对应一个 Agent 的安装形态；改了操作或命令后重新生成，不要手改。\n',
    )
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=ROOT / 'build' / 'host-bundles')
    parser.add_argument('--host', action='append', choices=tuple(HOSTS), default=None)
    args = parser.parse_args(argv)
    hosts = tuple(args.host) if args.host else tuple(HOSTS)
    written = generate(args.out, hosts)
    for path in written:
        print(path)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
