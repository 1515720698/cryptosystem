/* Commercial-Crypto Electronic Document System Frontend (BESTI Portal Theme) */
const state = {
  token: localStorage.getItem("edoc_token") || "",
  user: null,
  activeTab: "home",
  dicts: [],
  receivers: [],
  engine: null,
};

const STATUS_META = {
  DRAFT: ["草稿", "b-gray"],
  PENDING_REVIEW: ["待审核", "b-amber"],
  APPROVED: ["已审核通过", "b-blue"],
  REJECTED: ["已驳回", "b-red"],
  SENT: ["已发送（待签收）", "b-purple"],
  RECEIVED: ["已签收（待办理）", "b-blue"],
  PROCESSED: ["已办理归档", "b-green"],
  ACTIVE: ["激活", "b-green"],
  ROTATED: ["已轮换（历史保留）", "b-amber"],
  REVOKED: ["已吊销", "b-red"],
  DESTROYED: ["已销毁", "b-gray"],
  LOCKED: ["已锁定", "b-red"],
  DISABLED: ["已停用", "b-gray"],
  SUCCESS: ["成功", "b-green"],
  DENIED: ["拦截/拒绝", "b-red"],
  FAIL: ["失败", "b-amber"],
};

const TABS = [
  { id: "draft", label: "公文起草", short: "草", perm: "doc:draft" },
  { id: "outbox", label: "发文管理", short: "发", perm: "doc:view_outbox" },
  { id: "review", label: "发文审核", short: "审", perm: "doc:review" },
  { id: "inbox", label: "收文管理", short: "收", perm: "doc:view_inbox" },
  { id: "orgs", label: "组织单位", short: "单", perm: "sys:org_manage" },
  { id: "users", label: "用户管理与备份", short: "户", perm: "sys:user_manage" },
  { id: "dicts", label: "数据字典（选做）", short: "典", perm: "sys:dict_manage" },
  { id: "perms", label: "权限设置", short: "权", perm: "sec:perm_manage" },
  { id: "keys", label: "密钥全生命周期", short: "钥", perm: "sec:key_manage" },
  { id: "audit", label: "安全审计日志", short: "计", perm: "audit:log_view" },
];

function esc(val) {
  return String(val ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function badge(code) {
  const [text, cls] = STATUS_META[code] || [code, "b-gray"];
  return `<span class="badge ${cls}">${esc(text)}</span>`;
}

function toast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => el.classList.add("hidden"), 2800);
}

function greetingText() {
  const h = new Date().getHours();
  if (h < 6) return "凌晨好";
  if (h < 12) return "上午好";
  if (h < 14) return "中午好";
  if (h < 18) return "下午好";
  return "晚上好";
}

function avatarChar(name) {
  const clean = String(name || "密").trim();
  return clean ? clean[0] : "密";
}

async function api(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (options.body && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  if (state.token) {
    headers["Authorization"] = `Bearer ${state.token}`;
  }
  const resp = await fetch(path, { ...options, headers });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    if (resp.status === 401 && state.user) {
      resetToLogin();
    }
    throw new Error(data.error || `请求失败 (${resp.status})`);
  }
  return data;
}

function openModal(title, html) {
  document.getElementById("modal-title").textContent = title;
  document.getElementById("modal-body").innerHTML = html;
  document.getElementById("modal-backdrop").classList.remove("hidden");
}

function closeModal() {
  document.getElementById("modal-backdrop").classList.add("hidden");
}

function resetToLogin() {
  state.token = "";
  state.user = null;
  localStorage.removeItem("edoc_token");
  document.getElementById("app-view").classList.add("hidden");
  document.getElementById("login-view").classList.remove("hidden");
}

function hasPerm(perm) {
  return Boolean(state.user && state.user.permissions && state.user.permissions.includes(perm));
}

async function initApp() {
  try {
    const h = await api("/api/health");
    state.engine = h.engine;
    const banner = `密码引擎：${h.engine.openssl_version} | 算法：${h.engine.algorithms.join("、")}`;
    document.getElementById("engine-banner").textContent = banner;
    document.getElementById("sidebar-engine").textContent = `国密引擎：SM2 · SM3 · SM4`;
  } catch (e) {
    document.getElementById("engine-banner").textContent = "密码引擎探测失败：" + e.message;
  }

  if (state.token) {
    try {
      const me = await api("/api/auth/me");
      state.user = me.user;
      await enterWorkspace();
      return;
    } catch {
      resetToLogin();
    }
  }
}

async function enterWorkspace() {
  document.getElementById("login-view").classList.add("hidden");
  document.getElementById("app-view").classList.remove("hidden");
  document.getElementById("user-badge").textContent = state.user.role_label;
  document.getElementById("user-info").textContent = state.user.real_name;
  document.getElementById("header-avatar").textContent = avatarChar(state.user.real_name);

  try {
    const [dictsRes, recvRes] = await Promise.all([api("/api/meta/dicts"), api("/api/meta/receivers")]);
    state.dicts = dictsRes.items;
    state.receivers = recvRes.items;
  } catch {
    state.dicts = [];
    state.receivers = [];
  }

  const visibleTabs = TABS.filter((t) => hasPerm(t.perm));
  const nav = document.getElementById("nav-menu");
  const homeBtn = `<button class="nav-item" data-tab="home">工作台首页</button>`;
  nav.innerHTML = homeBtn + visibleTabs
    .map((t) => `<button class="nav-item" data-tab="${t.id}">${esc(t.label)}</button>`)
    .join("");
  nav.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  // Populate Launchpad grid
  const lpGrid = document.getElementById("launchpad-grid");
  lpGrid.innerHTML = [
    `<button class="launchpad-tile" data-tab="home"><span class="tile-icon">首</span><span>工作台首页</span></button>`,
    ...visibleTabs.map((t) => `<button class="launchpad-tile" data-tab="${t.id}"><span class="tile-icon">${esc(t.short)}</span><span>${esc(t.label)}</span></button>`),
  ].join("");
  lpGrid.querySelectorAll(".launchpad-tile").forEach((tile) => {
    tile.addEventListener("click", () => {
      document.getElementById("launchpad-panel").classList.add("hidden");
      document.getElementById("launchpad-btn").classList.remove("active");
      switchTab(tile.dataset.tab);
    });
  });

  await switchTab("home");
}

