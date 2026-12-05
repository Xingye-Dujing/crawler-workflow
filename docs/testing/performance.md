# 快测性能预算

本文件只记录**当前**的预算与最近一次读数。历史批次的数字不在这里累积；需要对比时用 git 历史。

- 机器：Windows 11，Python 3.11，项目内 `.venv`，`python -m pytest -q`（`pytest.ini` 默认排除
  device/live marker）。
- 预算：fast tier **≤ 12 分钟**；8 分钟目标暂未达到，且不使用 `pytest-xdist` 掩盖——并行会改掉
  测试的隔离假设，属于新增依赖而不是修慢例。

## 最近一次读数

| 层级 | 命令 | 预算 | 最近一次 |
|---|---|---|---|
| fast | `python -m pytest -q` | ≤ 12 分钟 | **12,717 passed / 7 skipped / 377 deselected in 621.91s (10:21)**（AI 面板切换后；旧面板 integration/live 用例已删除） |
| device | `python -m pytest -q -m "integration or live_ollama"` | ≤ 20 分钟 | 完整 tier 未跑；`test_ui_layout.py` 单文件 162 passed in 76.15s（本机 Chrome） |

> 读数包含 P12 的项目绑定、AI 面板切换后的最终套件（旧 `js/ai` 的单元/浏览器用例已随面板删除）。

跳过项都是环境事实：3 个 POSIX executable bit、1 个 macOS `ps`、1 个 POSIX 拒绝分支、1 个 macOS
默认目录、1 个 POSIX 权限位。

## 8 分钟目标为什么没达到

时间不在新用例上，而在“等满一个真实超时”的旧路径：

- 假驱动的就绪探针没被回答时，`WebDriverWait` 只能等满真实超时；
- 每个 console 用例重新加载整页 JS，setup 成本随用例数线性叠加；
- i18n 引号扫描遍历全仓文本。

下一步是给 `crawlers/engine/` 的就绪探针加可注入的**时钟/等待接缝**，用假时钟跑这些用例；在接缝
存在之前，这个读数是“擦线通过”，不宣称有 1 分钟余量。

## 读法

```bash
python -m pytest -q --durations=15
```

只引用当前代码树的读数；同一台机器繁忙时会有 ±10% 抖动，越过 12 分钟线的运行要按“环境繁忙时超线”
记录，不能记成达标。
