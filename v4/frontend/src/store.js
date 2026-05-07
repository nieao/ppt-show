// 全局状态管理 — 发布订阅 EventBus + 集中状态
// 从 test_full.html 提取的所有全局变量，集中管理

// ===== 服务地址 =====
export const API = {
  LLM: '/generate',           // 通过 vite proxy → localhost:8198
  LLM_BASE: '/api',           // LLM 服务基地址（proxy）
  ASR: 'http://localhost:8199',
  TTS: '/speak',              // 通过 vite proxy
  HEALTH_ASR: 'http://localhost:8199/health',
  HEALTH_LLM: '/health',      // 通过 vite proxy
  GEN_IMAGE: '/gen_image',
  GEN_IMAGE_STATUS: '/gen_image_status',  // + /${promptId}
  HOTWORDS: 'http://localhost:8199/hotwords',
  TRANSCRIBE: 'http://localhost:8199/transcribe_wav',
  SUMMARIZE: '/summarize',
  TELEPROMPTER_SYNC: '/api/teleprompter/sync',
};

// ===== 全局状态 =====
const state = {
  // --- 大纲 ---
  outlineItems: [],
  outlineIndex: -1,
  generateCount: 0,
  autoTitles: new Set(),
  titleTranscripts: {},      // { "标题": ["转写1", "转写2", ...] }
  titleContents: {},         // { "标题": ["AI内容1", ...] }

  // --- 系统模式 ---
  systemMode: 'speech',      // speech | teacher | chat
  currentTone: 'easy',       // pro | easy | meme | roast
  currentProvider: 'cloud',  // local | cloud (legacy)
  llmProvider: 'claude-cli', // claude-cli | codex-cli | openai-web | openai | deepseek | ollama | mock
  imageEngine: 'comfyui',    // comfyui | qwen | nanobanana2
  currentMode: 'quote',      // quote | example | explain | summary（AI 模式切换点）
  currentLevel: 4,           // 难度级别 1-7，默认4（初中）
  rightExpanded: false,      // 右栏是否展开
  advancedMode: false,       // V4 高级模式（开启后解锁动态思维导图 / 节点点击下钻 / 参考内容 150 字）

  // --- 录音 / ASR ---
  asrEnabled: false,
  recording: false,
  timerInterval: null,
  startTime: 0,
  isSpeaking: false,
  silenceStart: 0,
  speechStart: 0,
  aStream: null,             // MediaStream
  aCtx: null,                // AudioContext
  workletNode: null,
  analyserNode: null,
  preBuffer: [],             // 前置环形缓冲（0.5s）
  speechBuffer: [],          // 当前语音段 PCM
  nativeSampleRate: 48000,

  // --- 转写累积（借鉴 Pipecat 句子级缓冲） ---
  transcriptAccum: [],       // 累积的转写片段
  lastTranscriptTime: 0,     // 上次收到转写的时间
  lastLLMTriggerTime: 0,     // 上次触发 LLM 的时间
  accumTimer: null,          // 累积超时定时器
  recentTranscripts: [],     // 最近 N 条转写（上下文窗口）

  // --- TTS 语音播放 ---
  ttsEnabled: true,          // 默认开启朗读
  ttsQueue: [],
  ttsSpeaking: false,
  autoSpeakMode: true,       // 连续演讲模式：一页读完自动翻下一页
  audioUnlocked: false,
  audioCtxTTS: null,
  currentAudio: null,        // 当前播放的 Audio 元素

  // --- 梗图 ---
  memeItems: [],             // [{quote, prompt, imageUrl, transcript, title, cardIdx, status}]
  memeMode: 'batch',         // batch | realtime（从 localStorage 恢复）
  comfyuiAvailable: false,
  pregenRunning: false,

  // --- AI 卡片 ---
  aiCards: [],
  lastWasBr: false,
  mcCount: 0,

  // --- 备选内容预生成 ---
  standbyCache: {},
  standbyGenerating: new Set(),

  // --- 演讲稿缓存（独立于 standbyCache） ---
  speechCache: {},
  speechGenerating: new Set(),

  // --- 幻灯片 ---
  ssCurrentIdx: 0,

  // --- 热词/项目 ---
  projects: {},
  curProj: '',

  // --- 知识拓扑图 ---
  topoData: null,            // {nodes:[], edges:[]}
  topoHighlightedNodes: new Set(),
  topoVisitedNodes: new Set(),
  topoPositions: null,
  topoRendered: false,

  // --- Demo / PlaybackEngine ---
  demoRunning: false,
  pendingDemoType: null,     // 'speech' | 'teacher' | 'science'
  topicExpanding: false,

  // --- 聊天模式 ---
  chatInsightCount: 0,

  // --- 提词器 ---
  lastAIContent: '',

  // --- 远控 ---
  remoteSSE: null,

  // --- V4 主动 Agent 管家 ---
  stewardProjects: [],       // [{id, name, path, description, ...}]
};

// ===== VAD 参数常量（借鉴 RealtimeSTT） =====
export const VAD = {
  RMS_THRESHOLD: 0.015,      // RMS 能量阈值
  SILENCE_MS: 800,           // 静默切段时间
  MIN_SPEECH_MS: 400,        // 最短语音段
  MAX_SPEECH_MS: 15000,      // 最长语音段
  PRE_BUFFER_DURATION: 0.5,  // 前置缓冲秒数
};

// ===== 转写累积参数（借鉴 Pipecat） =====
export const ACCUM = {
  MIN_CHARS: 25,             // 累积至少 N 字才触发 LLM
  MAX_WAIT_MS: 6000,         // 最长等待时间
  IDLE_MS: 3000,             // 连续 N 秒无新转写，触发 LLM
};