async function switchTab(tabId) {
  state.activeTab = tabId;
  const tabMeta = tabId === "home" ? { label: "工作台首页" } : TABS.find((t) => t.id === tabId);
  document.getElementById("page-title").textContent = tabMeta ? tabMeta.label : "工作台";
  document.querySelectorAll(".nav-item").forEach((el) => {
    el.classList.toggle("active", el.dataset.tab === tabId);
  });

  const renderers = {
    home: renderHome,
    draft: renderDraft,
    outbox: renderOutbox,
    review: renderReview,
    inbox: renderInbox,
    orgs: renderOrgs,
    users: renderUsers,
    dicts: renderDicts,
    perms: renderPerms,
    keys: renderKeys,
    audit: renderAudit,
  };
  const fn = renderers[tabId];
  if (fn) await fn();
}

function dictOptions(dictType) {
  return state.dicts
    .filter((d) => d.dict_type === dictType)
    .map((d) => `<option value="${esc(d.dict_label)}">${esc(d.dict_label)}</option>`)
    .join("");
}

// ------------------------------------------------------------------
// 0. BESTI Portal Dashboard Home (2x2 Grid)
// ------------------------------------------------------------------
async function renderHome() {
  const area = document.getElementById("content-area");
  const visibleTabs = TABS.filter((t) => hasPerm(t.perm));

  let messagesHtml = `<div class="alert alert-info">当前角色工作台已就绪，可通过上方标签页或“我的应用”进入各模块。</div>`;
  try {
    if (hasPerm("doc:view_inbox")) {
      const inbox = await loadBox("inbox");
      if (inbox.length) {
        messagesHtml = `<div class="msg-list">${inbox.slice(0, 4).map((d) => `
          <div class="msg-row">
            <div><span class="mono">${esc(d.doc_no)}</span> · ${esc(d.title)} <span style="color:var(--muted)">(${esc(d.sender_name)})</span></div>
            <div>${badge(d.status)}</div>
          </div>`).join("")}</div>`;
      } else {
        messagesHtml = `<div class="alert alert-info">暂无待签收或待办理公文。</div>`;
      }
    } else if (hasPerm("doc:review")) {
      const rv = await loadBox("review", "", "PENDING_REVIEW");
      messagesHtml = rv.length
        ? `<div class="msg-list">${rv.slice(0, 4).map((d) => `
            <div class="msg-row">
              <div><span class="mono">${esc(d.doc_no)}</span> · ${esc(d.title)}</div>
              <div>${badge(d.status)}</div>
            </div>`).join("")}</div>`
        : `<div class="alert alert-info">当前没有待审核的发文。</div>`;
    } else if (hasPerm("sec:key_manage")) {
      const ks = await api("/api/keys");
      messagesHtml = `<div class="msg-list">${ks.items.slice(0, 4).map((k) => `
        <div class="msg-row">
          <div><span class="mono">${esc(k.key_uid)}</span> · ${esc(k.algorithm)} (V${k.version})</div>
          <div>${badge(k.status)}</div>
        </div>`).join("")}</div>`;
    } else if (hasPerm("audit:log_view")) {
      const logs = await api("/api/audit/logs?limit=4");
      messagesHtml = `<div class="msg-list">${logs.items.map((l) => `
        <div class="msg-row">
          <div>#${l.seq} <span class="mono">${esc(l.action)}</span> · ${esc(l.detail)}</div>
          <div>${badge(l.result)}</div>
        </div>`).join("")}</div>`;
    } else if (hasPerm("sys:user_manage")) {
      const us = await api("/api/users");
      messagesHtml = `<div class="alert alert-info">当前系统共维护 ${us.items.length} 个用户账号（均已启用加盐 SM3 口令存储）。</div>`;
    }
  } catch {}

  const linksHtml = visibleTabs.map((t) => `
    <button type="button" class="common-link-item" data-jump="${t.id}">
      <span class="blue-dot"></span><span>${esc(t.label)}</span>
    </button>`).join("");

  const shortcutsHtml = visibleTabs.slice(0, 4).map((t) => `
    <button type="button" class="shortcut-tile" data-jump="${t.id}">
      <span class="shortcut-box">${esc(t.short)}</span>
      <span>${esc(t.label)}</span>
    </button>`).join("");

  area.innerHTML = `
    <div class="dash-greeting-bar">
      <div class="dash-greeting-text">${greetingText()}，${esc(state.user.real_name)}！</div>
      <div class="dash-greeting-actions">
        <button id="dash-refresh" type="button" class="dash-refresh-btn">刷新工作台</button>
        <button id="dash-open-apps" type="button" class="dash-switch-pill">${esc(state.user.role_label)}工作中心</button>
      </div>
    </div>

    <div class="dash-grid">
      <section class="portal-card">
        <div class="portal-card-head">
          <span>个人数字身份与所属单位</span>
          <span class="badge b-red">SM2/SM3/SM4 已就绪</span>
        </div>
        <div class="profile-box">
          <div class="profile-avatar-lg">${esc(avatarChar(state.user.real_name))}</div>
          <div>
            <div class="profile-meta-title">${esc(state.user.real_name)}</div>
            <div class="profile-meta-line">所属单位：${esc(state.user.org_name)}</div>
            <div class="profile-meta-line">系统角色：${esc(state.user.role_label)}（账号：${esc(state.user.username)}）</div>
            <div class="profile-meta-line">身份认证：加盐 SM3 口令杂凑 + RBAC 三员隔离</div>
          </div>
        </div>
      </section>

      <section class="portal-card">
        <div class="portal-card-head"><span>常用功能入口</span></div>
        <div class="common-links-grid">${linksHtml}</div>
      </section>

      <section class="portal-card">
        <div class="portal-card-head">
          <span>消息与待办中心</span>
          <span style="font-size:12px;color:var(--muted)">实时动态</span>
        </div>
        ${messagesHtml}
      </section>

      <section class="portal-card">
        <div class="portal-card-head"><span>快捷入口</span></div>
        <div class="shortcut-grid">
          ${shortcutsHtml}
          <button type="button" class="shortcut-tile" id="dash-lp-trigger">
            <span class="shortcut-box">+</span>
            <span>全部应用</span>
          </button>
        </div>
      </section>
    </div>`;

  area.querySelectorAll("button[data-jump]").forEach((b) => {
    b.onclick = () => switchTab(b.dataset.jump);
  });
  document.getElementById("dash-refresh").onclick = () => renderHome();
  document.getElementById("dash-open-apps").onclick = () => document.getElementById("launchpad-btn").click();
  document.getElementById("dash-lp-trigger").onclick = () => document.getElementById("launchpad-btn").click();
}

