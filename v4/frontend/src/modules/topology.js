/**
 * 知识拓扑图模块 (T13)
 * 职责：调后端生成拓扑数据、力导向布局算法、SVG 渲染、节点高亮
 */
import { state, on, emit, getState, setState, API } from '../store.js';

// ===== 调后端生成拓扑数据 =====
export async function generateTopology() {
  const canvas = document.getElementById('topoCanvas');
  const empty = document.getElementById('topoEmpty');
  const items = getState('outlineItems');

  if (items.length === 0) {
    if (empty) empty.textContent = '添加课程提纲后生成拓扑图';
    return;
  }

  // 显示加载
  if (canvas) {
    canvas.innerHTML = '<div class="topo-loading"><div class="ld"><span></span><span></span><span></span></div></div>';
  }

  try {
    const res = await fetch('/gen_topology', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        outline: items,
        knowledge: document.getElementById('knowledgeArea')?.value || '',
        title: items[getState('outlineIndex')] || '',
        level: getState('currentLevel'),
      }),
    });
    const data = await res.json();
    if (data.error) throw new Error(data.error);

    setState('topoData', data);
    setState('topoVisitedNodes', new Set());
    setState('topoHighlightedNodes', new Set());
    setState('topoPositions', null);  // 清除布局缓存，重新计算
    setState('topoRendered', false);
    renderTopology();
  } catch (e) {
    console.error('[拓扑] 生成失败:', e);
    if (canvas) canvas.innerHTML = '<div class="topo-empty">拓扑图生成失败，请重试</div>';
  }
}

// ===== 力导向布局算法（一次性计算，结果缓存）=====
function _topoForceLayout(nodes, edges, W, H) {
  const pad = 60;
  const positions = {};

  // 按 group 分组，确定初始位置（group 按列分布，组内纵向分布）
  const groups = {};
  nodes.forEach(n => {
    const g = n.group || 0;
    if (!groups[g]) groups[g] = [];
    groups[g].push(n);
  });
  const groupKeys = Object.keys(groups).sort((a, b) => a - b);
  const usableW = W - pad * 2;
  const usableH = H - pad * 2;

  // 初始化：group 列布局 + 组内均匀分布
  if (groupKeys.length <= 1) {
    const cx = W / 2, cy = H / 2;
    const r = Math.min(usableW, usableH) * 0.35;
    nodes.forEach((n, i) => {
      const angle = (2 * Math.PI * i / nodes.length) - Math.PI / 2;
      positions[n.id] = { x: cx + Math.cos(angle) * r, y: cy + Math.sin(angle) * r * 0.7 };
    });
  } else {
    const colW = usableW / groupKeys.length;
    groupKeys.forEach((gk, gi) => {
      const gNodes = groups[gk];
      const cx = pad + colW * gi + colW / 2;
      const rowH = usableH / (gNodes.length + 1);
      gNodes.forEach((n, ni) => {
        positions[n.id] = { x: cx, y: pad + rowH * (ni + 1) };
      });
    });
  }

  // 构建邻接表用于力计算
  const adj = {};
  nodes.forEach(n => adj[n.id] = new Set());
  edges.forEach(e => {
    if (adj[e.from] && adj[e.to]) {
      adj[e.from].add(e.to);
      adj[e.to].add(e.from);
    }
  });

  // 力导向迭代（60次，足够收敛且不卡）
  const iterations = 60;
  const repulse = 5000;   // 斥力常数
  const attract = 0.008;  // 引力常数
  const idealLen = Math.min(usableW, usableH) * 0.25; // 理想边长

  for (let iter = 0; iter < iterations; iter++) {
    const cooling = 1 - iter / iterations; // 退火冷却
    const maxMove = 20 * cooling + 1;
    const forces = {};
    nodes.forEach(n => forces[n.id] = { fx: 0, fy: 0 });

    // 斥力（所有节点对）
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const a = positions[nodes[i].id], b = positions[nodes[j].id];
        let dx = b.x - a.x, dy = b.y - a.y;
        const dist = Math.max(Math.sqrt(dx * dx + dy * dy), 1);
        const f = repulse / (dist * dist);
        const fx = (dx / dist) * f, fy = (dy / dist) * f;
        forces[nodes[i].id].fx -= fx;
        forces[nodes[i].id].fy -= fy;
        forces[nodes[j].id].fx += fx;
        forces[nodes[j].id].fy += fy;
      }
    }

    // 引力（沿边）
    edges.forEach(e => {
      const a = positions[e.from], b = positions[e.to];
      if (!a || !b) return;
      let dx = b.x - a.x, dy = b.y - a.y;
      const dist = Math.sqrt(dx * dx + dy * dy);
      const f = (dist - idealLen) * attract;
      const fx = (dx / Math.max(dist, 1)) * f;
      const fy = (dy / Math.max(dist, 1)) * f;
      if (forces[e.from]) { forces[e.from].fx += fx; forces[e.from].fy += fy; }
      if (forces[e.to]) { forces[e.to].fx -= fx; forces[e.to].fy -= fy; }
    });

    // 重力：向中心微弱吸引
    const cx = W / 2, cy = H / 2;
    nodes.forEach(n => {
      const p = positions[n.id];
      forces[n.id].fx += (cx - p.x) * 0.002;
      forces[n.id].fy += (cy - p.y) * 0.002;
    });

    // 同 group 横向聚合力（保持列结构）
    if (groupKeys.length > 1) {
      const colW2 = usableW / groupKeys.length;
      groupKeys.forEach((gk, gi) => {
        const targetX = pad + colW2 * gi + colW2 / 2;
        groups[gk].forEach(n => {
          forces[n.id].fx += (targetX - positions[n.id].x) * 0.02;
        });
      });
    }

    // 应用力（限制最大移动量）
    nodes.forEach(n => {
      const f = forces[n.id];
      const mag = Math.sqrt(f.fx * f.fx + f.fy * f.fy);
      if (mag > maxMove) { f.fx = (f.fx / mag) * maxMove; f.fy = (f.fy / mag) * maxMove; }
      positions[n.id].x = Math.max(pad, Math.min(W - pad, positions[n.id].x + f.fx));
      positions[n.id].y = Math.max(pad, Math.min(H - pad, positions[n.id].y + f.fy));
    });
  }

  return positions;
}

