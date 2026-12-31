# Privacy & Code Signing Policy

> 简中摘要：Ensemble 不收集任何遥测、统计或崩溃上报数据；API Key 仅保存在本机 Windows 凭据管理器中；请求仅发往用户自行配置的服务商或本机回环地址。代码签名策略用于配合 SignPath Foundation 开源签名审核（当前发行版暂未签名，获批后接入 `release.yml`）。

## Privacy Policy

Ensemble is a local-first Windows desktop workspace. The project author operates **no backend servers**, collects **no telemetry**, and sends **no analytics, usage tracking, or crash reports**.

- **Local storage**: Session history, drafts, backups, WebView2 caches, temporary files, and redacted diagnostic logs (`logs/worker-last-error.log`) stay strictly inside the user-selected data directory.
- **API credentials**: API keys for OpenAI-compatible providers are stored in the OS credential vault via Windows Credential Manager (`keyring` service `Ensemble.API`). Keys are never written to JSON configuration files, logs, or exported packages.
- **Network connections**:
  - User-configured OpenAI-compatible API endpoints (`https://` enforced for remote hosts; `http://` allowed only for loopback `127.0.0.1`, `localhost`, or `::1`).
  - Optional loopback-only probes (`127.0.0.1:11434` for Ollama, `127.0.0.1:1234` for LM Studio) during onboarding, bypassing proxies.
  - User-selected local Agent CLIs (Codex, OpenCode, Hermes, Antigravity, or custom CLIs), which manage their own accounts and network requests.
  - Optional user-enabled Google region preflight check for Antigravity (disabled by default).
- **Project files**: Project files are scanned locally and shared only with the model/engine configured for the active team when the user submits a request. Proposed edits remain in drafts until explicitly accepted, and original files are backed up before writing.
- **Uninstall**: The installer provides a standard Windows uninstaller and defaults to keeping user data unless deletion is explicitly confirmed.

## Code Signing Policy

When approved, free code signing will be provided by [SignPath.io](https://signpath.io/), with a certificate by [SignPath Foundation](https://signpath.org/).

- **Scope**: Only first-party binaries built directly from source in GitHub Actions (`.github/workflows/release.yml`) are eligible for signing:
  - `Ensemble.exe`
  - `Ensemble.Preview.exe`
  - `Ensemble-Setup-x64.exe`
- **Third-party binaries**: Upstream runtimes and DLLs (Python Embeddable, WebView2 SDK/Loader, Microsoft WebView2 Evergreen Bootstrapper, Python wheels) are redistributed unaltered under their respective licenses and are **not** signed with the project certificate.
- **Team roles**:
  - **Committers and reviewers**: `@Buildlee`
  - **Approvers**: `@Buildlee`
- **Build & verification**: Release builds run exclusively on GitHub-hosted `windows-latest` runners from tagged commits (`v*`), passing version consistency gates, automated unit tests, JS syntax checks, Authenticode verification of the Microsoft WebView2 bootstrapper, and post-packaging smoke tests.
- **Status**: Application pending; current published releases (`v0.5.0` and earlier) are unsigned.