// ------------------------------------------------------------------
// 1. Draft Document
// ------------------------------------------------------------------
async function renderDraft() {
  const recvOptions = state.receivers
    .filter((r) => r.id !== state.user.id)
    .map((r) => `<option value="${r.id}">${esc(r.real_name)}（${esc(r.org_name)} / ${esc(r.username)}）</option>`)
    .join("");

  document.getElementById("content-area").innerHTML = `
    <div class="card">
      <h2 class="card-title">起草电子公文（保存时自动 SM4 加密存储 + 计算 SM3 摘要）</h2>
      <form id="draft-form" class="form-stack">
        <div class="grid-2">
          <label><span>公文标题</span><input id="doc-title" required placeholder="例如：关于开展商用密码应用自查的通知" /></label>
          <label><span>收文人（支持 SM2 数字信封加密）</span><select id="doc-receiver" required>${recvOptions}</select></label>
        </div>
        <div class="grid-3">
          <label><span>公文文种</span><select id="doc-type">${dictOptions("doc_type")}</select></label>
          <label><span>密级</span><select id="doc-sec">${dictOptions("security_level")}</select></label>
          <label><span>紧急程度</span><select id="doc-urg">${dictOptions("urgency")}</select></label>
        </div>
        <label>
          <span>公文正文</span>
          <textarea id="doc-content" rows="8" required placeholder="请输入公文正文内容..."></textarea>
        </label>
        <div class="actions">
          <button type="button" id="btn-save-draft" class="btn btn-ghost">保存草稿</button>
          <button type="button" id="btn-submit-review" class="btn btn-primary">起草并提交审核</button>
        </div>
      </form>
    </div>`;

  const submitDoc = async (submitReview) => {
    try {
      const res = await api("/api/docs", {
        method: "POST",
        body: JSON.stringify({
          title: document.getElementById("doc-title").value,
          receiver_id: Number(document.getElementById("doc-receiver").value),
          doc_type: document.getElementById("doc-type").value,
          security_level: document.getElementById("doc-sec").value,
          urgency: document.getElementById("doc-urg").value,
          content: document.getElementById("doc-content").value,
          submit_review: submitReview,
        }),
      });
      toast(`公文 ${res.doc_no} 已创建（SM3=${res.content_sm3.slice(0, 12)}...）`);
      await switchTab("outbox");
    } catch (e) {
      toast("操作失败：" + e.message);
    }
  };
  document.getElementById("btn-save-draft").onclick = () => submitDoc(false);
  document.getElementById("btn-submit-review").onclick = () => submitDoc(true);
}

// ------------------------------------------------------------------
// 2. Outbox / Review / Inbox
// ------------------------------------------------------------------
async function openDocDetail(docId) {
  try {
    const d = await api(`/api/docs/${docId}`);
    const cr = d.crypto_report;
    const envBlock = cr.envelope_summary
      ? `<div><b>数字信封协议：</b>${esc(cr.envelope_summary.protocol)}（${esc(cr.envelope_summary.sender_key_uid)} → ${esc(cr.envelope_summary.receiver_key_uid)}）</div>
         <div><b>SM4 会话密钥信封密文(KC)：</b><span class="mono">${esc(cr.envelope_summary.wrapped_dek_preview)}</span></div>
         <div><b>发送方 SM2 签名(S1)：</b><span class="mono">${esc(cr.envelope_summary.signature_preview)}</span></div>
         <div><b>信封验签/完整性：</b>${cr.envelope_verified?.signature_verified ? "SM2 验签通过 + HMAC-SM3 通过" : "校验异常"}</div>`
      : `<div><b>传输信封：</b>尚未发送（当前为静态 SM4 密文存储）</div>`;

    openModal(`公文详情：${d.doc_no}`, `
      <div class="grid-2">
        <div><b>标题：</b>${esc(d.title)}</div>
        <div><b>状态：</b>${badge(d.status)}</div>
        <div><b>文种 / 密级 / 缓急：</b>${esc(d.doc_type)} / ${esc(d.security_level)} / ${esc(d.urgency)}</div>
        <div><b>发文 → 收文：</b>${esc(d.sender_name)}(${esc(d.sender_org)}) → ${esc(d.receiver_name)}(${esc(d.receiver_org)})</div>
      </div>
      <div><b>正文内容（实时解密还原）：</b><div class="doc-paper">${esc(d.content)}</div></div>
      ${d.review_comment ? `<div><b>审核意见（${esc(d.reviewer_name || "")}）：</b>${esc(d.review_comment)}</div>` : ""}
      ${d.process_note ? `<div><b>办理意见：</b>${esc(d.process_note)}</div>` : ""}
      <div class="crypto-box">
        <div><b>【商用密码安全验证报告】</b></div>
        <div><b>静态存储密钥：</b>${esc(cr.storage_key_uid)} | <b>SM4 密文预览：</b><span class="mono">${esc(cr.storage_cipher_preview)}</span></div>
        <div><b>原文 SM3 摘要：</b><span class="mono">${esc(cr.content_sm3)}</span></div>
        <div><b>审核员 SM2 签名校验：</b>${cr.review_sig_verified === null ? "未审核" : cr.review_sig_verified ? "Verified OK（防抵赖有效）" : "验签失败"}</div>
        ${envBlock}
        <div><b>签收回执 SM2 签名校验：</b>${cr.receipt_sig_verified === null ? "未签收" : cr.receipt_sig_verified ? "Verified OK（签收抗抵赖有效）" : "验签失败"}</div>
      </div>
    `);
  } catch (e) {
    toast("查看公文失败：" + e.message);
  }
}