// ===== SVG 渲染 =====
export function renderTopology() {
  const topoData = getState('topoData');
  if (!topoData || !topoData.nodes) return;

  const canvas = document.getElementById('topoCanvas');
  if (!canvas) return;
  const rect = canvas.getBoundingClientRect();
  const W = rect.width || 400;
  const H = rect.height || 300;
  const nodes = topoData.nodes;
  const edges = topoData.edges || [];
  const highlightedNodes = getState('topoHighlightedNodes');
  const visitedNodes = getState('topoVisitedNodes');

  // 首次或数据变更时计算布局（缓存）
  let positions = getState('topoPositions');
  if (!positions) {
    positions = _topoForceLayout(nodes, edges, W, H);
    setState('topoPositions', positions, true);
  }

  // 渲染 SVG 连线（贝塞尔曲线）
  let svgContent = '';
  edges.forEach((e, ei) => {
    const from = positions[e.from];
    const to = positions[e.to];
    if (!from || !to) return;
    const isHighlight = highlightedNodes.has(e.from) && highlightedNodes.has(e.to);
    const dx = to.x - from.x, dy = to.y - from.y;
    const dist = Math.max(Math.sqrt(dx * dx + dy * dy), 1);
    const bend = (ei % 2 === 0 ? 1 : -1) * Math.min(25, dist * 0.12);
    const mx = (from.x + to.x) / 2 + (-dy / dist) * bend;
    const my = (from.y + to.y) / 2 + (dx / dist) * bend;
    svgContent += `<path class="topo-edge${isHighlight ? ' highlight' : ''}" data-edge="${ei}" d="M${from.x},${from.y} Q${mx},${my} ${to.x},${to.y}" />`;
    if (e.label) {
      svgContent += `<text class="topo-edge-label" data-edge="${ei}" x="${mx}" y="${my - 6}">${e.label}</text>`;
    }
  });

  let html = `<svg class="topo-svg">${svgContent}</svg>`;

  // 渲染节点
  nodes.forEach(n => {
    const pos = positions[n.id];
    if (!pos) return;
    const isHL = highlightedNodes.has(n.id);
    const isVisited = visitedNodes.has(n.id);
    html += `<div class="topo-node${isHL ? ' highlight' : ''}${isVisited ? ' visited' : ''}"
             style="left:${pos.x}px;top:${pos.y}px"
             data-node-id="${n.id}">${n.label}</div>`;
  });

  canvas.innerHTML = html;
  canvas.classList.toggle('has-highlight', highlightedNodes.size > 0);
  setState('topoRendered', true, true);

  // 首次渲染：马赛克渐显动画
  requestAnimationFrame(() => {
    canvas.querySelectorAll('.topo-edge, .topo-edge-label').forEach(el => {
      const delay = 80 + Math.random() * 400;
      setTimeout(() => el.classList.add('mosaic-in'), delay);
    });
    const shuffled = [...canvas.querySelectorAll('.topo-node')].sort(() => Math.random() - 0.5);
    shuffled.forEach((el, i) => {
      const delay = 120 + i * 120 + Math.random() * 150;
      setTimeout(() => el.classList.add('mosaic-in'), delay);
    });
  });
}

