/**
 * v4-bridge 入口
 *  - 主题切换 (arch / term / split) + localStorage 持久化
 *  - 初始化 bridge.js
 */
import { initBridge } from './bridge.js';
import { initVoice, asrAvailable, ttsAvailable } from './voice.js';

// === 主题切换 ===
const root = document.documentElement;
const savedTheme = localStorage.getItem('bridge_theme') || 'arch';
root.setAttribute('data-theme', savedTheme);

const themeBtns = document.querySelectorAll('.theme-switch button');
themeBtns.forEach(b => {
  b.classList.toggle('active', b.dataset.t === savedTheme);
  b.addEventListener('click', () => {
    const t = b.dataset.t;
    root.setAttribute('data-theme', t);
    localStorage.setItem('bridge_theme', t);
    themeBtns.forEach(b2 => b2.classList.toggle('active', b2.dataset.t === t));
    console.log('[theme]', t);
  });
});

// === 初始化语音（ASR + TTS）===
initVoice();
console.log('[voice] ASR=', asrAvailable() ? 'ok' : '不支持', '· TTS=', ttsAvailable() ? 'ok' : '不支持');

// === 初始化交互 ===
initBridge();
console.log('桥接管家就绪 · 端口 5373 → 后端 8298');
