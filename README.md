<div align="center">

<img src="ui/ensemble.svg" width="68" height="68" alt="Ensemble logo" />

# Ensemble

**在一个 Windows 桌面窗口里，调度多个独立 Agent 并行分工、互相审查并人工验收。**

[![Release](https://img.shields.io/github/v/release/Buildlee/ensemble?style=flat-square&color=355ed6)](https://github.com/Buildlee/ensemble/releases/latest)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-11684c?style=flat-square)](https://github.com/Buildlee/ensemble/releases/latest)
[![License](https://img.shields.io/badge/license-MIT-54637b?style=flat-square)](LICENSE)

[立即下载](https://github.com/Buildlee/ensemble/releases/latest) · [界面预览](#界面预览) · [快速开始](#快速开始) · [接入方式](#接入方式) · [从源码构建](#从源码构建)

</div>

---

## 界面预览

> 以下为脱敏示例状态截图，展示深浅双主题下的协作关系图、任务流与首次配置流程。

![Ensemble 协作关系图](docs/screenshots/workspace-graph.png)

| 任务流（深色） | 首次启动 3 步引导（深色） |
| :---: | :---: |
| ![任务流视图](docs/screenshots/workspace-flow.png) | ![首次启动引导](docs/screenshots/onboarding.png) |
| **API 服务商配置（深色）** | **引擎与模型设置（浅色）** |
| ![API 服务商配置](docs/screenshots/api-setup.png) | ![引擎与模型浅色主题](docs/screenshots/settings-light.png) |

---

## 为什么选择 Ensemble

- **零 CLI 门槛也能体验核心协同** — 填入任意 OpenAI 兼容 API 的 `Base URL`、`API Key` 和模型 ID，即可通过**进程内流式连接池**（自动退避重试、容错 JSON 提取、Token 汇总、可选多模态识图）一键生成「主理 / 开发 / 审查」3 人独立会话团队。
- **兼容本机 Agent 工具链** — 自动探测 `PATH` 与常见安装目录下的 Codex、OpenCode、Hermes、Antigravity，支持接入自定义 ACP / JSONL CLI。
- **双目录存储，不强制写 C 盘** — 便携版默认将数据放在解压目录旁的 `data/`；安装版支持分别选择安装目录与数据目录，会话库、备份与 WebView2 缓存统一落位。
- **先审查预览，再人工验收** — 所有修改暂存在草稿中，提供差异视图与隔离的本地 HTML 预览窗口；只有点击「验收并写入」才会修改项目并自动备份。

---

## 快速开始

1. 前往 [Releases](https://github.com/Buildlee/ensemble/releases/latest) 下载（同时提供 `SHA256SUMS.txt` 校验文件）：
   - **安装版（推荐新电脑）**：`Ensemble-Setup-x64.exe`（约 24 MB，支持分别选择安装目录与数据目录，并在缺失时自动引导安装 WebView2 Runtime）。
   - **便携免安装版**：`Ensemble-Portable-x64.zip`（约 28 MB，已内置 Python 3.12 运行时，解压即用）。
2. 核对 SHA-256 后运行安装向导（或将便携包解压到任意可写目录并双击 `Ensemble.exe`）。
3. 按首次启动引导页选择接入方式：
   - **填入 API Key（推荐）**：支持 OpenAI、DeepSeek、Gemini（OpenAI 兼容）、通义千问、OpenRouter 或本机 Ollama / LM Studio。
   - **接入本机 Agent CLI**：自动扫描本机已安装的 CLI，也可手动添加自定义入口。
4. 一键创建示例练习项目（或打开任意测试项目文件夹），点选示例需求（如 *“创建一个可离线打开的待办清单网页并由审查成员检查边界情况”*），在「关系图 / 任务流」查看协作，完成后在「变更」中验收写入。

> 完整操作说明见 [快速开始.md](快速开始.md)。当前二进制尚未做商业代码签名，若触发 Windows SmartScreen 提示，请先核对 SHA-256 后再运行。

---

## 接入方式

| 方式 | 前置依赖 | 密钥存储 | 适用场景 |
| --- | --- | --- | --- |
| **OpenAI 兼容 API** | 无（填 Key 即可） | Windows 凭据管理器 | 快速体验规划、并行分工、协商、互审与草稿交付 |
| **本机 CLI / ACP** | 已安装并登录对应工具 | 由各 CLI 自行管理 | 需要完整本地终端/工具链能力的多 Agent 协作 |

> 提示：API 成员通过工作台协议读写草稿和互相协商，不包含本地命令执行能力。

---

## 存储与安全

- **不写死 C 盘**：统一通过 `paths.json` / `ENSEMBLE_DATA_DIR` 管理数据目录（含会话库、草稿、备份、WebView2 缓存、网页预览缓存与临时目录）。
- **默认安全边界**：API Key 只存 Windows 凭据库，不写入配置文件或日志；远程 API 强制 `https://`（本机回环 `127.0.0.1` / `localhost` 允许 `http://`）；草稿写入前校验外部变更并自动备份原文件。
- **网络代理可选**：支持「跟随系统 / 直连 / 自定义 HTTP 代理」，不再绑定任何特定代理软件或固定端口。
- **可独立卸载**：使用 `installer/ensemble.iss` 构建的安装版在升级时沿用原目录，卸载时默认保留历史数据。

---

## 从源码构建

### 环境要求

- Windows 10/11 x64（自带 .NET Framework 4.x `csc.exe` 与 WebView2 Runtime）
- 运行 `.\scripts\bootstrap-runtime.ps1` 自动拉取并校验 Python 3.12 Embeddable、锁定依赖与 WebView2 SDK DLL（以 `runtime/dependencies.json` 为准）
- （可选）Inno Setup 6，用于编译 `Ensemble-Setup-x64.exe`

### 常用命令

```powershell
# 运行全量单元测试（147 项，无需预先建目录）
.\runtime\python\python.exe -I -B -X utf8 -m unittest discover -s studio -t .

# 构建桌面端、预览器与便携 ZIP 包（若已安装 Inno Setup 6 则一并生成安装 EXE）
.\scripts\build-release.ps1
```

### 目录结构

| 目录 | 说明 |
| --- | --- |
| `desktop/` | C# / .NET Framework 4.x WebView2 桌面外壳 |
| `preview/` | 独立隔离的本地 HTML 预览窗口 |
| `studio/` | Python 后端调度、协作协议、API 兼容引擎与安全校验 |
| `ui/` | 本地 HTML / CSS / JS 界面（中英文、深浅主题） |
| `installer/` | Inno Setup 6 双目录安装脚本 |
| `scripts/` | 白名单打包脚本 |
| `checks/` | 回归与辅助检查脚本 |
| `licenses/` | 第三方组件许可 |

---

## 说明与许可证

- 未安装 Hermes 或 Ekko Studio 时，`studio/resources.py` 与 `studio/native_mcp.py` 自动静默降级，不影响核心多 Agent 协同。
- 本项目基于 [MIT License](LICENSE) 开源；随包分发的第三方许可位于 [licenses/](licenses/)（含 [agent-bridge](https://github.com/Fei-Craft/Agent-Bridge) MIT、Python、WebView2）。
