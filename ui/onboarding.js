// Onboarding wizard, OpenAI-compatible API provider editor, proxy & storage settings.
const ensembleSetup = (() => {
  const PRESETS = [
    { name: "OpenAI", baseUrl: "https://api.openai.com/v1", model: "gpt-4o-mini" },
    { name: "DeepSeek", baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat" },
    { name: "Gemini (OpenAI 兼容)", baseUrl: "https://generativelanguage.googleapis.com/v1beta/openai", model: "gemini-2.5-flash" },
    { name: "通义千问", baseUrl: "https://dashscope.aliyuncs.com/compatible-mode/v1", model: "qwen-plus" },
    { name: "OpenRouter", baseUrl: "https://openrouter.ai/api/v1", model: "openai/gpt-4o-mini" },
    { name: "Ollama (本机)", baseUrl: "http://127.0.0.1:11434/v1", model: "qwen2.5-coder:7b" },
    { name: "LM Studio (本机)", baseUrl: "http://127.0.0.1:1234/v1", model: "local-model" },
  ];
  const MODE_LABELS = {
    custom: "安装时自定义目录",
    portable: "便携模式（程序同级 data）",
    localappdata: "用户本地目录",
  };
  let shownAuto = false;
  let obStep = 1;
  let obChoice = "api";
  let apiDraft = null;
  let proxyDraft = null;
  let localServices = [];
  let localDetecting = false;
  let obStarterCreated = false;
  let obProbeWarn = "";

  function readyLocalEngines() {
    return Object.values(state?.engines || {}).filter(e => e.ready && e.source !== "api");
  }
  function readyApiEngines() {
    return Object.values(state?.engines || {}).filter(e => e.ready && e.source === "api");
  }
  function onboardingOpen() {
    return !!($("#drawer")?.open && $("#drawer")?.querySelector(".ob-steps"));
  }
  async function detectLocalModels() {
    if (localDetecting) return;
    localDetecting = true;
    try {
      const res = await command("localModelsDetect");
      localServices = Array.isArray(res?.services) ? res.services : [];
      if (onboardingOpen() && obStep === 1) renderOnboarding();
    } catch {
      localServices = [];
    } finally {
      localDetecting = false;
    }
  }
  function maybeAutoOpen(s) {
    if (shownAuto || !s?.needsOnboarding || $("#drawer")?.open) return;
    shownAuto = true;
    obStep = 1;
    obStarterCreated = false;
    obProbeWarn = "";
    const hasLocal = Object.values(s.engines || {}).some(e => e.ready && e.source !== "api");
    obChoice = hasLocal ? "cli" : "api";
    renderOnboarding();
    detectLocalModels();
  }

  function stepHeader() {
    const items = [[1, "环境检测"], [2, "配置接入"], [3, "创建团队"]];
    return `<div class="ob-steps">${items.map(([n, label], idx) =>
      `${idx ? '<span class="ob-step-sep">›</span>' : ""}<span class="ob-step ${obStep === n ? "on" : obStep > n ? "done" : ""}">${n}. ${label}</span>`
    ).join("")}</div>`;
  }

  function proxySection(prefix = "setProxy") {
    const cfg = proxyDraft || state?.proxy || { mode: "system", url: "", regionCheck: false };
    const modes = [["system", "跟随系统"], ["direct", "直连"], ["custom", "自定义代理"]];
    return `<div class="proxy-panel" data-proxy-prefix="${prefix}">
      <div class="segments" role="group" aria-label="网络代理模式">
        ${modes.map(([v, label]) => `<button type="button" data-act="proxyMode" data-mode="${v}" data-prefix="${prefix}" aria-pressed="${cfg.mode === v}">${label}</button>`).join("")}
      </div>
      <div class="ob-field" id="${prefix}UrlWrap" ${cfg.mode === "custom" ? "" : "hidden"}>
        <label for="${prefix}Url">HTTP 代理地址</label>
        <input id="${prefix}Url" spellcheck="false" placeholder="http://127.0.0.1:7890" value="${esc(cfg.url || "")}">
        <small>仅支持 http/https 代理，不含账号密码。适用于 API 请求和内置 Antigravity。</small>
      </div>
      <label class="ob-inline-check">
        <input type="checkbox" id="${prefix}Region" ${cfg.regionCheck ? "checked" : ""}>
        <span>调用 Antigravity 前检测 Google 出口地区（可选）</span>
      </label>
      <div><button type="button" data-act="saveProxy" data-prefix="${prefix}">${icon("check", 15)}保存网络设置</button></div>
    </div>`;
  }

  function storageSection() {
    const info = state?.paths || {};
    return `<div class="storage-box">
      <div class="storage-line"><span>当前模式</span><b>${esc(MODE_LABELS[info.mode] || "本地目录")}</b></div>
      <div class="storage-line"><span>安装目录</span><code translate="no">${esc(info.appDir || "")}</code></div>
      <div class="storage-line"><span>数据目录</span><code translate="no">${esc(info.dataDir || "")}</code></div>
      <div class="storage-line"><span>备份目录</span><code translate="no">${esc(info.backupsDir || "")}</code></div>
      <div><button type="button" data-act="openDataDir">${icon("project", 15)}打开数据目录</button></div>
    </div>
    <p class="fine sub">会话库、草稿、备份、WebView2 缓存与临时文件均存放在上述数据目录，不强制写入 C 盘。</p>`;
  }

  function presetButtons(targetPrefix) {
    return `<div class="ob-presets">${PRESETS.map((p, i) =>
      `<button type="button" data-act="apiPreset" data-idx="${i}" data-target="${targetPrefix}">${esc(p.name)}</button>`
    ).join("")}</div>`;
  }

  function apiFields(draft, targetPrefix) {
    const isEdit = !!draft.id;
    return `${presetButtons(targetPrefix)}
      <div class="formPair">
        <div class="ob-field"><label for="${targetPrefix}Label">名称</label>
          <input id="${targetPrefix}Label" maxlength="32" placeholder="例如 DeepSeek" value="${esc(draft.label || "")}"></div>
        <div class="ob-field"><label for="${targetPrefix}Model">默认模型 ID</label>
          <input id="${targetPrefix}Model" maxlength="100" spellcheck="false" placeholder="例如 deepseek-chat" value="${esc(draft.defaultModel || "")}"></div>
      </div>
      <div class="ob-field"><label for="${targetPrefix}Url">API Base URL</label>
        <input id="${targetPrefix}Url" spellcheck="false" placeholder="https://api.openai.com/v1" value="${esc(draft.baseUrl || "")}">
        <small>兼容 OpenAI Chat Completions 接口。远程地址须为 https://；本机 Ollama/LM Studio 可用 http://127.0.0.1。</small></div>
      <div class="ob-field"><label for="${targetPrefix}Key">API Key</label>
        <div class="ob-field-row">
          <input id="${targetPrefix}Key" type="password" autocomplete="new-password" spellcheck="false" placeholder="${isEdit && draft.hasKey ? "留空保留已保存的 Key" : "本机 Ollama 可留空；远程服务必填"}">
          <button type="button" data-act="testApiProvider" data-target="${targetPrefix}">${icon("refresh", 15)}测试并拉取模型</button>
        </div>
        <small>Key 安全存储在 Windows 凭据管理器中，绝不写入配置文件或日志。</small></div>
      <div class="ob-field"><label for="${targetPrefix}Models">可用模型列表（每行一个，可留空）</label>
        <textarea id="${targetPrefix}Models" rows="2" spellcheck="false" placeholder="测试成功后自动填入">${esc((draft.models || []).join("\n"))}</textarea></div>
      <label class="ob-inline-check"><input type="checkbox" id="${targetPrefix}JsonMode" ${draft.jsonMode ? "checked" : ""}><span>启用 JSON 对象模式（网关不支持时自动回退）</span></label>
      <label class="ob-inline-check"><input type="checkbox" id="${targetPrefix}Image" ${draft.supportsImage ? "checked" : ""}><span>支持图片输入（多模态模型识图，OpenAI image_url 格式）</span></label>
      <div class="ob-note"><strong>能力说明：</strong>API 成员采用进程内流式连接与自动重试，通过工作台协议完成规划、并行分工、协商、互审与草稿交付，不含本地终端执行能力。</div>`;
  }

  function renderOnboarding() {
    const locals = readyLocalEngines();
    const apis = readyApiEngines();
    const paths = state?.paths || {};
    proxyDraft = structuredClone(state?.proxy || { mode: "system", url: "", regionCheck: false });
    let body = stepHeader();
    let foot = "";

    if (obStep === 1) {
      const localBar = localServices.length
        ? `<div class="ob-local-bar"><span>${icon("check", 14)}检测到本机模型服务，免填 Key 一键接入：</span>
            <div class="ob-local-actions">${localServices.map((svc, idx) =>
              `<button type="button" data-act="obUseLocal" data-idx="${idx}">${esc(svc.label)}${svc.models?.length ? `（${svc.models.length} 个模型）` : ""}</button>`
            ).join("")}</div></div>`
        : "";
      body += `<div class="ob-hero"><h3>欢迎使用 Ensemble</h3>
        <p>在一个窗口里调度多个独立 Agent 并行分工、互相审查并人工验收文件。无需预装复杂开发环境。</p></div>
        <div class="ob-status-grid">
          <div class="ob-status-row"><span>已检测到的本机 Agent CLI</span><b>${locals.length ? esc(locals.map(e => e.label).join("、")) : "暂未检测到"}</b></div>
          <div class="ob-status-row"><span>已配置的 API 服务商</span><b>${apis.length ? esc(apis.map(e => e.label).join("、")) : "尚未配置"}</b></div>
          <div class="ob-status-row"><span>数据存储目录</span><code translate="no">${esc(paths.dataDir || "")}</code></div>
        </div>
        ${localBar}
        <div class="ob-choices">
          <button type="button" class="ob-card ${obChoice === "api" ? "selected" : ""}" data-act="obSelect" data-choice="api">
            <span class="ob-tag">推荐 · 零 CLI 依赖</span>
            <b>填入 API Key 快速体验</b>
            <small>填写任意兼容 OpenAI 的接口（DeepSeek、OpenAI、Gemini、通义千问、OpenRouter 或本机 Ollama）即可创建 3 人协同团队。</small>
          </button>
          <button type="button" class="ob-card ${obChoice === "cli" ? "selected" : ""}" data-act="obSelect" data-choice="cli">
            <b>接入本机 Agent CLI</b>
            <small>${locals.length ? `已发现 ${locals.length} 个可用 CLI，可直接使用完整本地工具链协同。` : "若你已安装 Codex、OpenCode、Claude Code 等，可手动指定路径接入。"}</small>
          </button>
        </div>`;
      foot = `<button type="button" data-act="obSkip">稍后配置</button>
        <button type="button" class="primary" data-act="obNext">下一步 ${icon("right", 14)}</button>`;
    } else if (obStep === 2) {
      if (obChoice === "api") {
        apiDraft = apiDraft || { label: "DeepSeek", baseUrl: "https://api.deepseek.com/v1", defaultModel: "deepseek-chat", models: ["deepseek-chat"], hasKey: false };
        const warnHtml = obProbeWarn
          ? `<div class="ob-warn-box"><b>配置已保存，但轻量连通性检查未通过：</b>${esc(obProbeWarn)}。你可以修正后重试，或点击「忽略检查并继续」。</div>`
          : "";
        body += `<div class="ob-hero"><h3>配置 API 服务商</h3>
          <p>只需填写一个兼容接口，保存时会顺手做轻量测活并生成「负责人 / 实现 / 审查」3 人团队。</p></div>
          ${warnHtml}
          ${apiFields(apiDraft, "obApi")}
          <details class="ob-proxy-fold"><summary>网络代理设置（可选）</summary>${proxySection("obProxy")}</details>`;
        foot = `<button type="button" data-act="obBack">上一步</button>
          ${obProbeWarn ? `<button type="button" data-act="obNext">忽略检查并继续</button>` : `<button type="button" data-act="obSkip">跳过</button>`}
          <button type="button" class="primary" data-act="obSaveApi">${obProbeWarn ? "重试保存并检测" : "保存并创建团队"} ${icon("check", 15)}</button>`;
      } else {
        body += `<div class="ob-hero"><h3>本机 Agent CLI 检测结果</h3>
          <p>Ensemble 会自动识别 PATH 与常见安装目录下的 CLI，也可以手动添加自定义引擎。</p></div>
          <div class="ob-status-grid">
            ${Object.values(state?.engines || {}).filter(e => e.source !== "api").map(e =>
              `<div class="ob-status-row"><b translate="no">${esc(e.label)}</b><span>${e.ready ? "已找到" : "未找到"}</span></div>`
            ).join("")}
          </div>
          <div class="row" style="flex-wrap:wrap">
            <button type="button" data-act="detect">${icon("refresh", 15)}重新检测</button>
            <button type="button" data-act="register">${icon("plus", 15)}手动接入本地引擎</button>
          </div>
          <details class="ob-proxy-fold"><summary>网络代理设置（可选）</summary>${proxySection("obProxy")}</details>`;
        foot = `<button type="button" data-act="obBack">上一步</button>
          <button type="button" data-act="obSkip">稍后配置</button>
          <button type="button" class="primary" data-act="obNext" ${locals.length || apis.length ? "" : "disabled"}>下一步 ${icon("right", 14)}</button>`;
      }
    } else {
      const pool = [...apis, ...locals];
      const leadEngine = pool[0]?.label || "默认引擎";
      const readyLine = obStarterCreated
        ? `示例团队已就绪（基于 ${esc(leadEngine)}${pool.length > 1 ? " 等已就绪引擎" : ""}），无需重复创建。`
        : `工作台将为你创建包含 3 名独立会话成员的示例团队（基于 ${esc(leadEngine)}${pool.length > 1 ? " 等已就绪引擎" : ""}）。`;
      body += `<div class="ob-hero"><h3>已准备好体验多 Agent 协同</h3>
        <p>${readyLine}</p></div>
        <div class="ob-team-preview">
          <div class="ob-role-card"><b>${icon("crown", 14)}负责人</b><small>分析需求、拆解并行分工、协调分歧并核对最终交付。</small></div>
          <div class="ob-role-card"><b>${icon("code", 14)}实现</b><small>按分工编写或修改草稿，有问题直接向同伴协商。</small></div>
          <div class="ob-role-card"><b>${icon("check", 14)}审查（只读）</b><small>独立审查草稿缺陷并退回作者修订，不直接改写文件。</small></div>
        </div>
        <p class="sub">可直接一键创建独立示例练习目录并打开，或者稍后自行选择本地项目文件夹。</p>`;
      foot = `<button type="button" data-act="obBack">上一步</button>
        <button type="button" data-act="obFinish">${obStarterCreated ? "稍后自选项目" : "创建团队并自选项目"}</button>
        <button type="button" class="primary" data-act="obPlayground">${icon("project", 15)}一键创建练习项目并开始</button>`;
    }

    modal("快速开始", "ensemble", body, foot, "onboarding", true);
  }

  function readApiForm(prefix) {
    const val = suffix => ($(`#${prefix}${suffix}`)?.value || "").trim();
    const models = val("Models").split(/\r?\n/).map(s => s.trim()).filter(Boolean);
    return {
      id: apiDraft?.id || "",
      label: val("Label"),
      baseUrl: val("Url"),
      defaultModel: val("Model"),
      apiKey: $(`#${prefix}Key`)?.value || "",
      models,
      jsonMode: !!$(`#${prefix}JsonMode`)?.checked,
      supportsImage: !!$(`#${prefix}Image`)?.checked,
    };
  }

  function openApiForm(existing = null) {
    apiDraft = existing ? structuredClone(existing) : {
      id: "", label: "", baseUrl: "https://api.deepseek.com/v1", defaultModel: "", models: [], hasKey: false,
    };
    const title = existing ? "编辑 API 服务商" : "添加 API 服务商";
    const delBtn = existing ? `<button type="button" data-act="deleteApiProvider" data-id="${esc(existing.id)}">移除</button>` : "";
    modal(title, "engines", `<div class="teamFields">${apiFields(apiDraft, "editApi")}</div>`,
      `${delBtn}<span class="spacer"></span><button type="button" data-act="manage">返回</button><button type="button" class="primary" data-act="saveApiProvider">${icon("check", 15)}保存</button>`, "api-provider");
  }

  async function saveProxyFrom(prefix) {
    const mode = proxyDraft?.mode || state?.proxy?.mode || "system";
    const url = ($(`#${prefix}Url`)?.value || "").trim();
    const regionCheck = !!$(`#${prefix}Region`)?.checked;
    const saved = await command("proxySave", { proxy: { mode, url, regionCheck } });
    proxyDraft = saved.proxy;
    toast("网络设置已保存");
  }

  async function act(b) {
    const a = b.dataset.act;
    switch (a) {
      case "openOnboarding":
        obStep = 1;
        obStarterCreated = false;
        obProbeWarn = "";
        obChoice = readyLocalEngines().length ? "cli" : "api";
        renderOnboarding();
        detectLocalModels();
        return;
      case "obUseLocal": {
        const svc = localServices[Number(b.dataset.idx)];
        if (!svc) return;
        apiDraft = {
          id: "",
          label: svc.label,
          baseUrl: svc.baseUrl,
          defaultModel: svc.defaultModel || "",
          models: svc.models || [],
          hasKey: false,
        };
        obProbeWarn = "";
        obChoice = "api";
        obStep = 2;
        renderOnboarding();
        return;
      }
      case "obSelect":
        obChoice = b.dataset.choice === "cli" ? "cli" : "api";
        renderOnboarding();
        return;
      case "obNext":
        obStep = Math.min(3, obStep + 1);
        renderOnboarding();
        return;
      case "obBack":
        obStep = Math.max(1, obStep - 1);
        renderOnboarding();
        return;
      case "obSkip":
        await command("onboardingDone");
        dismiss();
        return;
      case "obSaveApi": {
        const draft = readApiForm("obApi");
        const res = await command("apiProviderSave", { provider: draft, createStarter: true, probe: true });
        obStarterCreated = !!res.starterCreated;
        if (res.probeOk === false) {
          apiDraft = { ...res.provider, apiKey: "" };
          obProbeWarn = res.probeWarning || "连接测试失败";
          renderOnboarding();
          toast("已保存，但连通性检查未通过", true);
          return;
        }
        apiDraft = null;
        obProbeWarn = "";
        obStep = 3;
        renderOnboarding();
        toast(res.probeWarning ? `已保存：${res.probeWarning}` : "API 服务商已保存并通过连通性检查");
        return;
      }
      case "obFinish": {
        if (!obStarterCreated) {
          const pool = [...readyApiEngines(), ...readyLocalEngines()];
          await command("createStarterTeam", { engine: pool[0]?.id });
        }
        obStarterCreated = false;
        obProbeWarn = "";
        dismiss();
        toast("示例团队已就绪，选择项目文件夹即可开始");
        return;
      }
      case "obPlayground": {
        if (!obStarterCreated) {
          const pool = [...readyApiEngines(), ...readyLocalEngines()];
          await command("createStarterTeam", { engine: pool[0]?.id });
        }
        await command("createPlayground");
        obStarterCreated = false;
        obProbeWarn = "";
        dismiss();
        chatMode("chat");
        $("#prompt").focus();
        toast("示例练习项目已就绪，点选示例需求即可开始");
        return;
      }
      case "addApiProvider":
        locked();
        openApiForm(null);
        return;
      case "editApiProvider": {
        locked();
        const item = (state.apiProviders || []).find(p => p.id === b.dataset.id);
        if (!item) throw Error("找不到该 API 服务商");
        openApiForm(item);
        return;
      }
      case "apiPreset": {
        const p = PRESETS[Number(b.dataset.idx)];
        const t = b.dataset.target;
        if (!p || !t) return;
        if ($(`#${t}Label`)) $(`#${t}Label`).value = p.name.split(" ")[0];
        if ($(`#${t}Url`)) $(`#${t}Url`).value = p.baseUrl;
        if ($(`#${t}Model`)) $(`#${t}Model`).value = p.model;
        if ($(`#${t}Models`) && !$(`#${t}Models`).value.trim()) $(`#${t}Models`).value = p.model;
        return;
      }
      case "testApiProvider": {
        const t = b.dataset.target;
        const draft = readApiForm(t);
        const res = await command("apiProviderTest", { provider: draft });
        if (res.models?.length) {
          if ($(`#${t}Models`)) $(`#${t}Models`).value = res.models.slice(0, 50).join("\n");
          if ($(`#${t}Model`) && !$(`#${t}Model`).value.trim()) $(`#${t}Model`).value = res.current || res.models[0];
          toast(`连接成功，读取到 ${res.models.length} 个模型`);
        } else {
          toast("连接成功，但未返回模型列表，可手动填写模型 ID");
        }
        return;
      }
      case "saveApiProvider": {
        const draft = readApiForm("editApi");
        await command("apiProviderSave", { provider: draft });
        apiDraft = null;
        manageEngines();
        toast("API 服务商已保存");
        return;
      }
      case "deleteApiProvider": {
        locked();
        await command("apiProviderDelete", { id: b.dataset.id });
        apiDraft = null;
        manageEngines();
        toast("已移除 API 服务商");
        return;
      }
      case "proxyMode": {
        const prefix = b.dataset.prefix;
        proxyDraft = { ...(proxyDraft || state?.proxy || {}), mode: b.dataset.mode };
        for (const btn of ui.querySelectorAll(`[data-proxy-prefix="${prefix}"] [data-act="proxyMode"]`)) {
          btn.setAttribute("aria-pressed", String(btn.dataset.mode === proxyDraft.mode));
        }
        const wrap = $(`#${prefix}UrlWrap`);
        if (wrap) wrap.hidden = proxyDraft.mode !== "custom";
        return;
      }
      case "saveProxy":
        return saveProxyFrom(b.dataset.prefix);
      case "openDataDir":
        return command("openDataDir");
    }
  }

  const ACTIONS = new Set([
    "openOnboarding", "obSelect", "obUseLocal", "obNext", "obBack", "obSkip", "obSaveApi", "obFinish", "obPlayground",
    "addApiProvider", "editApiProvider", "apiPreset", "testApiProvider", "saveApiProvider",
    "deleteApiProvider", "proxyMode", "saveProxy", "openDataDir",
  ]);
  return { maybeAutoOpen, proxySection, storageSection, act, handles: a => ACTIONS.has(a) };
})();
