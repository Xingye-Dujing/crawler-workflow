# 项目整洁标准

整洁不是习惯，是门禁。`tools/check_cleanliness.py` 把下面的每一条变成可失败的数字；本地
`python tools/check_cleanliness.py`、提交前 `.githooks/pre-commit`、CI 和
`tests/unit/gates/test_cleanliness.py` 跑的是同一份实现。

## 量化标准

| # | 标准 | 上限/要求 | 违反时 |
|---|---|---|---|
| S1 | 被跟踪的缓存/构建/编辑器产物 | **0** | 删文件并把模式加进 `.gitignore` |
| S2 | 被暂存的同类产物 | **0** | 提交被 hook 拒绝 |
| S3 | 单个被跟踪文件大小 | **≤ 2 MiB**（媒体与 vendored 压缩包按目录豁免） | 移出仓库或改为生成 |
| S4 | 断链（相对路径与 `#锚点`） | **0** | 修正链接或删除目标 |
| S5 | 无法从读者入口到达的散文文档 | **0** | 链进 `docs/README.md` 或删除 |
| S6 | 单篇文档长度 | **≤ 700 行**（`AGENTS.md` 与生成的清单除外） | 拆成“当前事实”与“历史”两部分，后者删除 |
| S7 | 内容完全相同的文档 | **0** | 保留一处，另一处改为链接 |
| S8 | 声明了却无人 import 的依赖 | **0**（工具、插件、运行时引擎按名豁免并写原因） | 从 requirements 删除 |
| S9 | 被 import 却未声明的第三方包 | **0** | 加进 requirements（或 optional） |
| S10 | 根目录工作残留：`scratchpad/`、`.workbuddy/`、`reports/`、根级 `*.log/*.diff/*.tmp` | **0** | `--clean` 或手工移出 |
| S11 | 豁免表里的条目仍然存在 | **100%** | 删除过期豁免（豁免不能变成藏身处） |

## 命令

```bash
python tools/check_cleanliness.py            # 全量：CI、收口、/smoke-verify
python tools/check_cleanliness.py --staged   # 只查暂存内容（pre-commit，< 1 秒）
python tools/check_cleanliness.py --clean    # 删除缓存、日志、根残留，再扫描
python tools/check_cleanliness.py --json     # 机器可读
```

`--clean` **不会**碰 `data/`（用户数据）、`.venv/`、`node_modules/`、`dist/`：前三个是运行/依赖环境，
`dist/` 是发布产物。缓存目录（`__pycache__`、`.pytest_cache`、`.ruff_cache`、`.coverage`、`htmlcov`）
与 `logs/` 的内容会被删除，它们都可以重新生成。

## 安装提交钩子（每台机器一次）

```bash
python tools/install_hooks.py
```

它把 `core.hooksPath` 指向 `.githooks/`；钩子只查暂存文件，不修改工作树。CI 在三个系统上跑全量，
所以钩子被绕过也逃不过推送后的检查。

## 豁免规则

豁免只写在一个地方：`tools/check_cleanliness.py` 顶部的表（`ARTIFACT_EXEMPT`、`DOC_LINE_EXEMPT`、
`DOC_ORPHAN_EXEMPT`、`REQUIREMENT_NO_IMPORT`、`IMPORT_NO_REQUIREMENT`、`LARGE_EXEMPT`），每条都带原因。

- 新增豁免必须说明“为什么这个文件/依赖必须存在”，不能只写“暂时”。
- 豁免对象消失后，条目本身会让检查失败（S11）。
- 生成物按目录或文件名豁免，不按内容豁免：`docs/capabilities/**`、`docs/models/**`、
  `docs/catbus/**`、`docs/manual/**`、`docs/testing/value-inventory.md`、`.opencode/**`、`video/**`。

## 为什么这些数字

- **0 个产物/残留**：一个被跟踪的 `__pycache__` 或 `scratchpad/` 会让“仓库里有什么”与“程序用什么”
  出现第二份答案；提交历史一旦混入就再也删不干净。
- **0 条断链/孤儿文档**：文档是证据，不是散文。指向不存在文件的句子读起来仍然像事实。
- **700 行**：超过它的文档几乎都是日志、计划或迁移记录；当前事实不需要那么长，历史应该删除而不是追加。
- **依赖双向为零**：声明了没人 import 的包是维护成本与体积；import 了没声明的包是“在我机器上能跑”。
  两个方向都由 `pip` 与 AST 读出来，不靠记忆。