function renderDocTable(rows, mode) {
  if (!rows.length) return `<div class="alert alert-info">暂无符合条件的公文记录。</div>`;
  return `
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>文号</th><th>标题</th><th>密级/缓急</th><th>发件人</th><th>收件人</th><th>状态</th><th>SM3 摘要</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          ${rows.map((r) => {
            const btns = [`<button class="btn btn-ghost btn-sm" data-act="view" data-id="${r.id}">查看/验真</button>`];
            if (mode === "outbox") {
              if (r.status === "DRAFT" || r.status === "REJECTED") {
                btns.push(`<button class="btn btn-primary btn-sm" data-act="submit" data-id="${r.id}">提交审核</button>`);
              }
              if (r.status === "APPROVED" && hasPerm("doc:send")) {
                btns.push(`<button class="btn btn-success btn-sm" data-act="send" data-id="${r.id}">封发数字信封</button>`);
              }
            } else if (mode === "review" && r.status === "PENDING_REVIEW") {
              btns.push(`<button class="btn btn-primary btn-sm" data-act="review" data-id="${r.id}" data-no="${esc(r.doc_no)}">审核签名</button>`);
            } else if (mode === "inbox") {
              if (r.status === "SENT" && hasPerm("doc:receive")) {
                btns.push(`<button class="btn btn-success btn-sm" data-act="receive" data-id="${r.id}">签收解封</button>`);
              }
              if (r.status === "RECEIVED" && hasPerm("doc:process")) {
                btns.push(`<button class="btn btn-primary btn-sm" data-act="process" data-id="${r.id}" data-no="${esc(r.doc_no)}">办理归档</button>`);
              }
            }
            return `<tr>
              <td class="mono">${esc(r.doc_no)}</td>
              <td>${esc(r.title)}</td>
              <td>${esc(r.security_level)} / ${esc(r.urgency)}</td>
              <td>${esc(r.sender_name)}</td>
              <td>${esc(r.receiver_name)}</td>
              <td>${badge(r.status)}</td>
              <td class="mono">${esc((r.content_sm3 || "").slice(0, 14))}...</td>
              <td><div class="actions">${btns.join("")}</div></td>
            </tr>`;
          }).join("")}
        </tbody>
      </table>
    </div>`;
}

async function loadBox(box, keyword = "", status = "") {
  const q = new URLSearchParams({ box, keyword, status }).toString();
  const data = await api(`/api/docs?${q}`);
  return data.items;
}

async function renderOutbox() {
  const area = document.getElementById("content-area");
  area.innerHTML = `
    <div class="card">
      <h2 class="card-title">发文管理与查询</h2>
      <div class="toolbar">
        <input id="ob-kw" placeholder="搜索文号或标题..." />
        <select id="ob-st">
          <option value="">全部状态</option>
          <option value="DRAFT">草稿</option>
          <option value="PENDING_REVIEW">待审核</option>
          <option value="APPROVED">已审核通过</option>
          <option value="REJECTED">已驳回</option>
          <option value="SENT">已发送</option>
          <option value="RECEIVED">已签收</option>
          <option value="PROCESSED">已办理</option>
        </select>
        <button id="ob-search" class="btn btn-primary">查询</button>
      </div>
      <div id="ob-list">加载中...</div>
    </div>`;

  const refresh = async () => {
    const rows = await loadBox("outbox", document.getElementById("ob-kw").value, document.getElementById("ob-st").value);
    const listEl = document.getElementById("ob-list");
    listEl.innerHTML = renderDocTable(rows, "outbox");
    listEl.querySelectorAll("button[data-act]").forEach((btn) => {
      btn.onclick = async () => {
        const id = Number(btn.dataset.id);
        const act = btn.dataset.act;
        try {
          if (act === "view") return openDocDetail(id);
          if (act === "submit") {
            await api(`/api/docs/${id}/submit`, { method: "POST" });
            toast("已提交审核");
          } else if (act === "send") {
            await api(`/api/docs/${id}/send`, { method: "POST" });
            toast("已生成 SM2+SM4 数字信封并发送");
          }
          await refresh();
        } catch (e) { toast(e.message); }
      };
    });
  };
  document.getElementById("ob-search").onclick = refresh;
  await refresh();
}