// ===== 根据内容高亮节点 =====
export function highlightTopoByContent(text) {
  const topoData = getState('topoData');
  if (!topoData || !topoData.nodes) return;

  const canvas = document.getElementById('topoCanvas');
  if (!canvas) return;

  // 更新高亮集合
  const highlightedNodes = new Set();
  const visitedNodes = getState('topoVisitedNodes');

  topoData.nodes.forEach(n => {
    if (text.includes(n.label)) {
      highlightedNodes.add(n.id);
      visitedNodes.add(n.id);
    }
  });

  setState('topoHighlightedNodes', highlightedNodes, true);
  setState('topoVisitedNodes', visitedNodes, true);

  // 如果 DOM 未渲染过，走完整渲染
  if (!getState('topoRendered')) { renderTopology(); return; }

  // 只更新 CSS class，不重建 DOM
  canvas.classList.toggle('has-highlight', highlightedNodes.size > 0);

  canvas.querySelectorAll('.topo-node').forEach(el => {
    const nid = el.dataset.nodeId;
    el.classList.toggle('highlight', highlightedNodes.has(nid));
    el.classList.toggle('visited', visitedNodes.has(nid));
  });

  // 更新边高亮
  const edges = topoData.edges || [];
  canvas.querySelectorAll('.topo-edge').forEach(el => {
    const ei = parseInt(el.dataset.edge);
    if (isNaN(ei) || !edges[ei]) return;
    const e = edges[ei];
    el.classList.toggle('highlight', highlightedNodes.has(e.from) && highlightedNodes.has(e.to));
  });
}

// ===== V4 高级模式：动态思维导图（聊天模式专用） =====

/**
 * 增量合并新节点 + 新边到 topoData，保留原节点位置（不重跑全局布局）
 */
function mergeTopology(newNodes, newEdges) {
  const data = getState('topoData') || { nodes: [], edges: [] };
  if (!Array.isArray(data.nodes)) data.nodes = [];
  if (!Array.isArray(data.edges)) data.edges = [];

  const existingIds = new Set(data.nodes.map(n => n.id));
  const existingLabels = new Set(data.nodes.map(n => n.label));
  const addedNodes = [];
  for (const n of (newNodes || [])) {
    if (!n || !n.id || !n.label) continue;
    if (existingIds.has(n.id) || existingLabels.has(n.label)) continue;
    data.nodes.push(n);
    existingIds.add(n.id);
    existingLabels.add(n.label);
    addedNodes.push(n);
  }
  // 边去重（同 from/to 视为同边）
  const edgeKey = (e) => `${e.from}->${e.to}`;
  const existingEdges = new Set(data.edges.map(edgeKey));
  for (const e of (newEdges || [])) {
    if (!e || !e.from || !e.to) continue;
    // 只接受连到已知节点的边
    if (!existingIds.has(e.from) || !existingIds.has(e.to)) continue;
    if (existingEdges.has(edgeKey(e))) continue;
    data.edges.push(e);
    existingEdges.add(edgeKey(e));
  }

  // 给新节点初始化位置（连到的现有节点附近，否则画布中心 + 抖动）
  const canvas = document.getElementById('topoCanvas');
  if (canvas && addedNodes.length) {
    const rect = canvas.getBoundingClientRect();
    const W = rect.width || 400;
    const H = rect.height || 300;
    const positions = getState('topoPositions') || {};
    for (const n of addedNodes) {
      if (positions[n.id]) continue;
      const anchorEdge = (data.edges || []).find(e =>
        (e.to === n.id && positions[e.from]) || (e.from === n.id && positions[e.to])
      );
      let anchor = null;
      if (anchorEdge) {
        anchor = positions[anchorEdge.from === n.id ? anchorEdge.to : anchorEdge.from];
      }
      const cx = anchor ? anchor.x : W / 2;
      const cy = anchor ? anchor.y : H / 2;
      const angle = Math.random() * Math.PI * 2;
      const dist = 60 + Math.random() * 60;
      positions[n.id] = {
        x: Math.max(40, Math.min(W - 40, cx + Math.cos(angle) * dist)),
        y: Math.max(40, Math.min(H - 40, cy + Math.sin(angle) * dist)),
      };
    }
    setState('topoPositions', positions, true);
  }

  setState('topoData', data, true);
  // 让 renderTopology 用现有 positions 缓存（不会重布局）
  renderTopology();
  _markNodesClickable();
}

