/* ShopAssist 前端：原生 JS，无框架。
   五个页签：首页 / 订单 / 售后 / 客服 / 管理
   数据全部走 /api/* 接口。 */

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

const state = {
  tab: "home",
  orders: [],
  tickets: [],
  currentOrder: null,
  currentTicket: null,
  sessionId: null,
  chatBusy: false,
  token: localStorage.getItem("sa_token") || "",
  user: null,
};

/* ---------------- 通用 ---------------- */
async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json" };
  if (state.token) headers["Authorization"] = "Bearer " + state.token;
  const res = await fetch(path, { headers, ...options });
  if (res.status === 401) {
    showLogin();
    throw new Error("请先登录");
  }
  if (!res.ok) {
    let msg = res.statusText;
    try { msg = (await res.json()).detail || msg; } catch (e) {}
    throw new Error(msg);
  }
  return res.json();
}

let toastTimer = null;
function toast(msg) {
  const el = $("#toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 2200);
}

function esc(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

/* ---------------- 登录 ---------------- */
function showLogin() {
  state.token = "";
  state.user = null;
  localStorage.removeItem("sa_token");
  $("#loginMask").classList.add("show");
}

async function doLogin() {
  const username = $("#loginUser").value.trim();
  const password = $("#loginPass").value;
  if (!username || !password) return toast("请输入账号和密码");
  try {
    const res = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "登录失败");
    state.token = data.token;
    state.user = data.user;
    localStorage.setItem("sa_token", data.token);
    applyUser();
    $("#loginMask").classList.remove("show");
    switchTab("home");
    toast(`欢迎，${data.user.name}`);
  } catch (e) {
    toast("登录失败：" + e.message);
  }
}

function logout() {
  showLogin();
  toast("已退出登录");
}

function applyUser() {
  const u = state.user;
  if (!u) return;
  $("#userName").textContent = u.name;
  $("#userLevel").textContent = u.role === "admin" ? "管理员" : (u.role === "agent" ? "客服" : u.level);
  $("#avatar").textContent = u.name.slice(0, 1);
  const isStaff = u.role === "admin" || u.role === "agent";
  const menuAdmin = $("#menuAdmin");
  if (menuAdmin) menuAdmin.style.display = isStaff ? "" : "none";
  const pName = $("#profileName"), pMeta = $("#profileMeta"), pAvatar = $("#profileAvatar");
  if (pName) pName.textContent = u.name;
  if (pMeta) pMeta.textContent = `${u.role === "admin" ? "管理员" : u.role === "agent" ? "客服" : u.level} · @${u.username}`;
  if (pAvatar) pAvatar.textContent = u.name.slice(0, 1);
}

async function bootstrap() {
  $("#loginBtn").addEventListener("click", doLogin);
  $("#loginPass").addEventListener("keydown", e => { if (e.key === "Enter") doLogin(); });
  $("#logoutBtn").addEventListener("click", logout);

  // 支持深链：?token=<jwt>&tab=orders（便于截图/直达，生产可去掉 token）
  const params = new URLSearchParams(location.search);
  const urlToken = params.get("token");
  const urlTab = params.get("tab");
  if (urlToken) {
    state.token = urlToken;
    localStorage.setItem("sa_token", urlToken);
    params.delete("token");
    const qs = params.toString();
    history.replaceState(null, "", location.pathname + (qs ? "?" + qs : ""));
  }

  if (!state.token) return showLogin();
  try {
    const me = await api("/api/auth/me");
    state.user = me;
    applyUser();
    const allowed = ["home", "discover", "orders", "tickets", "chat", "admin", "profile"];
    switchTab(urlTab && allowed.includes(urlTab) ? urlTab : "home");
    const openId = params.get("open");
    if (openId) setTimeout(() => openRestaurant(openId), 900);
  } catch (e) {
    showLogin();
  }
}

/* ---------------- 页签 ---------------- */
function switchTab(name) {
  if (name === "admin" && state.user && !["admin", "agent"].includes(state.user.role)) {
    toast("仅客服/管理员可访问");
    return;
  }
  state.tab = name;
  $$(".page").forEach(p => p.classList.remove("active"));
  $$(".nav-item").forEach(n => n.classList.toggle("active", n.dataset.tab === name));
  const page = $(`#page-${name}`);
  if (page) page.classList.add("active");
  if (name === "home") loadHome();
  if (name === "discover") loadDiscover();
  if (name === "orders") loadOrders();
  if (name === "tickets") loadTickets();
  if (name === "admin") loadAdmin();
  if (name === "profile") loadProfile();
  if (name === "chat") setTimeout(() => $("#chatInput").focus(), 50);
}

/* ---------------- 首页 ---------------- */
async function loadHome() {
  try {
    const data = await api("/api/home");
    if (data.user) {
      $("#userName").textContent = data.user.name;
      $("#userLevel").textContent = data.user.level;
      $("#avatar").textContent = data.user.name.slice(0, 1);
    }

    $("#banners").innerHTML = data.banners.map(b => `
      <div class="banner" style="background:linear-gradient(135deg, ${b.color}, ${b.color}cc)">
        <b>${esc(b.title)}</b><span>${esc(b.desc)}</span>
      </div>`).join("");

    $("#quickEntries").innerHTML = data.quick_entries.map(q => `
      <div class="quick" onclick="askQuick('${esc(q.name)}')">
        <div class="icon">${q.icon}</div><div class="name">${esc(q.name)}</div>
      </div>`).join("");

    $("#hotQuestions").innerHTML = data.hot_questions.map(q => `
      <span class="chip" onclick="askQuick('${esc(q.question)}')">${esc(q.question)}</span>`).join("");

    loadInsights();
    loadHomeRecommend();

    const pending = data.stats.tickets_pending || 0;
    $("#todoTitle").textContent = pending ? `${pending} 个售后处理中` : "暂无待处理售后";
    $("#todoDesc").textContent = pending ? "点击查看进度，或联系客服催办" : "有问题随时找 AI 客服";
    $("#todoCount").textContent = pending ? `${pending} 单` : "";
  } catch (e) {
    toast("首页加载失败：" + e.message);
  }
}

async function loadHomeRecommend() {
  const host = $("#homeRecommend");
  if (!host) return;
  try {
    const d = await api("/api/recommend?prefer=" + encodeURIComponent("停车方便,口感") + "&top=3");
    host.innerHTML = (d.items || []).map(r => `
      <div class="rec-card" onclick="openRestaurant('${r.id}')">
        <div class="rec-cover">${r.cover ? `<img src="${r.cover}" alt="" loading="lazy" />` : "店"}</div>
        <div class="rec-body">
          <div class="rec-name">${esc(r.name)}</div>
          <div class="rec-meta">${esc(r.cuisine)} · 人均 ¥${r.avg_price}</div>
          <div class="rec-score">${r.rating.toFixed(1)} 分</div>
        </div>
      </div>`).join("");
  } catch (e) {
    host.innerHTML = "";
  }
}

async function loadInsights() {
  try {
    const d = await api("/api/review-insights");
    state.insights = d;
    const overall = Math.round((d.overall.positive_rate || 0) * 100);
    $("#insightMeta").textContent = `${d.meta.sample} 条样本 · 整体正向率 ${overall}%`;

    const top = (d.top_negative || []).slice(0, 3);
    $("#insightBox").innerHTML = `
      <div class="insight-top">
        <b>用户最不满意的 3 个方面</b>
        <span style="font-size:12px;color:var(--blue);cursor:pointer" onclick="openInsight()">查看全部 20 项 ›</span>
      </div>
      ${top.map(a => `
        <div class="insight-row">
          <span class="insight-name">${esc(a.name_cn)}</span>
          <div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, a.negative_rate * 100)}%"></div></div>
          <span class="insight-val">${(a.negative_rate * 100).toFixed(0)}% 负向</span>
        </div>`).join("")}
      <div style="font-size:11px;color:#9ca3af;margin-top:8px">
        ${esc(d.meta.model)} · 样本 ${d.meta.sample} 条 · 生成于 ${esc(d.meta.created_at)}
      </div>`;
  } catch (e) {
    $("#insightBox").innerHTML =
      `<div class="empty" style="padding:16px 0">评价洞察未生成：运行 tools/build_review_insights.py 后刷新</div>`;
  }
}

