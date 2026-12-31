# Ensemble

Windows x64 桌面多智能体协作工作台。在一个窗口内调度多个独立会话的 Agent，完成并行分工、直接协商、独立审查、网页/文件差异预览与人工验收。

> 当前版本：**v0.3.0**（可分发版）  
> 详细安装与使用说明见 [快速开始.md](快速开始.md)。

## 核心特性

- **双模式接入，零 CLI 门槛也能体验**：
  - **OpenAI 兼容 API 引擎**：填入 `Base URL`、`API Key` 与模型 ID（支持 OpenAI、DeepSeek、Gemini OpenAI 兼容端点、通义千问、OpenRouter 或本机 Ollama / LM Studio）即可一键创建「负责人 / 实现 / 审查」3 人独立会话团队。API Key 保存在 Windows 凭据管理器中，不写入配置文件或日志。
  - **本机 Agent CLI / ACP 接入**：自动探测 `PATH` 与常见安装目录下的 Codex、OpenCode、Hermes、Antigravity，也支持手动接入任意自定义 ACP / JSONL CLI 工具。
- **双目录存储，不强制写 C 盘**：
  - 安装脚本（Inno Setup 6）支持分别选择**程序安装目录**与**数据存储目录**，默认跟随安装目录（如 `D:\Apps\Ensemble\data`）。
  - 会话库、草稿、备份、WebView2 缓存、网页预览缓存和临时目录统一落入数据目录；升级保留数据，卸载默认保留数据。
  - 便携免安装版预置 `paths.json` 为 `{"mode":"portable","dataDir":"data"}`，解压即可运行。
- **可控的并行协作与人工验收**：
  - 负责人按依赖拆解任务，无冲突任务并行执行；支持直接协商、独立审查与返修。
  - 所有修改先暂存在草稿中，提供文件差异视图与隔离的本地 HTML 预览窗口；只有用户点击「验收并写入」才会落盘并自动备份。
- **首次启动 3 步引导 & 通用网络代理**：
  - 内置环境检测、接入配置与示例团队生成引导；支持「跟随系统 / 直连 / 自定义 HTTP 代理」及可选地区预检开关。

## 下载与运行（Windows 10/11 x64）

前往 [Releases](https://github.com/Buildlee/ensemble/releases) 下载 `Ensemble-Portable-x64.zip`（含内置 Python 3.12 嵌入式运行时，无需预装 Python / Node.js / Scoop）与 `SHA256SUMS.txt`：

1. 核对 SHA-256 后解压到任意可写目录。
2. 双击 `Ensemble.exe`，按首次启动引导页完成配置即可开始。

> **Windows SmartScreen 提示**：当前发布的二进制未做商业代码签名，首次运行可能提示未知发布者。核对 SHA-256 无误后再选择运行。

## 目录结构

```text
desktop/     C# / .NET Framework 4.x WebView2 桌面外壳与构建脚本
preview/     独立隔离的本地 HTML 预览窗口（Viewer.cs）
studio/      Python 后端调度、协议、API 兼容引擎、路径与安全边界
ui/          本地 HTML / CSS / JavaScript 界面（中英文、深浅色）
installer/   Inno Setup 6 双目录安装脚本（ensemble.iss）
scripts/     白名单打包与发布脚本（build-release.ps1）
checks/      回归与辅助检查脚本
runtime/     dependencies.json（运行时二进制不入 Git）
licenses/    第三方许可（Python、WebView2、agent-bridge MIT）
```

## 从源码构建

### 环境要求

- Windows 10/11 x64（自带 .NET Framework 4.x `csc.exe`）
- WebView2 Runtime 与 SDK DLL（版本与 SHA-256 见 `runtime/dependencies.json`）
- Python 3.12 Embeddable (x64) 放在 `runtime/python/`，按 `runtime/dependencies.json` 安装依赖（含 `agent-bridge`、`agent-client-protocol`、`httpx2`、`keyring`、`pywin32`、`psutil`、`pyyaml` 等）并配置 `python312._pth` 与 `pywin32_system32` DLL
- （可选）Inno Setup 6，用于编译 `dist/Ensemble-Setup-x64.exe`

### 运行测试与打包

```powershell
# 运行单元测试（使用嵌入式 Python）
.\runtime\python\python.exe -I -B -X utf8 -m unittest discover -s studio -t .

# 构建桌面端、预览器、便携 ZIP 包（装有 Inno Setup 6 时一并生成安装 EXE）
.\scripts\build-release.ps1
```

## 说明与限制

- 内置 API 成员通过工作台协议读写草稿和互相协商，不包含本地终端执行工具链；如需完整本地工具能力，请接入本机 Agent CLI。
- `studio/native_mcp.py` 与 `studio/resources.py` 在未安装 Hermes / Ekko Studio 时自动静默降级，不影响核心协作功能。

## 许可证

本项目代码采用 [MIT License](LICENSE)。随发行包分发的第三方组件许可位于 [licenses/](licenses/) 目录（含 `agent-bridge` MIT、Python、WebView2）。
