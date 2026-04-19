/**
 * 远控 SSE + 弹幕模块 (T14)
 * 职责：建立 SSE 连接订阅远控指令、处理各类命令分发、弹幕浮动显示
 * 注意：跨模块调用通过 emit 事件解耦，不直接 import 其他模块函数
 */
import { state, on, emit, getState, setState, API } from '../store.js';

// ===== 建立 SSE 连接订阅 /api/commands =====
export function connectRemoteSSE() {
  const existing = getState('remoteSSE');
  if (existing) { try { existing.close(); } catch (e) {} }

  const es = new EventSource(API.LLM_BASE + '/commands');
  setState('remoteSSE', es, true);

  es.onopen = () => {
    console.log('[远控] SSE 已连接');
  };

  es.onmessage = (ev) => {
    try {
      const msg = JSON.parse(ev.data);
      handleRemoteCmd(msg);
    } catch (e) {
      // 心跳或非JSON忽略
    }
  };

  es.onerror = () => {
    console.log('[远控] SSE 断开，5秒后重连');
    es.close();
    setTimeout(connectRemoteSSE, 5000);
  };
}

// ===== 处理远控指令 =====
function handleRemoteCmd(msg) {
  const type = msg.type;
  const data = msg.data || {};
  console.log('[远控] 收到指令:', type, data);

  switch (type) {
    case 'connected':
      // 初始连接，可用 msg.session 同步状态
      break;

    case 'session_start':
      // 重置UI，开始新会话
      setState('outlineItems', []);
      setState('outlineIndex', -1);
      emit('outline:render');
      if (data.system_mode && data.system_mode !== getState('systemMode')) {
        emit('toolbar:setSystemMode', { mode: data.system_mode });
      }
      break;

    case 'outline_set':
      // 龙虾发来结构化提纲 → 加载到大纲
      if (data.sections && data.sections.length > 0) {
        // 清空旧大纲
        const items = [];
        // 将 sections 映射为大纲条目
        data.sections.forEach((sec, i) => {
          items.push(sec.title || `段落${i + 1}`);
        });
        setState('outlineItems', items);
        // 存储完整提纲供后续使用
        window._remoteOutline = data;
        // 渲染并跳到第一页
        setState('outlineIndex', 0);
        emit('outline:render');

        // 如果有知识库内容，填入 sections 的 bullets
        if (data.sections[0] && data.sections[0].bullets) {
          const kb = document.getElementById('knowledge') || document.getElementById('knowledgeArea');
          if (kb && !kb.value.trim()) {
            const allBullets = data.sections.flatMap(s => s.bullets || []);
            kb.value = allBullets.join('\n');
          }
        }

        // 通知预生成
        emit('meme:pregenStandby');
        emit('meme:pregenForTitle');
        // 自动朗读第一页演讲稿
        emit('tts:autoSpeak', { index: 0 });
      }
      break;

    case 'slide_goto':
      // 跳转到指定页
      if (typeof data.index === 'number') {
        const items = getState('outlineItems');
        if (data.index >= 0 && data.index < items.length) {
          emit('outline:goto', { index: data.index });
        }
      }
      break;

    case 'mode_set':
      // 切换模式
      if (data.system_mode && data.system_mode !== getState('systemMode')) {
        emit('toolbar:setSystemMode', { mode: data.system_mode });
      }
      if (data.tone) {
        emit('toolbar:setTone', { tone: data.tone });
      }
      if (data.provider) {
        setState('currentProvider', data.provider);
      }
      break;

    case 'speak':
      // 触发 TTS
      if (data.text) {
        // 显示在 AI 区域
        const aiText = document.getElementById('ai-text');
        if (aiText) {
          aiText.innerHTML = `<span style="opacity:0;animation:fadeUp 0.3s forwards">${data.text}</span>`;
        }
        emit('tts:speakText', { text: data.text });
      }
      break;

    case 'interrupt':
      // 中断 — 停止 TTS
      emit('tts:interrupt');
      break;

    case 'danmaku':
      // 显示弹幕（右下角浮动，3秒消失）
      showDanmaku(data);
      break;
  }
}

// ===== 弹幕浮动动画显示 =====
export function showDanmaku(dm) {
  let container = document.getElementById('danmaku-overlay');
  if (!container) {
    container = document.createElement('div');
    container.id = 'danmaku-overlay';
    container.style.cssText = 'position:fixed;bottom:80px;right:24px;z-index:200;display:flex;flex-direction:column-reverse;gap:6px;max-height:200px;overflow:hidden;pointer-events:none;';
    document.body.appendChild(container);
  }

  const el = document.createElement('div');
  el.style.cssText = 'font-size:0.75rem;color:rgba(250,250,250,0.7);background:rgba(30,30,30,0.85);padding:4px 12px;border-radius:12px;border:1px solid rgba(200,168,130,0.15);white-space:nowrap;opacity:0;transform:translateX(20px);transition:all 0.3s;';
  el.textContent = `${dm.user || '匿名'}: ${dm.text || ''}`;
  container.prepend(el);

  requestAnimationFrame(() => {
    el.style.opacity = '1';
    el.style.transform = 'translateX(0)';
  });

  setTimeout(() => {
    el.style.opacity = '0';
    el.style.transform = 'translateX(-20px)';
    setTimeout(() => el.remove(), 300);
  }, 4000);

  // 最多保留6条
  while (container.children.length > 6) {
    container.lastChild.remove();
  }
}

// ===== 模块初始化 =====
export function init() {
  // 自动连接远控 SSE
  connectRemoteSSE();

  // 监听外部事件：发送弹幕
  on('remote:danmaku', (data) => showDanmaku(data));

  console.log('[remote] 模块初始化完成');
}