async function renderReview() {
  const area = document.getElementById("content-area");
  area.innerHTML = `
    <div class="card">
      <h2 class="card-title">发文审核（科长/处长 SM2 数字签名审核）</h2>
      <div class="toolbar">
        <input id="rv-kw" placeholder="搜索文号或标题..." />
        <select id="rv-st">
          <option value="PENDING_REVIEW">仅看待审核</option>
          <option value="">全部（含已审记录）</option>
        </select>
        <button id="rv-search" class="btn btn-primary">查询</button>
      </div>
      <div id="rv-list">加载中...</div>
    </div>`;

  const refresh = async () => {
    const rows = await loadBox("review", document.getElementById("rv-kw").value, document.getElementById("rv-st").value);
    const listEl = document.getElementById("rv-list");
    listEl.innerHTML = renderDocTable(rows, "review");
    listEl.querySelectorAll("button[data-act]").forEach((btn) => {
      btn.onclick = () => {
        const id = Number(btn.dataset.id);
        if (btn.dataset.act === "view") return openDocDetail(id);
        openModal(`公文审核：${btn.dataset.no}`, `
          <label><span>审核意见</span><textarea id="rev-comment" rows="3" placeholder="请输入审核意见...">同意印发。</textarea></label>
          <div class="actions">
            <button id="rev-approve" class="btn btn-success">审核通过（SM2 签名）</button>
            <button id="rev-reject" class="btn btn-danger">驳回退回</button>
          </div>
        `);
        const doRev = async (approved) => {
          try {
            await api(`/api/docs/${id}/review`, {
              method: "POST",
              body: JSON.stringify({ approved, comment: document.getElementById("rev-comment").value }),
            });
            closeModal();
            toast(approved ? "审核通过并完成 SM2 签名" : "已驳回公文");
            await refresh();
          } catch (e) { toast(e.message); }
        };
        document.getElementById("rev-approve").onclick = () => doRev(true);
        document.getElementById("rev-reject").onclick = () => doRev(false);
      };
    });
  };
  document.getElementById("rv-search").onclick = refresh;
  await refresh();
}

async function renderInbox() {
  const area = document.getElementById("content-area");
  area.innerHTML = `
    <div class="card">
      <h2 class="card-title">收文管理与签收处理</h2>
      <div class="toolbar">
        <input id="ib-kw" placeholder="搜索文号或标题..." />
        <select id="ib-st">
          <option value="">全部收文</option>
          <option value="SENT">待签收</option>
          <option value="RECEIVED">已签收待办</option>
          <option value="PROCESSED">已办理归档</option>
        </select>
        <button id="ib-search" class="btn btn-primary">查询</button>
      </div>
      <div id="ib-list">加载中...</div>
    </div>`;

  const refresh = async () => {
    const rows = await loadBox("inbox", document.getElementById("ib-kw").value, document.getElementById("ib-st").value);
    const listEl = document.getElementById("ib-list");
    listEl.innerHTML = renderDocTable(rows, "inbox");
    listEl.querySelectorAll("button[data-act]").forEach((btn) => {
      btn.onclick = async () => {
        const id = Number(btn.dataset.id);
        const act = btn.dataset.act;
        try {
          if (act === "view") return openDocDetail(id);
          if (act === "receive") {
            const res = await api(`/api/docs/${id}/receive`, { method: "POST" });
            toast(`签收成功！SM2 验签与数字信封解密通过（${res.doc_no}）`);
            return await refresh();
          }
          if (act === "process") {
            openModal(`公文办理：${btn.dataset.no}`, `
              <label><span>办理意见</span><textarea id="proc-note" rows="3" placeholder="请输入办理落实情况...">已阅并落实相关要求，归档备查。</textarea></label>
              <button id="proc-save" class="btn btn-primary">确认办理归档</button>
            `);
            document.getElementById("proc-save").onclick = async () => {
              try {
                await api(`/api/docs/${id}/process`, {
                  method: "POST",
                  body: JSON.stringify({ process_note: document.getElementById("proc-note").value }),
                });
                closeModal();
                toast("公文已办理归档");
                await refresh();
              } catch (e) { toast(e.message); }
            };
          }
        } catch (e) { toast(e.message); }
      };
    });
  };
  document.getElementById("ib-search").onclick = refresh;
  await refresh();
}

// ------------------------------------------------------------------
// 3. SysAdmin: Orgs, Users, Backup, Dicts
// ------------------------------------------------------------------
async function renderOrgs() {
  const area = document.getElementById("content-area");
  const data = await api("/api/orgs");
  area.innerHTML = `
    <div class="card">
      <h2 class="card-title">组织单位管理（系统管理员）</h2>
      <div class="toolbar">
        <input id="org-code" placeholder="单位编码 如 ORG-004" />
        <input id="org-name" placeholder="单位名称" />
        <input id="org-contact" placeholder="联系方式" />
        <button id="org-add" class="btn btn-primary">新增单位</button>
      </div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>ID</th><th>编码</th><th>名称</th><th>联系方式</th><th>创建时间</th><th>操作</th></tr></thead>
          <tbody>
            ${data.items.map((o) => `<tr>
              <td>${o.id}</td><td class="mono">${esc(o.code)}</td><td>${esc(o.name)}</td>
              <td>${esc(o.contact)}</td><td>${esc(o.created_at)}</td>
              <td><button class="btn btn-danger btn-sm" data-del="${o.id}">删除</button></td>
            </tr>`).join("")}
          </tbody>
        </table>
      </div>
    </div>`;

  document.getElementById("org-add").onclick = async () => {
    try {
      await api("/api/orgs", {
        method: "POST",
        body: JSON.stringify({
          code: document.getElementById("org-code").value,
          name: document.getElementById("org-name").value,
          contact: document.getElementById("org-contact").value,
        }),
      });
      toast("新增单位成功");
      await renderOrgs();
    } catch (e) { toast(e.message); }
  };
  area.querySelectorAll("button[data-del]").forEach((b) => {
    b.onclick = async () => {
      try {
        await api(`/api/orgs/${b.dataset.del}`, { method: "DELETE" });
        toast("已删除单位");
        await renderOrgs();
      } catch (e) { toast(e.message); }
    };
  });
}