function openInsight() {
  const d = state.insights;
  if (!d) return;
  $("#insightHint").textContent =
    `${d.meta.source} · 样本 ${d.meta.sample} 条 · ${d.meta.model}`;
  const rows = [...(d.aspects || [])].sort((a, b) => b.negative_rate - a.negative_rate);
  $("#insightList").innerHTML = rows.map(a => `
    <div class="insight-row">
      <span class="insight-name">${esc(a.name_cn)}</span>
      <div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, a.negative_rate * 100)}%"></div></div>
      <span class="insight-val">${(a.negative_rate * 100).toFixed(0)}% / ${a.mentioned}提及</span>
    </div>`).join("");
  $("#insightModal").classList.add("show");
}

function closeInsight() {
  $("#insightModal").classList.remove("show");
}

function askQuick(text) {
  switchTab("chat");
  $("#chatInput").value = text;
  sendChat();
}

/* ---------------- 订单 ---------------- */
async function loadOrders(status = "全部") {
  try {
    state.orders = await api(`/api/orders?status=${encodeURIComponent(status)}`);
    renderOrders();
  } catch (e) {
    toast("订单加载失败：" + e.message);
  }
}

function renderOrders() {
  const box = $("#orderList");
  if (!state.orders.length) {
    box.innerHTML = `<div class="empty">该状态下暂无订单</div>`;
    return;
  }
  box.innerHTML = state.orders.map(o => `
    <div class="order-card">
      <div class="order-head">
        <span class="shop">${esc(o.shop_name)}</span>
        <span class="status s-${o.status}">${esc(o.status)}</span>
      </div>
      <div class="order-body">
        <div class="thumb">${o.image ? `<img src="${o.image}" alt="" loading="lazy" />` : "品"}</div>
        <div class="order-info">
          <div class="item-name">${esc(o.item_name)}</div>
          <div class="item-spec">${esc(o.spec)} × ${o.quantity}</div>
          <div class="order-meta">
            <span>${esc(o.created_at)}</span>
            <span class="amount">¥${o.amount.toFixed(2)}</span>
          </div>
        </div>
      </div>
      ${o.logistics_no ? `<div class="order-meta" style="margin-top:8px">
          <span>${esc(o.carrier)} · ${esc(o.logistics_no)}</span>
          <span style="color:var(--green)">${o.latest_event ? esc(o.latest_event.status) : "已发货"}</span></div>
        ${o.latest_event ? `<div class="rest-why" style="margin-top:4px">${esc(o.latest_event.desc)}</div>` : ""}` : ""}
      <div class="order-actions">
        ${o.logistics_no ? `<button class="btn small" onclick="openTracking('${o.order_no}')">查看物流</button>` : ""}
        ${o.status !== "已退款" ? `<button class="btn small" onclick="openTicketModal('${o.order_no}')">申请售后</button>` : ""}
        <button class="btn small primary" onclick="askQuick('订单 ${o.order_no} 的物流到哪了')">问客服</button>
      </div>
    </div>`).join("");
}

async function openTracking(orderNo) {
  try {
    const t = await api(`/api/orders/${orderNo}/tracking`);
    $("#trackingTitle").textContent = `物流轨迹 · ${t.carrier}`;
    $("#trackingHint").textContent = `${t.order_no} · 运单号 ${t.logistics_no || "-"} · 来源 ${t.provider}`;
    const list = t.events || [];
    $("#trackingTimeline").innerHTML = list.map((e, i) => `
      <div class="tl-item done">
        <span class="tl-dot"></span>
        <div class="tl-status">${esc(e.status)}</div>
        <div class="tl-note">${esc(e.desc)}</div>
        <div class="tl-time">${esc(e.time)}</div>
      </div>`).join("");
    $("#trackingModal").classList.add("show");
  } catch (e) {
    toast("物流查询失败：" + e.message);
  }
}

function closeTracking() {
  $("#trackingModal").classList.remove("show");
}

$$("#orderFilters .filter").forEach(f => {  f.addEventListener("click", () => {
    $$("#orderFilters .filter").forEach(x => x.classList.remove("active"));
    f.classList.add("active");
    loadOrders(f.dataset.status);
  });
});

/* ---------------- 申请售后 ---------------- */
function openTicketModal(orderNo) {
  state.currentOrder = orderNo;
  $("#ticketOrderHint").textContent = `订单号：${orderNo}`;
  $("#ticketDesc").value = "";
  $("#ticketModal").classList.add("show");
}

function closeModal() {
  $("#ticketModal").classList.remove("show");
}

async function submitTicket() {
  const type = $("#ticketType").value;
  const description = $("#ticketDesc").value.trim();
  if (!description) return toast("请填写问题描述");
  try {
    const data = await api("/api/tickets", {
      method: "POST",
      body: JSON.stringify({
        order_no: state.currentOrder,
        type,
        reason: description.slice(0, 40),
        description,
      }),
    });
    closeModal();
    const auto = data.auto;
    if (auto && auto.handled) {
      toast(`已受理并自动处理：${auto.reason}`);
    } else {
      toast(`提交成功，工单 ${data.ticket_no}，已转人工审核`);
    }
    switchTab("tickets");
  } catch (e) {
    toast("提交失败：" + e.message);
  }
}

