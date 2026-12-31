<div align="center">

<img src="ui/ensemble.svg" width="60" height="60" alt="Ensemble" />

# Ensemble

**在一个 Windows 窗口里，让多个独立 Agent 并行分工、互相审查并人工验收。**

[![Release](https://img.shields.io/github/v/release/Buildlee/ensemble?style=flat-square&color=355ed6)](https://github.com/Buildlee/ensemble/releases/latest)
[![Platform](https://img.shields.io/badge/Windows-10%2F11%20x64-11684c?style=flat-square)](https://github.com/Buildlee/ensemble/releases/latest)
[![License](https://img.shields.io/badge/License-MIT-54637b?style=flat-square)](LICENSE)

[下载最新发行版](https://github.com/Buildlee/ensemble/releases/latest) · [快速开始](#快速开始) · [界面预览](#界面预览) · [完整指引](快速开始.md)

</div>

---

![Ensemble 协作关系图](docs/screenshots/workspace-graph.png)

## 界面预览

| 任务流 | 首次启动引导 |
| :---: | :---: |
| ![任务流](docs/screenshots/workspace-flow.png) | ![首次启动引导](docs/screenshots/onboarding.png) |
| API 服务商配置 | 引擎与模型（浅色） |
| ![API 服务商配置](docs/screenshots/api-setup.png) | ![引擎与模型浅色主题](docs/screenshots/settings-light.png) |

## 快速开始

| 版本 | 大小 | 说明 |
| --- | :---: | --- |
| [`Ensemble-Setup-x64.exe`](https://github.com/Buildlee/ensemble/releases/latest) | ~24 MB | **推荐新电脑**。自选安装与数据目录，缺失时自动引导安装 WebView2 Runtime |
| [`Ensemble-Portable-x64.zip`](https://github.com/Buildlee/ensemble/releases/latest) | ~28 MB | 免安装便携版。内置 Python 3.12 运行时，解压即用 |

1. **下载并校验**：从 [Releases](https://github.com/Buildlee/ensemble/releases/latest) 下载以上任一版本，对照 `SHA256SUMS.txt` 核验后运行。
2. **完成接入**：填入任意 OpenAI 兼容 API Key（DeepSeek / OpenAI / Gemini / 通义千问 / OpenRouter），或一键接入本机 Ollama / LM Studio、已安装的 Agent CLI。
3. **跑通第一次协作**：点击「一键创建练习项目」并点选示例需求，在关系图查看协作，审查差异后验收写入。

> 详细步骤与常见问题见 [快速开始.md](快速开始.md)。当前安装包未经商业代码签名，若触发 SmartScreen 提示，核对 SHA-256 后运行即可。

## 核心特点

- **开箱即协同** — 零 CLI 依赖即可通过进程内流式连接池（自动重试、容错 JSON 提取、Token 统计、可选多模态）创建 3 人独立会话团队。
- **兼容本机工具链** — 自动探测 Codex、OpenCode、Hermes、Antigravity，也支持接入自定义 ACP / JSONL CLI。
- **自由目录，不写死 C 盘** — 会话库、草稿、备份、WebView2 缓存与临时文件统一保存在选定数据目录；卸载默认保留历史数据。
- **先审后写，可回溯** — 修改仅存于草稿，提供差异对比与隔离 HTML 预览；仅在点击「验收并写入」后落盘并自动备份原文件。
- **无 Git 也能打开** — 本机未安装 Git 时自动按 `.gitignore` / `.studioignore` 基础规则过滤。

<details>
<summary><b>接入边界与安全说明</b></summary>

| 维度 | 规则 |
| --- | --- |
| **API vs 本机 CLI** | API 成员仅通过工作台协议读写草稿与协商，不含本地终端执行能力；CLI 成员沿用各自工具链与登录态 |
| **凭据与传输** | API Key 仅存 Windows 凭据管理器，不落盘、不进日志；远程地址强制 `https://`（本机回环允许 `http://`） |
| **网络代理** | 支持跟随系统、直连与自定义 HTTP 代理，不绑定特定代理软件或端口 |
| **可选组件** | 未安装 Hermes 或 Ekko Studio 时相关扩展自动静默降级 |

</details>

<details>
<summary><b>从源码构建</b></summary>

环境要求：Windows 10/11 x64（自带 .NET Framework 4.x `csc.exe`），可选 Inno Setup 6（编译安装包）。

```powershell
# 拉取并校验 Python 3.12 Embeddable、锁定依赖与 WebView2 SDK
.\scripts\bootstrap-runtime.ps1

# 运行全量单元测试
.\runtime\python\python.exe -I -B -X utf8 -m unittest discover -s studio -t .

# 打包便携 ZIP（传入 -IncludeWebView2Bootstrapper 且已装 Inno Setup 6 时一并编译安装包）
.\scripts\build-release.ps1
```

目录：`desktop/` 桌面外壳 · `preview/` 隔离 HTML 预览器 · `studio/` 后端调度与安全校验 · `ui/` 前端界面 · `installer/` 安装脚本 · `scripts/` 运行时与打包脚本 · `checks/` 回归检查 · `licenses/` 第三方许可。

</details>

---

[MIT License](LICENSE) · [隐私与签名政策](PRIVACY.md) · 第三方许可见 [licenses/](licenses/)（含 [agent-bridge](https://github.com/Fei-Craft/Agent-Bridge)、Python、WebView2）。
