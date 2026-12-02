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

// ===== 模块初始化 =====
export function init() {
  // 监听外部事件：生成拓扑图
  on('topology:generate', () => generateTopology());

  // 监听外部事件：高亮节点
  on('topology:highlight', (data) => {
    if (data && data.text) highlightTopoByContent(data.text);
  });

  // 监听大纲变化时刷新拓扑图（教师 / 对话 模式下）
  let topoRefreshTimer = null;
  on('state:outlineItems', () => {
    const m = getState('systemMode');
    if ((m === 'teacher' || m === 'chat') && getState('outlineItems').length > 0) {
      clearTimeout(topoRefreshTimer);
      topoRefreshTimer = setTimeout(() => {
        const mm = getState('systemMode');
        if (mm === 'teacher' || mm === 'chat') generateTopology();
      }, 1500);
    }
  });

  // ===== 节点点击 → 焦点 + 呼吸 + 派 ai 生成事件 =====
  const canvas = document.getElementById('topoCanvas');
  if (canvas) {
    canvas.addEventListener('click', (e) => {
      const node = e.target.closest('.topo-node');
      if (!node) return;
      const nid = node.dataset.nodeId;
      const topoData = getState('topoData');
      if (!topoData || !topoData.nodes) return;
      const meta = topoData.nodes.find(n => String(n.id) === String(nid));
      if (!meta) return;

      // 切换 focused 状态：再次点同一节点则取消
      const cur = getState('topoFocusedNode');
      const newFocus = (cur === nid) ? '' : nid;
      setState('topoFocusedNode', newFocus, true);
      setState('focusTag', newFocus ? meta.label : '', true);

      // UI：清掉旧 focused，加新 focused
      canvas.querySelectorAll('.topo-node.focused').forEach(el => el.classList.remove('focused'));
      if (newFocus) node.classList.add('focused');

      console.log(`[拓扑] 节点焦点 → ${newFocus ? meta.label : '(取消)'}`);

      // 派事件给 ai-generator：用焦点 tag 重新生成补充内容
      if (newFocus) {
        emit('topology:nodeClicked', { nodeId: nid, label: meta.label });
      }
    });
  }

  console.log('[topology] 模块初始化完成');
}