/* ---------------- 售后工单 ---------------- */
async function loadTickets(status = "全部") {
  try {
    state.tickets = await api(`/api/tickets?status=${encodeURIComponent(status)}`);
    renderTickets();
  } catch (e) {
    toast("工单加载失败：" + e.message);
  }
}

function renderTickets() {
  const box = $("#ticketList");
  if (!state.tickets.length) {
    box.innerHTML = `<div class="empty">暂无售后工单</div>`;
    return;
  }
  box.innerHTML = state.tickets.map(t => `
    <div class="ticket-card" onclick="openTicketDetail('${t.ticket_no}')">
      <div class="ticket-head">
        <span class="ticket-no">${esc(t.ticket_no)}</span>
        <span>
          ${t.auto_handled ? `<span class="badge b-已完成" style="margin-right:6px">AI 自动</span>` : ""}
          <span class="badge b-${t.status}">${esc(t.status)}</span>
        </span>
      </div>
      <div class="ticket-title">${esc(t.type)} · ${esc(t.reason)}</div>
      <div class="ticket-desc">${esc(t.description)}</div>
      <div class="order-meta" style="margin-top:10px">
        <span>${esc(t.created_at)} · 处理人 ${esc(t.assignee)}</span>
        <span>¥${t.amount.toFixed(2)}</span>
      </div>
    </div>`).join("");
}

$$("#ticketFilters .filter").forEach(f => {
  f.addEventListener("click", () => {
    $$("#ticketFilters .filter").forEach(x => x.classList.remove("active"));
    f.classList.add("active");
    loadTickets(f.dataset.status);
  });
});

async function openTicketDetail(ticketNo) {
  try {
    const t = await api(`/api/tickets/${ticketNo}`);
    state.currentTicket = t;
    $("#detailTitle").textContent = `${t.type} · ${t.status}`;
    $("#detailHint").textContent = `订单 ${t.order ? t.order.order_no : "-"} · ${t.created_at}`;
    $("#detailTimeline").innerHTML = (t.events || []).map((e, i, arr) => `
      <div class="tl-item ${i === arr.length - 1 ? "done" : "done"}">
        <span class="tl-dot"></span>
        <div class="tl-status">${esc(e.status)}</div>
        <div class="tl-note">${esc(e.note)}</div>
        <div class="tl-time">${esc(e.created_at)} · ${esc(e.operator)}</div>
      </div>`).join("");
    const btn = $("#detailActionBtn");
    if (t.actions && t.actions.length) {
      btn.style.display = "";
      btn.dataset.action = t.actions[0];
      btn.textContent = actionLabel(t.actions[0]);
    } else {
      btn.style.display = "none";
    }
    $("#detailModal").classList.add("show");
  } catch (e) {
    toast("工单加载失败：" + e.message);
  }
}

function actionLabel(action) {
  return {
    approve: "审核通过", reject: "驳回", cancel: "取消申请",
    ship_back: "通知寄回", refund: "直接退款", received: "确认收货",
    refunded: "完成退款",
  }[action] || action;
}

function closeDetail() {
  $("#detailModal").classList.remove("show");
}

async function doTicketAction() {
  const btn = $("#detailActionBtn");
  const action = btn.dataset.action;
  if (!action) return;
  try {
    await api(`/api/tickets/${state.currentTicket.ticket_no}/action`, {
      method: "POST",
      body: JSON.stringify({ action, operator: "客服" }),
    });
    closeDetail();
    toast("操作成功");
    loadTickets();
    loadHome();
  } catch (e) {
    toast("操作失败：" + e.message);
  }
}

/* ---------------- 客服对话 ---------------- */
function addMsg(text, cls) {
  const wrap = document.createElement("div");
  wrap.className = "msg " + cls;
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.textContent = text;
  wrap.appendChild(bubble);
  $("#chatList").appendChild(wrap);
  $("#chatList").scrollTop = $("#chatList").scrollHeight;
  return bubble;
}

async function sendChat() {
  if (state.chatBusy) return;
  const input = $("#chatInput");
  const q = input.value.trim();
  if (!q) return;
  input.value = "";
  state.chatBusy = true;
  $("#sendBtn").disabled = true;

  addMsg(q, "user");
  const bubble = addMsg("正在检索…", "bot");
  bubble.classList.add("typing");
  let text = "";
  let routeBadge = null;

  try {
    const resp = await fetch("/api/chat", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: "Bearer " + state.token,
      },
      body: JSON.stringify({
        query: q,
        session_id: state.sessionId,
        restaurant_id: state.lastRestaurant || null,
      }),
    });
    if (resp.status === 401) { showLogin(); return; }
    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      const parts = buf.split("\n\n");
      buf = parts.pop();
      for (const part of parts) {
        const raw = part.replace(/^data:\s*/, "").trim();
        if (!raw) continue;
        let ev;
        try { ev = JSON.parse(raw); } catch (e) { continue; }
        if (ev.type === "token") {
          if (bubble.classList.contains("typing")) {
            bubble.classList.remove("typing");
            text = "";
          }
          text += ev.content;
          bubble.textContent = text;
          if (routeBadge) bubble.appendChild(routeBadge);
        } else if (ev.type === "meta" && ev.route) {
          const label = { policy: "政策问答", life: "生活推荐", order: "订单查询", greeting: "闲聊" }[ev.route] || "";
          if (label && !routeBadge) {
            routeBadge = document.createElement("span");
            routeBadge.className = "route-badge";
            routeBadge.textContent = label;
            bubble.appendChild(routeBadge);
          }
        } else if (ev.type === "sources" && ev.sources && ev.sources.length) {
          const box = document.createElement("div");
          box.className = "sources";
          box.innerHTML = ev.sources
            .map(s => `<span>${esc(s.title || s.source || "")}</span>`).join("");
          bubble.parentElement.appendChild(box);
        } else if (ev.type === "session") {
          state.sessionId = ev.session_id;
        } else if (ev.type === "error") {
          bubble.textContent = "出错了：" + ev.message;
        }
      }
      $("#chatList").scrollTop = $("#chatList").scrollHeight;
    }
  } catch (e) {
    bubble.textContent = "请求失败：" + e.message;
  } finally {
    state.chatBusy = false;
    $("#sendBtn").disabled = false;
    input.focus();
  }
}

$("#sendBtn").addEventListener("click", sendChat);
$("#chatInput").addEventListener("keydown", e => { if (e.key === "Enter") sendChat(); });
$$(".quick-chips .chip").forEach(c => c.addEventListener("click", () => {
  $("#chatInput").value = c.dataset.q;
  sendChat();
}));