async function renderUsers() {
  const area = document.getElementById("content-area");
  const [usersRes, orgsRes] = await Promise.all([api("/api/users"), api("/api/orgs")]);
  const orgOpts = orgsRes.items.map((o) => `<option value="${o.id}">${esc(o.name)}</option>`).join("");
  area.innerHTML = `
    <div class="card">
      <div class="card-title">
        <span>用户账号管理（口令仅存加盐 SM3 Hash）</span>
        <button id="sys-backup-btn" class="btn btn-success btn-sm">执行数据库安全备份</button>
      </div>
      <div class="toolbar">
        <input id="u-name" placeholder="登录名" />
        <input id="u-real" placeholder="姓名" />
        <select id="u-role">
          <option value="operator">操作员（科员）</option>
          <option value="reviewer">审核员（科长/处长）</option>
          <option value="sysadmin">系统管理员</option>
          <option value="secadmin">安全保密管理员</option>
          <option value="auditadmin">安全审计员</option>
        </select>
        <select id="u-org">${orgOpts}</select>
        <input id="u-pwd" type="password" placeholder="初始口令(>=6位)" />
        <button id="u-add" class="btn btn-primary">创建账号</button>
      </div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>ID</th><th>用户名</th><th>姓名</th><th>角色</th><th>所属单位</th><th>状态</th><th>操作</th></tr></thead>
          <tbody>
            ${usersRes.items.map((u) => `<tr>
              <td>${u.id}</td><td class="mono">${esc(u.username)}</td><td>${esc(u.real_name)}</td>
              <td>${esc(u.role_label)}</td><td>${esc(u.org_name)}</td><td>${badge(u.status)}</td>
              <td class="actions">
                <button class="btn btn-ghost btn-sm" data-toggle="${u.id}" data-st="${u.status}">${u.status === "ACTIVE" ? "停用" : "启用"}</button>
                <button class="btn btn-warning btn-sm" data-reset="${u.id}" data-uname="${esc(u.username)}">重置口令</button>
              </td>
            </tr>`).join("")}
          </tbody>
        </table>
      </div>
    </div>`;

  document.getElementById("sys-backup-btn").onclick = async () => {
    try {
      const b = await api("/api/system/backup", { method: "POST" });
      toast(`备份完成：${b.backup_file}（SM3=${b.sm3.slice(0, 12)}...）`);
    } catch (e) { toast(e.message); }
  };
  document.getElementById("u-add").onclick = async () => {
    try {
      await api("/api/users", {
        method: "POST",
        body: JSON.stringify({
          username: document.getElementById("u-name").value,
          real_name: document.getElementById("u-real").value,
          role: document.getElementById("u-role").value,
          org_id: Number(document.getElementById("u-org").value),
          password: document.getElementById("u-pwd").value,
        }),
      });
      toast("创建用户成功（已保存加盐 SM3 口令杂凑）");
      await renderUsers();
    } catch (e) { toast(e.message); }
  };
  area.querySelectorAll("button[data-toggle]").forEach((b) => {
    b.onclick = async () => {
      const next = b.dataset.st === "ACTIVE" ? "DISABLED" : "ACTIVE";
      try {
        await api(`/api/users/${b.dataset.toggle}`, { method: "PUT", body: JSON.stringify({ status: next }) });
        toast("状态已更新");
        await renderUsers();
      } catch (e) { toast(e.message); }
    };
  });
  area.querySelectorAll("button[data-reset]").forEach((b) => {
    b.onclick = () => {
      openModal(`重置口令：${b.dataset.uname}`, `
        <label><span>新口令（至少 6 位）</span><input id="new-pwd" type="password" /></label>
        <button id="save-pwd" class="btn btn-primary">确认重置</button>
      `);
      document.getElementById("save-pwd").onclick = async () => {
        try {
          await api(`/api/users/${b.dataset.reset}/reset_password`, {
            method: "POST",
            body: JSON.stringify({ new_password: document.getElementById("new-pwd").value }),
          });
          closeModal();
          toast("口令已重置并重新计算加盐 SM3");
        } catch (e) { toast(e.message); }
      };
    };
  });
}

async function renderDicts() {
  const area = document.getElementById("content-area");
  const data = await api("/api/dicts");
  area.innerHTML = `
    <div class="card">
      <h2 class="card-title">数据字典管理（选做项）</h2>
      <div class="toolbar">
        <select id="d-type">
          <option value="doc_type">doc_type（文种）</option>
          <option value="security_level">security_level（密级）</option>
          <option value="urgency">urgency（紧急程度）</option>
        </select>
        <input id="d-key" placeholder="字典键 如 memo" />
        <input id="d-label" placeholder="显示名称 如 纪要" />
        <input id="d-sort" type="number" value="5" style="width:90px" />
        <button id="d-save" class="btn btn-primary">新增/更新</button>
      </div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>ID</th><th>类型</th><th>键</th><th>显示名称</th><th>排序</th><th>操作</th></tr></thead>
          <tbody>
            ${data.items.map((d) => `<tr>
              <td>${d.id}</td><td class="mono">${esc(d.dict_type)}</td><td class="mono">${esc(d.dict_key)}</td>
              <td>${esc(d.dict_label)}</td><td>${d.sort_order}</td>
              <td><button class="btn btn-danger btn-sm" data-del="${d.id}">删除</button></td>
            </tr>`).join("")}
          </tbody>
        </table>
      </div>
    </div>`;

  document.getElementById("d-save").onclick = async () => {
    try {
      await api("/api/dicts", {
        method: "POST",
        body: JSON.stringify({
          dict_type: document.getElementById("d-type").value,
          dict_key: document.getElementById("d-key").value,
          dict_label: document.getElementById("d-label").value,
          sort_order: Number(document.getElementById("d-sort").value),
        }),
      });
      toast("数据字典已更新");
      await renderDicts();
    } catch (e) { toast(e.message); }
  };
  area.querySelectorAll("button[data-del]").forEach((b) => {
    b.onclick = async () => {
      await api(`/api/dicts/${b.dataset.del}`, { method: "DELETE" });
      toast("已删除字典项");
      await renderDicts();
    };
  });
}