/**
 * 从对话片段调后端提炼新节点，merge 到画布
 * 仅在 advancedMode + chat 模式下被调用
 */
async function genTopologyFromDialogue(transcript, contextText) {
  if (!transcript || !transcript.trim()) return;
  const data = getState('topoData') || { nodes: [], edges: [] };
  const existing = (data.nodes || []).map(n => ({ id: n.id, label: n.label }));

  try {
    const res = await fetch('/gen_topo_from_dialogue', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        transcript,
        context: contextText || '',
        existing_nodes: existing,
      }),
    });
    if (!res.ok) {
      console.warn('[动态拓扑] 后端响应非 200:', res.status);
      return;
    }
    const json = await res.json();
    if (json.error) {
      console.warn('[动态拓扑] 后端错误:', json.error);
      return;
    }
    const newNodes = json.new_nodes || [];
    const newEdges = json.new_edges || [];
    if (!newNodes.length && !newEdges.length) {
      console.log('[动态拓扑] 本轮无新概念可提炼');
      return;
    }
    console.log(`[动态拓扑] +${newNodes.length} 节点, +${newEdges.length} 边`);
    mergeTopology(newNodes, newEdges);
  } catch (e) {
    console.error('[动态拓扑] 异常:', e);
  }
}

/**
 * V4 高级模式：点击节点 → 围绕该节点扩展 2-3 子节点
 */
async function expandNode(nodeEl) {
  if (!nodeEl) return;
  const nodeId = nodeEl.dataset.nodeId;
  if (!nodeId) return;

  // 通过 id 找 label
  const data = getState('topoData') || { nodes: [], edges: [] };
  const node = (data.nodes || []).find(n => n.id === nodeId);
  if (!node) return;

  // 已经在加载中？避免重复请求
  if (nodeEl.classList.contains('v4-expanding')) return;
  nodeEl.classList.add('v4-expanding');

  // 取最近对话上下文（用于让子节点贴近正在聊的内容）
  const recent = (getState('recentTranscripts') || []).slice(-6).join(' ');
  const existing = (data.nodes || []).map(n => ({ id: n.id, label: n.label }));

  try {
    const res = await fetch('/expand_node', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        node_id: nodeId,
        node_label: node.label,
        context: recent,
        existing_nodes: existing,
      }),
    });
    if (!res.ok) {
      console.warn('[节点下钻] 后端响应非 200:', res.status);
      return;
    }
    const json = await res.json();
    if (json.error) {
      console.warn('[节点下钻] 后端错误:', json.error);
      return;
    }
    const newNodes = json.new_nodes || [];
    const newEdges = json.new_edges || [];
    if (!newNodes.length && !newEdges.length) {
      console.log('[节点下钻] 无新子节点');
      return;
    }
    console.log(`[节点下钻] ${node.label} → +${newNodes.length} 子节点`);
    mergeTopology(newNodes, newEdges);
  } catch (e) {
    console.error('[节点下钻] 异常:', e);
  } finally {
    // 重新查 DOM（renderTopology 后旧 nodeEl 已经被替换）
    const fresh = document.querySelector(`.topo-node[data-node-id="${nodeId}"]`);
    if (fresh) fresh.classList.remove('v4-expanding');
    if (nodeEl !== fresh && nodeEl.classList) nodeEl.classList.remove('v4-expanding');
  }
}

/**
 * 注入 V4 节点下钻所需的 CSS（loading 脉冲 + 可点击光标）
 */