/* ---------------- 管理 ---------------- */
async function loadAdmin() {
  try {
    const [m, docs, tickets, health, refunds, trend, alertsData, convs, ab] = await Promise.all([
      api("/api/metrics"), api("/api/kb/docs"), api("/api/tickets"),
      api("/api/health/deep"), api("/api/refunds"),
      api("/api/metrics/trend"), api("/api/alerts"), api("/api/conversations"),
      api("/api/metrics/ab"),
    ]);

    $("#metricGrid").innerHTML = [
      ["今日会话", m.conversations_today],
      ["累计会话", m.conversations_total],
      ["处理中工单", m.tickets_pending],
      ["平均响应", m.avg_latency_ms + "ms"],
    ].map(([k, v]) => `<div class="metric"><div class="k">${k}</div><div class="v">${v}</div></div>`).join("");

    $("#kbSummary").textContent = `${docs.length} 篇文档`;
    const isAdmin = state.user && state.user.role === "admin";
    $("#kbTable tbody").innerHTML = docs.map(d => `
      <tr>
        <td>${esc(d.source)}</td>
        <td>${esc(d.title)}</td>
        <td>${d.chunks}</td>
        <td>v${d.version || 1}</td>
        <td><span class="badge b-已完成">${esc(d.status)}</span></td>
        <td>${esc(d.updated_at)}</td>
        <td>${isAdmin ? `
          <button class="btn small" onclick="rollbackDoc('${esc(d.source)}')">回滚</button>
          <button class="btn small" onclick="deleteDoc('${esc(d.source)}')">删除</button>` : "-"}</td>
      </tr>`).join("");

    const pending = tickets.filter(t => ["待审核", "处理中", "待寄回", "退款中"].includes(t.status));
    $("#adminTicketTable tbody").innerHTML = pending.length ? pending.map(t => `
      <tr>
        <td>${esc(t.ticket_no)}</td>
        <td>${esc(t.type)}</td>
        <td><span class="badge b-${t.status}">${esc(t.status)}</span></td>
        <td>${esc(t.order ? t.order.order_no : "-")}</td>
        <td>
          <button class="btn small primary" onclick="adminAction('${t.ticket_no}','approve')">通过</button>
          <button class="btn small" onclick="adminAction('${t.ticket_no}','reject')">驳回</button>
        </td>
      </tr>`).join("") : `<tr><td colspan="5" class="empty">没有待处理工单</td></tr>`;

    $("#healthSummary").textContent = health.status === "ok" ? "全部正常" : "存在异常";
    $("#healthGrid").innerHTML = health.checks.map(c => `
      <div class="metric">
        <div class="k">${c.ok ? "正常" : "异常"} ${esc(c.name)}</div>
        <div class="v" style="font-size:12px;font-weight:500;color:var(--sub);line-height:1.5">${esc(c.detail)}</div>
      </div>`).join("");

    $("#refundTable tbody").innerHTML = refunds.length ? refunds.map(r => `
      <tr>
        <td>${esc(r.order_no)}</td>
        <td>¥${r.amount.toFixed(2)}</td>
        <td>${esc(r.channel)}</td>
        <td style="font-size:11px">${esc(r.transaction_id)}</td>
        <td><span class="badge ${r.status === "success" ? "b-已完成" : "b-已驳回"}">${esc(r.status)}</span></td>
        <td>${esc(r.created_at)}</td>
      </tr>`).join("") : `<tr><td colspan="6" class="empty">暂无退款流水（完成一笔退款后会出现在这里）</td></tr>`;

    renderTrend(trend);
    renderAlerts(alertsData);
    renderConversations(convs);
    renderAB(ab);
  } catch (e) {
    toast("管理页加载失败：" + e.message);
  }
}

async function adminAction(ticketNo, action) {
  try {
    await api(`/api/tickets/${ticketNo}/action`, {
      method: "POST",
      body: JSON.stringify({ action, operator: "客服" }),
    });
    toast("操作成功");
    loadAdmin();
  } catch (e) {
    toast("操作失败：" + e.message);
  }
}

$("#rebuildBtn").addEventListener("click", async () => {
  try {
    const r = await api("/api/kb/rebuild", { method: "POST" });
    toast(r.message || "已开始重建");
  } catch (e) {
    toast("重建失败：" + e.message);
  }
});

$("#uploadBtn").addEventListener("click", uploadDoc);