// ------------------------------------------------------------------
// 4. SecAdmin: Permissions & Key Lifecycle
// ------------------------------------------------------------------
async function renderPerms() {
  const area = document.getElementById("content-area");
  const data = await api("/api/permissions");
  area.innerHTML = `
    <div class="card">
      <h2 class="card-title">角色权限矩阵设置（安全保密管理员专用）</h2>
      <p style="color:var(--muted);margin-top:0">贯彻“三员分立”原则：系统管理员、安全保密管理员、安全审计员职责相互分离制约。</p>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>权限项</th>
              ${data.roles.map((r) => `<th>${esc(r.label)}</th>`).join("")}
            </tr>
          </thead>
          <tbody>
            ${data.permissions.map((p) => `<tr>
              <td><b>${esc(p.name)}</b> <span class="mono">(${esc(p.code)})</span></td>
              ${data.roles.map((r) => {
                const checked = data.matrix[r.role]?.[p.code] ? "checked" : "";
                return `<td><input type="checkbox" data-role="${r.role}" data-perm="${p.code}" ${checked} style="width:16px;height:16px;" /></td>`;
              }).join("")}
            </tr>`).join("")}
            <tr>
              <td><b>保存各角色配置</b></td>
              ${data.roles.map((r) => `<td><button class="btn btn-primary btn-sm" data-save-role="${r.role}">保存</button></td>`).join("")}
            </tr>
          </tbody>
        </table>
      </div>
    </div>`;

  area.querySelectorAll("button[data-save-role]").forEach((btn) => {
    btn.onclick = async () => {
      const role = btn.dataset.saveRole;
      const perms = Array.from(area.querySelectorAll(`input[data-role="${role}"]:checked`)).map((el) => el.dataset.perm);
      try {
        await api(`/api/permissions/${role}`, { method: "PUT", body: JSON.stringify({ permissions: perms }) });
        toast(`已保存角色 ${role} 的权限设置`);
      } catch (e) { toast(e.message); }
    };
  });
}

async function renderKeys() {
  const area = document.getElementById("content-area");
  const [keysRes, logsRes, usersRes] = await Promise.all([api("/api/keys"), api("/api/keys/logs"), api("/api/users")]);
  const userOpts = usersRes.items
    .filter((u) => ["operator", "reviewer"].includes(u.role))
    .map((u) => `<option value="${u.id}">${esc(u.real_name)} (${esc(u.username)})</option>`)
    .join("");

  area.innerHTML = `
    <div class="card">
      <h2 class="card-title">密钥全生命周期管理（所有私钥/对称密钥均经 KEK+SM4+HMAC-SM3 加密存储，绝不明文落库）</h2>
      <div class="toolbar">
        <select id="k-user">${userOpts}</select>
        <input id="k-remark" placeholder="签发/轮换备注（可选）" />
        <button id="k-gen-sm2" class="btn btn-primary">生成/轮换用户 SM2 密钥对</button>
        <button id="k-rot-sm4" class="btn btn-warning">轮换系统 SM4 存储工作密钥</button>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>密钥标识</th><th>归属用户</th><th>类型/算法</th><th>版本</th><th>状态</th><th>保护方式</th><th>使用次数</th><th>创建时间</th><th>操作</th></tr>
          </thead>
          <tbody>
            ${keysRes.items.map((k) => {
              const btns = [];
              if (k.public_key_pem) btns.push(`<button class="btn btn-ghost btn-sm" data-exp="${k.key_uid}">导出公钥</button>`);
              if (k.status === "ACTIVE" || k.status === "ROTATED") btns.push(`<button class="btn btn-warning btn-sm" data-rev="${k.key_uid}">吊销</button>`);
              if (k.status === "REVOKED" || k.status === "ROTATED") btns.push(`<button class="btn btn-danger btn-sm" data-des="${k.key_uid}">销毁</button>`);
              return `<tr>
                <td class="mono">${esc(k.key_uid)}</td>
                <td>${k.owner_username ? esc(`${k.owner_name} (${k.owner_username})`) : "系统全局"}</td>
                <td>${esc(k.algorithm)}</td>
                <td>V${k.version}</td>
                <td>${badge(k.status)}</td>
                <td>${esc(k.secret_protection)}</td>
                <td>${k.usage_count}</td>
                <td>${esc(k.created_at)}</td>
                <td><div class="actions">${btns.join("")}</div></td>
              </tr>`;
            }).join("")}
          </tbody>
        </table>
      </div>
    </div>

    <div class="card">
      <h2 class="card-title">密钥生命周期操作流水（生成 · 分发 · 使用 · 轮换 · 吊销 · 销毁）</h2>
      <div class="table-wrap">
        <table>
          <thead><tr><th>时间</th><th>密钥标识</th><th>生命周期阶段</th><th>操作员</th><th>详情</th></tr></thead>
          <tbody>
            ${logsRes.items.map((l) => `<tr>
              <td>${esc(l.created_at)}</td><td class="mono">${esc(l.key_uid)}</td>
              <td><span class="badge b-blue">${esc(l.action)}</span></td>
              <td>${esc(l.actor)}</td><td>${esc(l.detail)}</td>
            </tr>`).join("")}
          </tbody>
        </table>
      </div>
    </div>`;

  document.getElementById("k-gen-sm2").onclick = async () => {
    try {
      const res = await api("/api/keys/sm2", {
        method: "POST",
        body: JSON.stringify({ user_id: Number(document.getElementById("k-user").value), remark: document.getElementById("k-remark").value }),
      });
      toast(`已签发 ${res.key_uid}`);
      await renderKeys();
    } catch (e) { toast(e.message); }
  };
  document.getElementById("k-rot-sm4").onclick = async () => {
    try {
      const res = await api("/api/keys/sm4/rotate", { method: "POST", body: JSON.stringify({ remark: document.getElementById("k-remark").value }) });
      toast(`SM4 存储密钥已轮换为 ${res.key_uid}`);
      await renderKeys();
    } catch (e) { toast(e.message); }
  };
  area.querySelectorAll("button[data-exp]").forEach((b) => {
    b.onclick = async () => {
      const res = await api(`/api/keys/${b.dataset.exp}/export_public`);
      openModal(`导出公钥：${res.key_uid}`, `<pre class="doc-paper mono">${esc(res.public_key_pem)}</pre>`);
    };
  });
  area.querySelectorAll("button[data-rev]").forEach((b) => {
    b.onclick = async () => {
      await api(`/api/keys/${b.dataset.rev}/revoke`, { method: "POST", body: JSON.stringify({ reason: "管理员手动吊销" }) });
      toast(`密钥 ${b.dataset.rev} 已吊销`);
      await renderKeys();
    };
  });
  area.querySelectorAll("button[data-des]").forEach((b) => {
    b.onclick = async () => {
      await api(`/api/keys/${b.dataset.des}/destroy`, { method: "POST" });
      toast(`密钥 ${b.dataset.des} 已安全销毁`);
      await renderKeys();
    };
  });
}