function _injectAdvancedStyles() {
  if (document.getElementById('v4-topo-style')) return;
  const css = `
.topo-node.v4-clickable { cursor: pointer; }
.topo-node.v4-clickable:hover { transform: translate(-50%, -50%) scale(1.08); transition: transform 0.2s ease; }
.topo-node.v4-expanding {
  animation: v4-topo-pulse 0.9s ease-in-out infinite;
  pointer-events: none;
}
@keyframes v4-topo-pulse {
  0%, 100% { opacity: 1; box-shadow: 0 0 0 0 rgba(200, 168, 130, 0.6); }
  50%      { opacity: 0.6; box-shadow: 0 0 0 12px rgba(200, 168, 130, 0); }
}
  `.trim();
  const style = document.createElement('style');
  style.id = 'v4-topo-style';
  style.textContent = css;
  document.head.appendChild(style);
}

/**
 * 给 canvas 挂 click 委托（仅一次），响应节点点击
 */
function _bindNodeClickDelegation() {
  const canvas = document.getElementById('topoCanvas');
  if (!canvas || canvas.dataset.v4ClickBound === '1') return;
  canvas.dataset.v4ClickBound = '1';
  canvas.addEventListener('click', (e) => {
    if (!getState('advancedMode')) return;
    // 严格沿用「什么都不动」原则：仅 chat 模式下解锁点击下钻，教师模式保持 v3 行为
    if (getState('systemMode') !== 'chat') return;
    const nodeEl = e.target.closest('.topo-node');
    if (!nodeEl) return;
    e.stopPropagation();
    expandNode(nodeEl);
  });
}

/**
 * 在 advancedMode + chat 下给已渲染的节点加 v4-clickable 类（mergeTopology 后调用）
 */
function _markNodesClickable() {
  if (!getState('advancedMode')) return;
  if (getState('systemMode') !== 'chat') return;
  const canvas = document.getElementById('topoCanvas');
  if (!canvas) return;
  canvas.querySelectorAll('.topo-node').forEach(el => el.classList.add('v4-clickable'));
}

/**
 * 当 advancedMode + chat 模式时，让 topoArea 露出 + 设置初始提示
 * 关闭高级模式或离开 chat 时由 toolbar.setSystemMode 接管显示控制
 */
function _syncTopoAreaForChat() {
  const advanced = getState('advancedMode');
  const sysMode = getState('systemMode');
  const topoArea = document.getElementById('topoArea');
  if (!topoArea) return;
  if (advanced && sysMode === 'chat') {
    topoArea.classList.add('visible');
    if (!getState('topoData') || !(getState('topoData').nodes || []).length) {
      const empty = document.getElementById('topoEmpty');
      if (empty) empty.textContent = '开始对话后画出思维导图';
    }
  }
}

// ===== 模块初始化 =====
export function init() {
  // 监听外部事件：生成拓扑图
  on('topology:generate', () => generateTopology());

  // 监听外部事件：高亮节点
  on('topology:highlight', (data) => {
    if (data && data.text) highlightTopoByContent(data.text);
  });

  // 监听大纲变化时刷新拓扑图（教师模式下）
  let topoRefreshTimer = null;
  on('state:outlineItems', () => {
    if (getState('systemMode') === 'teacher' && getState('outlineItems').length > 0) {
      clearTimeout(topoRefreshTimer);
      topoRefreshTimer = setTimeout(() => {
        if (getState('systemMode') === 'teacher') generateTopology();
      }, 1500);
    }
  });

  // V4 高级模式：聊天洞察事件触发动态拓扑增量更新
  on('ai:generateChatInsight', ({ transcript, contextText }) => {
    if (!getState('advancedMode')) return;
    if (getState('systemMode') !== 'chat') return;
    genTopologyFromDialogue(transcript, contextText);
  });

  // V4 高级模式：开关或系统模式切换时同步 topoArea 可见性
  // 用微任务延后到 toolbar.setSystemMode 的同步 DOM 操作之后，避免被它覆盖移除 visible 类
  on('state:advancedMode', () => setTimeout(_syncTopoAreaForChat, 0));
  on('state:systemMode', () => setTimeout(_syncTopoAreaForChat, 0));

  // V4 高级模式：注入样式 + 节点点击委托（仅在 advancedMode + chat 下激活）
  _injectAdvancedStyles();
  _bindNodeClickDelegation();

  // 首次同步（覆盖刷新页面后已开高级模式 + 聊天的场景）
  setTimeout(_syncTopoAreaForChat, 0);

  console.log('[topology] 模块初始化完成');
}