async function uploadDoc() {
  const f = $("#kbFile").files[0];
  if (!f) return toast("请先选择一个文件（md/txt/pdf/docx）");
  const fd = new FormData();
  fd.append("file", f);
  try {
    const res = await fetch("/api/kb/upload", {
      method: "POST",
      headers: { Authorization: "Bearer " + state.token },
      body: fd,
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "上传失败");
    toast(`已上传：${data.source}，切块 ${data.chunks} 个，后台重建中`);
    $("#kbFile").value = "";
    loadAdmin();
  } catch (e) {
    toast("上传失败：" + e.message);
  }
}

async function deleteDoc(source) {
  if (!confirm(`确定删除 ${source}？删除后会重建索引。`)) return;
  try {
    await api("/api/kb/docs/" + encodeURIComponent(source), { method: "DELETE" });
    toast("已删除");
    loadAdmin();
  } catch (e) {
    toast("删除失败：" + e.message);
  }
}

function renderTrend(t) {
  const max = Math.max(1, ...t.series.map(s => Math.max(s.conversations, s.tickets)));
  $("#trendSummary").textContent = `${t.series.length} 天`;
  $("#trendChart").innerHTML = t.series.map(s => {
    const h1 = Math.max(3, Math.round(s.conversations / max * 88));
    const h2 = Math.max(3, Math.round(s.tickets / max * 88));
    return `
      <div class="col">
        <div class="bars">
          <div class="bar conv" style="height:${h1}px" title="会话 ${s.conversations}"></div>
          <div class="bar tk" style="height:${h2}px" title="工单 ${s.tickets}"></div>
        </div>
        <div class="x">${esc(s.date)}</div>
      </div>`;
  }).join("") || `<div class="empty">暂无数据</div>`;

  const dist = [];
  Object.entries(t.route_dist || {}).forEach(([k, v]) => dist.push(`<span class="chip">路由 · ${esc(k)} ${v}</span>`));
  Object.entries(t.ticket_dist || {}).forEach(([k, v]) => dist.push(`<span class="chip">工单 · ${esc(k)} ${v}</span>`));
  $("#distBox").innerHTML = dist.join("") || `<span class="chip">暂无分布数据</span>`;
}

function renderAlerts(a) {
  $("#alertSummary").textContent = a.alerts.length ? `${a.alerts.length} 条` : "正常";
  $("#alertBox").innerHTML = a.alerts.length ? a.alerts.map(x => `
    <div class="alert-item ${x.level}">
      <span class="dot2"></span>
      <div>
        <div class="t">${esc(x.title)}</div>
        <div class="d">${esc(x.detail)}</div>
      </div>
    </div>`).join("") : `<div class="ok-box">当前没有告警，系统运行正常</div>`;
}

function renderConversations(list) {
  const rows = list.filter(c => c.quality !== "ok" || !c.reviewed).slice(0, 10);
  $("#convTable tbody").innerHTML = rows.length ? rows.map(c => `
    <tr>
      <td>${esc(c.question).slice(0, 28)}</td>
      <td>${esc(c.route)}</td>
      <td><span class="badge ${c.quality === "bad" ? "b-已驳回" : "b-待审核"}">${esc(c.quality)}</span></td>
      <td>${c.latency_ms}ms</td>
      <td>${esc(c.created_at)}</td>
      <td><button class="btn small" onclick="reviewConv(${c.id})">${c.reviewed ? "已处理" : "标记已处理"}</button></td>
    </tr>`).join("") : `<tr><td colspan="6" class="empty">暂无需要复核的会话</td></tr>`;
}

async function reviewConv(id) {
  try {
    await api(`/api/conversations/${id}/review`, {
      method: "POST",
      body: JSON.stringify({ reviewed: true, note: "已人工复核" }),
    });
    toast("已标记");
    loadAdmin();
  } catch (e) {
    toast("操作失败：" + e.message);
  }
}

function renderAB(ab) {
  const rows = ab.groups || [];
  $("#abTable tbody").innerHTML = rows.length ? rows.map(g => `
    <tr>
      <td>${esc(g.variant)}</td>
      <td>${esc(g.mode)}</td>
      <td>${g.count}</td>
      <td>${g.avg_latency_ms}ms</td>
      <td>${(g.bad_ratio * 100).toFixed(1)}%</td>
    </tr>`).join("") : `<tr><td colspan="5" class="empty">暂无数据（对话后自动统计）</td></tr>`;
}

async function rollbackDoc(source) {
  try {
    const versions = await api(`/api/kb/docs/${encodeURIComponent(source)}/versions`);
    if (!versions || versions.length < 2) return toast("没有可回滚的历史版本");
    const target = versions[1];        // 最近的一版历史
    if (!confirm(`把 ${source} 回滚到 v${target.version}？`)) return;
    await api(`/api/kb/docs/${encodeURIComponent(source)}/rollback`, {
      method: "POST",
      body: JSON.stringify({ version: target.version }),
    });
    toast(`已回滚到 v${target.version}`);
    loadAdmin();
  } catch (e) {
    toast("回滚失败：" + e.message);
  }
}

function newSession() {
  state.sessionId = null;
  $("#chatList").innerHTML = `
    <div class="msg bot"><div class="bubble">新会话已开始，之前的上下文不会带入。有什么可以帮你？</div></div>`;
  toast("已开启新会话");
}

/* ---------------- 发现 · 餐厅 ---------------- */
state.discover = { cuisine: "全部", sort: "recommend", parking: false };

async function loadDiscover() {
  if (!state.favRefs) await loadFavoriteRefs();
  const d = state.discover;
  const params = new URLSearchParams({
    cuisine: d.cuisine, sort: d.sort,
    parking: d.parking ? "1" : "0",
  });
  try {
    const data = await api("/api/restaurants?" + params.toString());
    const list = data.items || [];
    state._nearby = null;
    if (_nearbyCircle && _map) { _map.removeLayer(_nearbyCircle); _nearbyCircle = null; }
    $("#mapHint").classList.remove("show");
    renderMap(list);
    renderList(list);
  } catch (e) {
    toast("餐厅加载失败：" + e.message);
  }
}

function renderList(list, nearby) {
  $("#restaurantList").innerHTML = list.length ? list.map(r => `
      <div class="rest-card" onclick="openRestaurant('${r.id}')">
        <div class="rest-cover">${r.cover ? `<img src="${r.cover}" alt="" loading="lazy" />` : "店"}</div>
        <div class="rest-body">
          <div class="rest-top">
            <div>
              <div class="rest-name">${esc(r.name)}</div>
              <div class="rest-sub">${esc(r.cuisine)} · 人均 ¥${r.avg_price} · ${r.review_count} 条评价</div>
            </div>
            <div class="rest-score">${r.rating.toFixed(1)} 分</div>
          </div>
          <div class="rest-tags">${(r.tags || []).map(t => `<span class="tag-mini">${esc(t)}</span>`).join("")}</div>
          ${r.parking ? `<div class="rest-park">步行 ${r.parking.walk_min} 分钟可达「${esc(r.parking.name)}」${r.parking.free ? " · 免费" : ""}</div>` : ""}
          ${nearby && r.distance_from_point_m != null ? `<div class="rest-why">距点击点 ${r.distance_from_point_m}m</div>` : ""}
          <div class="rest-why">${(r.reasons || []).map(esc).join(" · ")}</div>
        </div>
      </div>`).join("") : `<div class="empty">没有符合条件的餐厅</div>`;
}

function bindDiscoverFilters() {
  $$("#cuisineFilters .filter").forEach(f => f.addEventListener("click", () => {
    $$("#cuisineFilters .filter").forEach(x => x.classList.remove("active"));
    f.classList.add("active");
    state.discover.cuisine = f.dataset.cuisine;
    loadDiscover();
  }));

  $$("[data-sort]").forEach(f => f.addEventListener("click", () => {
    $$("[data-sort]").forEach(x => x.classList.remove("active"));
    f.classList.add("active");
    state.discover.sort = f.dataset.sort;
    loadDiscover();
  }));

  const park = $("#parkingToggle");
  if (park) park.addEventListener("click", () => {
    state.discover.parking = !state.discover.parking;
    park.classList.toggle("active", state.discover.parking);
    loadDiscover();
  });
}

async function openRestaurant(id) {
  try {
    const r = await api(`/api/restaurants/${id}`);
    $("#rTitle").textContent = r.name;
    $("#rHint").textContent = `${r.cuisine} · 人均 ¥${r.avg_price} · ${r.rating.toFixed(1)} 分 · ${r.address}`;

    const aspects = Object.entries(r.aspect_rates || {}).sort((a, b) => b[1] - a[1]).slice(0, 6);
    const bars = aspects.map(([name, rate]) => `
      <div class="insight-row">
        <span class="insight-name">${esc(name)}</span>
        <div class="bar-track"><div class="bar-fill pos" style="width:${Math.round(rate * 100)}%"></div></div>
        <span class="insight-val">${Math.round(rate * 100)}%</span>
      </div>`).join("");

    const parking = (r.parking || []).map(p => `
      <div class="insight-row">
        <span class="insight-name" style="width:150px">${esc(p.name)}</span>
        <span style="flex:1;font-size:12px;color:var(--sub)">${p.distance_m}m · 步行 ${p.walk_min} 分钟 · ${p.free ? "免费" : "¥" + p.price_per_hour + "/小时"}</span>
      </div>`).join("");

    const reviews = (r.sample_reviews || []).map(t => `
      <div style="font-size:12px;color:var(--sub);margin:6px 0;padding-left:8px;border-left:2px solid var(--line)">${esc(t)}</div>`).join("");

    $("#rDishes").innerHTML = (r.dishes || []).map(d => `
      <div class="dish-card">
        ${d.image ? `<img src="${d.image}" alt="" loading="lazy" />` : `<div class="dish-ph">菜</div>`}
        <div>
          <div class="dish-name">${esc(d.name)}</div>
          <div class="dish-price">¥${d.price}</div>
        </div>
      </div>`).join("") || `<div class="empty">暂无</div>`;

    const aiText = $("#rAiText");
    const aiBtn = $("#rAiBtn");
    aiText.textContent = "";
    aiBtn.onclick = async () => {
      aiBtn.disabled = true;
      aiText.textContent = "生成中…";
      try {
        const d = await api(`/api/restaurants/${r.id}/ai-review`);
        aiText.textContent = d.summary;
        if (!d.ai) aiText.textContent += "（规则生成，配置 LLM Key 后可换成大模型点评）";
      } catch (e) {
        aiText.textContent = "点评生成失败：" + e.message;
      } finally {
        aiBtn.disabled = false;
      }
    };

    $("#rBody").innerHTML = `
      <div style="font-weight:700;margin:10px 0 6px">评价画像（前 6 项好评率）</div>
      ${bars}
      <div style="font-weight:700;margin:14px 0 6px">附近停车</div>
      ${parking || '<div class="empty">暂无停车数据</div>'}
      <div style="font-weight:700;margin:14px 0 6px">示例评论 <span style="font-weight:400;font-size:11px;color:#9ca3af">（来自公开数据集，非本店真实评论）</span></div>
      ${reviews || '<div class="empty">暂无评论</div>'}`;

    $("#rAskBtn").onclick = () => {
      closeRestaurant();
      askQuick(`帮我分析一下「${r.name}」适不适合带家人去，主要看停车和口味`);
    };
    recordFootprint("restaurant", r.id, r.name);
    state.lastRestaurant = r.id;

    const favBtn = $("#rFavBtn");
    const isFav = state.favRefs && state.favRefs.has(r.id);
    if (favBtn) {
      favBtn.textContent = isFav ? "已收藏" : "收藏";
      favBtn.classList.toggle("on", !!isFav);
      favBtn.onclick = () => toggleFavorite(r);
    }
    const routeBtn = $("#rRouteBtn");
    if (routeBtn) routeBtn.onclick = () => routeTo(r);

    $("#restaurantModal").classList.add("show");
  } catch (e) {
    toast("餐厅详情加载失败：" + e.message);
  }
}

function closeRestaurant() {
  $("#restaurantModal").classList.remove("show");
}

/* ---------------- 坐标系转换：WGS84 ↔ GCJ-02（高德） ---------------- */
const _PI = Math.PI, _A = 6378245.0, _EE = 0.00669342162296594323;

function _outOfChina(lat, lng) {
  return lng < 72.004 || lng > 137.8347 || lat < 0.8293 || lat > 55.8271;
}
function _tLat(x, y) {
  let r = -100 + 2 * x + 3 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * Math.sqrt(Math.abs(x));
  r += (20 * Math.sin(6 * x * _PI) + 20 * Math.sin(2 * x * _PI)) * 2 / 3;
  r += (20 * Math.sin(y * _PI) + 40 * Math.sin(y / 3 * _PI)) * 2 / 3;
  r += (160 * Math.sin(y / 12 * _PI) + 320 * Math.sin(y * _PI / 30)) * 2 / 3;
  return r;
}
function _tLng(x, y) {
  let r = 300 + x + 2 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * Math.sqrt(Math.abs(x));
  r += (20 * Math.sin(6 * x * _PI) + 20 * Math.sin(2 * x * _PI)) * 2 / 3;
  r += (20 * Math.sin(x * _PI) + 40 * Math.sin(x / 3 * _PI)) * 2 / 3;
  r += (150 * Math.sin(x / 12 * _PI) + 300 * Math.sin(x / 30 * _PI)) * 2 / 3;
  return r;
}
function wgs84ToGcj02(lat, lng) {
  if (_outOfChina(lat, lng)) return { lat, lng };
  let dLat = _tLat(lng - 105, lat - 35);
  let dLng = _tLng(lng - 105, lat - 35);
  const radLat = lat / 180 * _PI;
  let magic = Math.sin(radLat);
  magic = 1 - _EE * magic * magic;
  const sqrtMagic = Math.sqrt(magic);
  dLat = (dLat * 180) / ((_A * (1 - _EE)) / (magic * sqrtMagic) * _PI);
  dLng = (dLng * 180) / (_A / sqrtMagic * Math.cos(radLat) * _PI);
  return { lat: lat + dLat, lng: lng + dLng };
}
function gcj02ToWgs84(lat, lng) {
  const g = wgs84ToGcj02(lat, lng);
  return { lat: lat * 2 - g.lat, lng: lng * 2 - g.lng };
}

/* ---------------- 高德路线（URI API，免 Key） ---------------- */
function amapRouteUrl(fromLat, fromLng, toLat, toLng, toName) {
  const f = wgs84ToGcj02(fromLat, fromLng);
  const t = wgs84ToGcj02(toLat, toLng);
  return "https://uri.amap.com/navigation?" +
    `from=${f.lng.toFixed(6)},${f.lat.toFixed(6)},我的位置` +
    `&to=${t.lng.toFixed(6)},${t.lat.toFixed(6)},${encodeURIComponent(toName || "目的地")}` +
    "&mode=car&policy=1&src=ShopAssist&coordinate=gaode&callnative=1";
}

/* ---------------- 地图（Leaflet + 高德瓦片，失败回退 SVG） ---------------- */
let _map = null, _markerLayer = null, _nearbyCircle = null, _routeLine = null;

function parkColor(r) {
  if (!r.parking) return "#cbd5e1";
  const d = r.parking.distance_m;
  return d <= 300 ? "#12a150" : (d <= 600 ? "#d97706" : "#e5484d");
}

function ensureMap() {
  const el = $("#map");
  if (!el) return null;
  if (typeof L === "undefined") return null;
  if (!_map) {
    _map = L.map(el, { zoomControl: true, attributionControl: true })
      .setView([30.254, 120.16], 14);
    // 高德标准底图（仅供学习演示；商用请申请高德/天地图授权）
    L.tileLayer("https://webrd0{s}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={x}&y={y}&z={z}", {
      subdomains: "1234", maxZoom: 18, minZoom: 3,
      attribution: "© 高德地图",
    }).on("tileerror", () => {
      state._tileErrors = (state._tileErrors || 0) + 1;
      if (state._tileErrors >= 8 && _map) {          // 瓦片不可用 → 回退示意图
        try { _map.remove(); } catch (e) {}
        _map = null; _markerLayer = null;
        drawMapSvg(state._lastRestaurants || []);
      }
    }).addTo(_map);
    L.control.scale({ imperial: false }).addTo(_map);
    _markerLayer = L.layerGroup().addTo(_map);

    // 点击空白处 → 区域搜索（地图坐标是 GCJ-02，先转回 WGS84 再查库）
    _map.on("click", (e) => {
      const w = gcj02ToWgs84(e.latlng.lat, e.latlng.lng);
      searchNearby(w.lat, w.lng);
    });
  }
  return _map;
}

async function searchNearby(lat, lng) {
  try {
    const data = await api(`/api/restaurants/nearby?lat=${lat}&lng=${lng}&radius=1200`);
    const items = data.items || [];
    state._nearby = { lat, lng, items };

    if (_nearbyCircle) { _map.removeLayer(_nearbyCircle); }
    const gc = wgs84ToGcj02(lat, lng);
    _nearbyCircle = L.circle([gc.lat, gc.lng], {
      radius: 1200, color: "#1f6feb", weight: 1, fillColor: "#1f6feb", fillOpacity: 0.08,
    }).addTo(_map);

    $("#mapHintText").textContent = `1.2km 内 ${items.length} 家餐厅`;
    $("#mapHint").classList.add("show");
    renderList(items, true);
  } catch (e) {
    toast("区域搜索失败：" + e.message);
  }
}

function clearNearby() {
  state._nearby = null;
  if (_nearbyCircle && _map) { _map.removeLayer(_nearbyCircle); _nearbyCircle = null; }
  $("#mapHint").classList.remove("show");
  loadDiscover();
}

function renderMap(list) {
  const m = ensureMap();
  state._lastRestaurants = list || [];
  if (!m) { drawMapSvg(list); return; }

  document.getElementById("map").style.display = "";
  document.getElementById("mapSvg").style.display = "none";

  _markerLayer.clearLayers();
  const pts = [];
  (list || []).forEach(r => {
    const g = wgs84ToGcj02(r.lat, r.lng);      // 高德瓦片用 GCJ-02
    const ll = [g.lat, g.lng];
    pts.push(ll);
    L.circleMarker(ll, { radius: 8, color: "#fff", weight: 2, fillColor: parkColor(r), fillOpacity: 1 })
      .bindPopup(`<div><b>${esc(r.name)}</b><br>
        <span style="color:#ff5000;font-weight:600">${r.rating} 分</span>
        · 人均 ¥${r.avg_price}<br>
        ${r.parking ? `最近停车 <b>${r.parking.distance_m}m</b>（步行 ${r.parking.walk_min} 分钟）<br>` : ""}
        <a href="javascript:openRestaurant('${r.id}')">查看详情 ›</a></div>`)
      .addTo(_markerLayer);

    if (r.parking && r.parking.lat != null) {
      const pg = wgs84ToGcj02(r.parking.lat, r.parking.lng);
      L.circleMarker([pg.lat, pg.lng], {
        radius: 4, color: "#1f6feb", weight: 1, fillColor: "#1f6feb", fillOpacity: 1,
      }).bindTooltip(r.parking.name, { direction: "top" }).addTo(_markerLayer);
    }
  });

  if (pts.length) {
    m.fitBounds(L.latLngBounds(pts).pad(0.2), { animate: false });
    if (m.getZoom() < 12) m.setZoom(12);   // 店铺多时别缩到全省
  }
  setTimeout(() => m.invalidateSize(), 150);
}

function drawMapSvg(items) {
  const svg = $("#mapSvg");
  if (!svg) return;
  svg.style.display = "";
  const mapEl = document.getElementById("map");
  if (mapEl) mapEl.style.display = "none";
  if (!items || !items.length) { svg.innerHTML = ""; return; }

  const W = 640, H = 260, PAD = 26;
  const lats = items.map(i => i.lat), lngs = items.map(i => i.lng);
  const minLat = Math.min(...lats), maxLat = Math.max(...lats);
  const minLng = Math.min(...lngs), maxLng = Math.max(...lngs);
  const spanLat = (maxLat - minLat) || 0.001, spanLng = (maxLng - minLng) || 0.001;
  const X = lng => PAD + (lng - minLng) / spanLng * (W - 2 * PAD);
  const Y = lat => H - PAD - (lat - minLat) / spanLat * (H - 2 * PAD);

  let parts = [];
  // 装饰性背景：网格 + 一条“河”
  for (let i = 1; i < 6; i++) {
    parts.push(`<line x1="${W * i / 6}" y1="0" x2="${W * i / 6}" y2="${H}" stroke="#e8eef7" stroke-width="1"/>`);
    parts.push(`<line x1="0" y1="${H * i / 6}" x2="${W}" y2="${H * i / 6}" stroke="#e8eef7" stroke-width="1"/>`);
  }
  parts.push(`<path d="M0,${H * 0.78} C${W * 0.25},${H * 0.6} ${W * 0.55},${H * 0.92} ${W},${H * 0.7}" stroke="#dbeafe" stroke-width="22" fill="none" stroke-linecap="round"/>`);

  // 停车场（方块）
  items.forEach(r => {
    if (!r.parking) return;
    const p = r.parking;
    const cx = X(p.lng != null ? p.lng : r.lng), cy = Y(p.lat != null ? p.lat : r.lat);
    parts.push(`<rect x="${(cx - 3.5).toFixed(1)}" y="${(cy - 3.5).toFixed(1)}" width="7" height="7" rx="1.5" fill="#1f6feb" opacity="0.75"><title>${esc(p.name)}</title></rect>`);
  });

  // 餐厅（圆点，可点击）
  items.forEach(r => {
    const cx = X(r.lng).toFixed(1), cy = Y(r.lat).toFixed(1);
    parts.push(`<g class="map-dot" onclick="openRestaurant('${r.id}')">
      <title>${esc(r.name)} · ${r.rating} 分</title>
      <circle cx="${cx}" cy="${cy}" r="11" fill="#ff5000" opacity="0.13"/>
      <circle cx="${cx}" cy="${cy}" r="5.5" fill="#ff5000" stroke="#fff" stroke-width="1.6"/>
    </g>`);
  });

  svg.innerHTML = parts.join("");
}

/* ---------------- 我的 ---------------- */
async function loadProfile() {
  if (!$("#profileStats")) return;      // 旧缓存页面没有这些节点时直接跳过
  try {
    const [p, fps, favs] = await Promise.all([
      api("/api/profile"), api("/api/footprints"), api("/api/favorites"),
    ]);
    $("#profileName").textContent = p.user.name;
    $("#profileMeta").textContent = `${p.user.level} · @${p.user.username}`;
    $("#profileAvatar").textContent = p.user.name.slice(0, 1);

    const s = p.stats;
    const favItems = favs.items || [];
    $("#profileStats").innerHTML = [
      ["订单", s.orders], ["工单", s.tickets], ["收藏", favItems.length], ["足迹", s.footprints],
    ].map(([t, n]) => `<div class="stat-cell"><div class="n">${n}</div><div class="t">${t}</div></div>`).join("");

    const today = new Date().toISOString().slice(5, 10);
    $("#profileToday").textContent = fps.filter(f => f.created_at.startsWith(today)).length;

    $("#favCount").textContent = favItems.length ? `${favItems.length} 家` : "";
    $("#favorites").innerHTML = favItems.length ? favItems.map(f => `
      <div class="fav-card" onclick="openRestaurant('${esc(f.ref)}')">
        <div class="fav-name">${esc(f.title)}</div>
        <div class="fav-time">${esc(f.created_at)} 收藏</div>
      </div>`).join("") : `<div class="empty" style="padding:16px 0;width:100%">还没有收藏，去「发现」点收藏</div>`;

    $("#footprints").innerHTML = fps.length ? fps.map(f => `
      <div class="fp-row" ${f.ref ? `onclick="openRestaurant('${esc(f.ref)}')"` : ""}>
        <div class="fp-icon">店</div>
        <div class="fp-main">
          <div class="fp-title">${esc(f.title)}</div>
          <div class="fp-sub">${esc(f.created_at)} 浏览</div>
        </div>
        <span class="arrow">›</span>
      </div>`).join("") : `<div class="empty" style="padding:20px 0">还没有足迹，去「发现」逛逛</div>`;
  } catch (e) {
    toast("个人资料加载失败：" + e.message);
  }
}

function recordFootprint(kind, ref, title) {
  api("/api/footprints", {
    method: "POST",
    body: JSON.stringify({ kind, ref, title }),
  }).catch(() => {});
}

async function loadFavoriteRefs() {
  try {
    const d = await api("/api/favorites");
    state.favRefs = new Set(d.refs || []);
  } catch (e) {
    state.favRefs = new Set();
  }
}

async function toggleFavorite(r) {
  const on = state.favRefs.has(r.id);
  try {
    if (on) {
      await api("/api/favorites/" + r.id, { method: "DELETE" });
      state.favRefs.delete(r.id);
      toast("已取消收藏");
    } else {
      await api("/api/favorites", { method: "POST", body: JSON.stringify({ ref: r.id, title: r.name }) });
      state.favRefs.add(r.id);
      toast("已加入想去清单");
    }
    const btn = $("#rFavBtn");
    btn.textContent = state.favRefs.has(r.id) ? "已收藏" : "收藏";
    btn.classList.toggle("on", state.favRefs.has(r.id));
  } catch (e) {
    toast("操作失败：" + e.message);
  }
}

function currentPoint() {
  return new Promise(resolve => {
    const fallback = [30.254, 120.16];
    if (!navigator.geolocation) return resolve(fallback);
    const timer = setTimeout(() => resolve(fallback), 2500);
    navigator.geolocation.getCurrentPosition(
      p => { clearTimeout(timer); resolve([p.coords.latitude, p.coords.longitude]); },
      () => { clearTimeout(timer); resolve(fallback); },
      { timeout: 2000 },
    );
  });
}

function routeTo(r) {
  // 先同步开窗口，避免 async 之后被浏览器拦截
  const win = window.open("about:blank", "_blank");
  currentPoint().then(async (from) => {
    const url = amapRouteUrl(from[0], from[1], r.lat, r.lng, r.name);
    if (win) {
      try { win.location.href = url; } catch (e) { window.open(url, "_blank"); }
      toast("已在高德地图打开路线");
    } else {
      await drawInAppRoute(r, from);
      toast("弹窗被拦截，已用站内估算");
    }
  });
}

async function drawInAppRoute(r, from) {
  const f = wgs84ToGcj02(from[0], from[1]);
  const t = wgs84ToGcj02(r.lat, r.lng);
  if (_routeLine && _map) _map.removeLayer(_routeLine);
  _routeLine = L.polyline([[f.lat, f.lng], [t.lat, t.lng]], {
    color: "#1f6feb", weight: 4, dashArray: "6 8",
  }).addTo(_map);
  _map.fitBounds(_routeLine.getBounds(), { padding: [40, 40] });

  try {
    const d = await api(`/api/route?from_lat=${from[0]}&from_lng=${from[1]}&to_lat=${r.lat}&to_lng=${r.lng}`);
    L.popup().setLatLng([t.lat, t.lng]).setContent(
      `距您 <b>${d.distance_m}m</b><br>步行约 ${d.walk_min} 分钟 · 骑行 ${d.bike_min} 分钟 · 驾车 ${d.drive_min} 分钟<br>
       <span style="color:#9ca3af">${d.note}</span>`
    ).openOn(_map);
    toast(`约 ${d.distance_m}m，步行 ${d.walk_min} 分钟`);
  } catch (e) {
    toast("路线计算失败：" + e.message);
  }
}

/* ---------------- AI 推荐偏好 ---------------- */
state.prefs = new Set();

function bindPrefs() {
  $$("#prefChips .chip[data-pref]").forEach(c => c.addEventListener("click", () => {
    const p = c.dataset.pref;
    if (state.prefs.has(p)) { state.prefs.delete(p); c.classList.remove("active"); }
    else { state.prefs.add(p); c.classList.add("active"); }
    applyPrefs();
  }));
}

async function applyPrefs() {
  const arr = [...state.prefs];
  if (!arr.length) { loadDiscover(); return; }
  try {
    const d = await api(`/api/recommend?prefer=${encodeURIComponent(arr.join(","))}&top=6`);
    renderList(d.items || []);
    toast(`按「${arr.join("、")}」推荐 ${d.items.length} 家`);
  } catch (e) {
    toast("推荐失败：" + e.message);
  }
}

function clearPrefer() {
  state.prefs.clear();
  $$("#prefChips .chip[data-pref]").forEach(c => c.classList.remove("active"));
  loadDiscover();
}

/* ---------------- 启动 ---------------- */
$$(".nav-item").forEach(n => n.addEventListener("click", () => switchTab(n.dataset.tab)));
bindDiscoverFilters();
bindPrefs();
const clearFp = $("#clearFp");
if (clearFp) clearFp.addEventListener("click", async () => {
  if (!confirm("清空全部足迹？")) return;
  try {
    await api("/api/footprints", { method: "DELETE" });
    toast("已清空");
    loadProfile();
  } catch (e) {
    toast("清空失败：" + e.message);
  }
});

const mapToggle = $("#mapToggle");
if (mapToggle) mapToggle.addEventListener("click", () => {
  const wrap = document.querySelector(".map-wrap");
  const collapsed = wrap.classList.toggle("collapsed");
  mapToggle.textContent = collapsed ? "展开地图" : "收起地图";
  if (!collapsed && _map) setTimeout(() => _map.invalidateSize(), 120);
});
bootstrap();