// ===== 风格图标 =====
export const TONE_ICONS = { pro: '◆', easy: '●', meme: '★', roast: '▲' };
export const TONE_ICONS_OFF = { pro: '◇', easy: '○', meme: '☆', roast: '△' };

// ===== 模式-语气映射 =====
export const MODE_TONE_MAP = { quote: 'easy', example: 'meme', explain: 'pro', summary: 'roast' };

// ===== 教师模式配置 =====
export const TEACHER_MODES = [
  { mode: 'example', tone: 'teach_example', label: '范例', color: '#82b8c8' },
  { mode: 'quote',   tone: 'teach_quote',   label: '金句', color: '#c8a882' },
  { mode: 'explain', tone: 'teach_script',  label: '讲稿', color: '#a8c882' },
  { mode: 'summary', tone: 'teach_quiz',    label: '测验', color: '#c882a8' },
];

// ===== 演讲模式配置 =====
export const SPEECH_MODES = [
  { mode: 'quote',   tone: 'easy',  label: '金句', color: '#c8a882' },
  { mode: 'example', tone: 'meme',  label: '举例', color: '#82b8c8' },
  { mode: 'explain', tone: 'pro',   label: '解释', color: '#a8c882' },
  { mode: 'summary', tone: 'roast', label: '汇总', color: '#c882a8' },
];

// ===== 聊天模式配置 =====
export const CHAT_MODES = [
  { mode: 'quote',   tone: 'chat_data',    label: '数据', color: '#c8a882' },
  { mode: 'example', tone: 'chat_expand',  label: '延展', color: '#82b8c8' },
  { mode: 'explain', tone: 'chat_counter', label: '反驳', color: '#a8c882' },
  { mode: 'summary', tone: 'chat_action',  label: '行动', color: '#c882a8' },
];

// ===== 聊天模式标签映射 =====
export const CHAT_TAG_MAP = {
  chat_data:    '数据佐证',
  chat_expand:  '话题延展',
  chat_counter: '优雅反驳',
  chat_action:  '行动建议',
};

// ===== 聊天 Demo 语气序列 =====
export const CHAT_DEMO_TONE_SEQUENCE = ['chat_data', 'chat_expand', 'chat_counter', 'chat_action'];

// ===== 导出敏感词过滤 =====
export const EXPORT_FILTER_WORDS = [
  /INSTRUCTION:.*$/gim, /Output ONLY.*$/gim, /NO emoji.*$/gim,
  /system[_\s]?prompt/gi, /请严格按.*?JSON.*$/gim,
  /\bollama\b/gi, /\bComfyUI\b/gi, /\bclaude\b/gi, /\bqwen\b/gi, /\bFlux\b/gi,
  /localhost:\d+/g, /https?:\/\/\S+/g, /api[_\s]?key/gi, /prompt_id/gi,
  /checkpoint/gi, /workflow/gi, /max_tokens/gi, /temperature/gi,
  /num_predict/gi, /system_mode/gi, /\bprovider\b/gi,
];

// ===== AI 生成辅助常量 =====
export const SC = '零一二三四五六七八九十百千万亿天地人和的是在不了有大这主中上为们到说时要就出会也你对生能而子那得于着下自之年过发后作里用道行所然家种事成方多经么去法学如都同现当没动面起看';
export const FALLBACK_TIMEOUT = 3000;

// ===== EventBus =====
const listeners = new Map();

/**
 * 订阅事件
 * @param {string} event - 事件名称
 * @param {Function} fn - 回调函数
 */
export function on(event, fn) {
  if (!listeners.has(event)) {
    listeners.set(event, []);
  }
  listeners.get(event).push(fn);
}

/**
 * 取消订阅
 * @param {string} event - 事件名称
 * @param {Function} fn - 要移除的回调函数
 */
export function off(event, fn) {
  if (!listeners.has(event)) return;
  const fns = listeners.get(event).filter((f) => f !== fn);
  listeners.set(event, fns);
}

/**
 * 触发事件
 * @param {string} event - 事件名称
 * @param {*} data - 传递的数据
 */
export function emit(event, data) {
  if (!listeners.has(event)) return;
  for (const fn of listeners.get(event)) {
    fn(data);
  }
}

/**
 * 读取状态
 * @param {string} key - 状态键名
 * @returns {*} 状态值
 */
export function getState(key) {
  return state[key];
}

/**
 * 写入状态并自动触发对应事件
 * @param {string} key - 状态键名
 * @param {*} value - 新值
 * @param {boolean} silent - 是否静默（不触发事件）
 */
export function setState(key, value, silent = false) {
  state[key] = value;
  if (!silent) emit('state:' + key, value);
}

// ===== 初始化：从 localStorage 恢复持久状态 =====
function _initFromStorage() {
  // 热词项目
  try {
    state.projects = JSON.parse(localStorage.getItem('asr_projects') || '{}');
  } catch { state.projects = {}; }
  state.curProj = localStorage.getItem('asr_cur_proj') || '';
  if (!state.curProj || !state.projects[state.curProj]) {
    if (!Object.keys(state.projects).length) {
      state.projects['default'] = [];
      state.curProj = 'default';
    } else {
      state.curProj = Object.keys(state.projects)[0];
    }
  }

  // 梗图模式
  state.memeMode = localStorage.getItem('memeMode') || 'batch';

  // LLM provider + 图片引擎（持久化用户选择）
  state.llmProvider = localStorage.getItem('llmProvider') || 'claude-cli';
  state.imageEngine = localStorage.getItem('imageEngine') || 'comfyui';

  // V4 高级模式（持久化，默认关闭）
  state.advancedMode = localStorage.getItem('v4_advanced_mode') === 'true';
}

_initFromStorage();

// named export（模块用 import { state } 语法）+ default export（兼容）
export { state };
export default state;