// ------------------------------------------------------------------
// 5. AuditAdmin: Logs & SM3 Chain Integrity Verification
// ------------------------------------------------------------------
async function renderAudit() {
  const area = document.getElementById("content-area");
  area.innerHTML = `
    <div class="card">
      <div class="card-title">
        <span>安全审计日志（安全审计员专用）</span>
        <button id="au-verify" class="btn btn-success btn-sm">校验 SM3 日志链防篡改完整性</button>
      </div>
      <div id="au-verify-box" class="hidden"></div>
      <div class="toolbar">
        <input id="au-actor" placeholder="操作用户名..." />
        <select id="au-result">
          <option value="">全部结果</option>
          <option value="SUCCESS">成功</option>
          <option value="DENIED">越权拦截</option>
          <option value="FAIL">失败</option>
        </select>
        <input id="au-kw" placeholder="关键字..." />
        <button id="au-search" class="btn btn-primary">查询日志</button>
      </div>
      <div id="au-list">加载中...</div>
    </div>`;

  const loadLogs = async () => {
    const q = new URLSearchParams({
      actor: document.getElementById("au-actor").value,
      result: document.getElementById("au-result").value,
      keyword: document.getElementById("au-kw").value,
    }).toString();
    const res = await api(`/api/audit/logs?${q}`);
    document.getElementById("au-list").innerHTML = `
      <div class="table-wrap">
        <table>
          <thead><tr><th>序号</th><th>时间</th><th>操作者</th><th>角色</th><th>动作</th><th>目标</th><th>结果</th><th>详情</th><th>日志 SM3 链哈希</th></tr></thead>
          <tbody>
            ${res.items.map((r) => `<tr>
              <td>#${r.seq}</td><td>${esc(r.timestamp)}</td><td class="mono">${esc(r.actor_username)}</td>
              <td>${esc(r.actor_role)}</td><td class="mono">${esc(r.action)}</td>
              <td class="mono">${esc(r.target_type)}:${esc(r.target_id)}</td>
              <td>${badge(r.result)}</td><td>${esc(r.detail)}</td>
              <td class="mono">${esc(r.entry_hash.slice(0, 14))}...</td>
            </tr>`).join("")}
          </tbody>
        </table>
      </div>`;
  };

  document.getElementById("au-search").onclick = loadLogs;
  document.getElementById("au-verify").onclick = async () => {
    const res = await api("/api/audit/verify");
    const box = document.getElementById("au-verify-box");
    box.className = `alert ${res.intact ? "alert-success" : "alert-error"}`;
    box.style.marginBottom = "12px";
    box.textContent = res.intact
      ? `完整性校验通过！共 ${res.total_entries} 条审计日志，SM3 哈希链未发现篡改（最新哈希：${res.latest_hash}）`
      : `警告：发现审计日志链异常！篡改序号：${res.tampered_seqs.join(", ")}`;
  };
  await loadLogs();
}

// ------------------------------------------------------------------
// Global Events
// ------------------------------------------------------------------
document.querySelectorAll(".chip[data-u]").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.getElementById("login-username").value = btn.dataset.u;
    document.getElementById("login-password").value = btn.dataset.p;
  });
});

document.getElementById("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const errEl = document.getElementById("login-error");
  errEl.classList.add("hidden");
  try {
    const res = await api("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({
        username: document.getElementById("login-username").value,
        password: document.getElementById("login-password").value,
      }),
    });
    state.token = res.token;
    state.user = res.user;
    localStorage.setItem("edoc_token", res.token);
    await enterWorkspace();
  } catch (err) {
    errEl.textContent = err.message;
    errEl.classList.remove("hidden");
  }
});

document.getElementById("launchpad-btn").addEventListener("click", () => {
  const panel = document.getElementById("launchpad-panel");
  const btn = document.getElementById("launchpad-btn");
  const isHidden = panel.classList.toggle("hidden");
  btn.classList.toggle("active", !isHidden);
});

document.getElementById("launchpad-close").addEventListener("click", () => {
  document.getElementById("launchpad-panel").classList.add("hidden");
  document.getElementById("launchpad-btn").classList.remove("active");
});

document.getElementById("header-home-btn").addEventListener("click", () => switchTab("home"));

document.getElementById("logout-btn").addEventListener("click", async () => {
  try { await api("/api/auth/logout", { method: "POST" }); } catch {}
  resetToLogin();
});

document.getElementById("modal-close").addEventListener("click", closeModal);
document.getElementById("modal-backdrop").addEventListener("click", (e) => {
  if (e.target.id === "modal-backdrop") closeModal();
});

initApp();
