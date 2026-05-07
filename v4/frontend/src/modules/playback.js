/**
 * PlaybackEngine 状态机 + Demo 模块 (T10)
 * 职责：状态机驱动的队列播放（idle → playing → paused → complete）
 *       演讲/教师/聊天三种模式的 Demo 数据和运行函数
 *       播放控制条悬停唤醒
 */
import { state, on, emit, getState, setState, API,
  TEACHER_MODES, SPEECH_MODES, CHAT_MODES, CHAT_DEMO_TONE_SEQUENCE } from '../store.js';

// ===== 工具函数 =====
function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

// ===== PlaybackEngine 状态机 =====
// 状态：idle → playing → paused → complete
// 将 Demo 的 setTimeout 链改为事件驱动的队列播放
export class PlaybackEngine {
  constructor() {
    this.state = 'idle';       // idle | playing | paused | complete
    this.sections = [];        // [{setup, lines, tone, level, mode, ...}]
    this.sectionIndex = -1;
    this.lineIndex = 0;
    this.batch = [];
    this._aborted = false;
    this._pauseResolve = null; // pause 时用的 Promise resolve
    this._sleepTimer = null;
    this._onComplete = null;
    this.mode = 'speech';      // speech | teacher | chat
  }

  // 构建段落播放队列（演讲/教师模式通用）
  static buildSections(config) {
    // config: { outline, transcripts, tones, levels, mode, knowledge }
    const sections = [];
    const outline = config.outline || [];
    const transcripts = config.transcripts || [];
    const tones = config.tones || [];
    const levels = config.levels || [];
    const mode = config.mode || 'speech';

    for (let i = 0; i < outline.length; i++) {
      sections.push({
        title: outline[i],
        lines: transcripts[i] || [],
        tone: tones[i] || (mode === 'teacher' ? 'teach_example' : 'easy'),
        level: levels[i] || 4,
        mode,
      });
    }
    return sections;
  }

  // 构建聊天模式播放队列
  static buildChatSections(config) {
    // config: { title, dialogue, tones }
    // 聊天模式按每 3 条对话分为一个 section
    const dialogue = config.dialogue || [];
    const tones = config.tones || CHAT_DEMO_TONE_SEQUENCE;
    const sections = [];
    let batch = [];
    let toneIdx = 0;

    for (let i = 0; i < dialogue.length; i++) {
      batch.push(dialogue[i]);
      if (batch.length >= 3 || i === dialogue.length - 1) {
        sections.push({
          title: config.title || '话题讨论',
          messages: [...batch],
          tone: tones[toneIdx % tones.length],
          mode: 'chat',
        });
        toneIdx++;
        batch = [];
      }
    }
    return sections;
  }

  // 启动播放
  async start(sections, opts = {}) {
    if (this.state === 'playing') return;

    this.sections = sections;
    this.sectionIndex = 0;
    this.lineIndex = 0;
    this.batch = [];
    this._aborted = false;
    this.state = 'playing';
    this.mode = opts.mode || (sections[0] && sections[0].mode) || 'speech';
    this._onComplete = opts.onComplete || null;

    setState('demoRunning', true);
    this._showBar();
    this._updateUI();

    console.log(`[播放] 启动 ${this.mode} 模式, ${sections.length} 段`);

    try {
      if (this.mode === 'chat') {
        await this._playChatSections();
      } else {
        await this._playSections();
      }
    } catch (e) {
      if (!this._aborted) console.error('[播放] 异常:', e);
    }

    if (!this._aborted) {
      this.state = 'complete';
      this._updateUI();
      console.log('[播放] 全部播放完成');
      // 5秒后自动打开梗图墙
      await this._sleep(5000);
      const memeItems = getState('memeItems');
      if (this.mode !== 'chat' && memeItems.some(m => m.status === 'done')) {
        emit('meme:openGallery');
      }
    }

    setState('demoRunning', false);
    if (this._onComplete) this._onComplete();
  }

  // 演讲/教师模式：逐段播放
  async _playSections() {
    for (let s = this.sectionIndex; s < this.sections.length; s++) {
      if (this._aborted) return;
      this.sectionIndex = s;
      this.lineIndex = 0;
      this.batch = [];
      this._updateUI();

      const sec = this.sections[s];
      // 通过事件驱动翻页
      emit('outline:goto', s);

      // 设置 tone 和 mode
      if (sec.mode === 'teacher') {
        const found = TEACHER_MODES.find(m => m.tone === sec.tone);
        if (found) emit('toolbar:setMode', found.mode);
        emit('toolbar:setLevel', sec.level);
      } else {
        const toneToMode = { easy: 'quote', meme: 'example', pro: 'explain', roast: 'summary' };
        emit('toolbar:setMode', toneToMode[sec.tone] || 'quote');
      }

      console.log(`[播放] 第 ${s+1}/${this.sections.length} 段: ${sec.title} (${sec.tone})`);

      // 拓扑图高亮当前段对应的知识节点（用段标题 + 前几句讲稿作匹配语料）
      const highlightText = sec.title + ' ' + (sec.lines || []).slice(0, 4).join(' ');
      emit('topology:highlight', { text: highlightText });

      // 初始化标题记录
      const titleTranscripts = getState('titleTranscripts');
      if (!titleTranscripts[sec.title]) titleTranscripts[sec.title] = [];

      // 逐句播放
      for (let i = 0; i < sec.lines.length; i++) {
        if (this._aborted) return;
        await this._checkPause();
        this.lineIndex = i;

        const line = sec.lines[i];
        this.batch.push(line);

        // TTS 模式：音频驱动字幕（tts:line-start 事件自动 addTLine）；非 TTS 模式：手动加字幕
        if (getState('ttsEnabled')) {
          emit('tts:speak', line);
          // 等 TTS 队列把当前句播出去：队列减少到 ≤1 即推进下一句（留 1 预加载）
          await this._waitTTSAdvance();
        } else {
          emit('recorder:addTLine', line);
          await this._sleep(line.length * 160 + 400 + Math.random() * 600);
        }

        // 每 5-6 句或最后一句触发 AI 生成
        const batchSize = sec.mode === 'teacher' ? 5 : 6;
        if (this.batch.length >= batchSize || i === sec.lines.length - 1) {
          const batchText = this.batch.join('');
          const recentTranscripts = getState('recentTranscripts');
          const contextText = recentTranscripts.slice(0, -this.batch.length).join(' ');
          titleTranscripts[sec.title].push(batchText);
          recentTranscripts.push(...this.batch);
          if (recentTranscripts.length > 8) recentTranscripts.splice(0, recentTranscripts.length - 8);
          this.batch = [];

          await this._checkPause();
          if (this._aborted) return;
          emit('ai:generate', { transcript: batchText, contextText });
          await this._sleep(1500);
        }
      }

      // 段间停顿
      await this._sleep(2000);
      if (s < this.sections.length - 1) await this._sleep(1500);
    }
  }

  // 聊天模式：逐组播放
  async _playChatSections() {
    const allHistory = [];

    for (let s = this.sectionIndex; s < this.sections.length; s++) {
      if (this._aborted) return;
      this.sectionIndex = s;
      this._updateUI();

      const sec = this.sections[s];

      // 切换 tone
      const found = CHAT_MODES.find(m => m.tone === sec.tone);
      if (found) emit('toolbar:setMode', found.mode);

      // 播放本组对话
      for (const msg of sec.messages) {
        if (this._aborted) return;
        await this._checkPause();

        const displayText = `${msg.speaker === 'A' ? '甲' : '乙'}：${msg.text}`;
        emit('recorder:addChatBubble', { speaker: msg.speaker, text: msg.text });
        allHistory.push(displayText);

        await this._sleep(msg.text.length * 100 + 500 + Math.random() * 600);
      }

      // 触发 AI 洞察
      await this._checkPause();
      if (this._aborted) return;

      const batchText = sec.messages.map(m => `${m.speaker === 'A' ? '甲' : '乙'}：${m.text}`).join('\n');
      const contextText = allHistory.slice(0, -sec.messages.length).join('\n');
      emit('ai:generateChatInsight', { transcript: batchText, contextText });
      await this._sleep(2000);
    }
  }

  // 暂停/恢复切换
  togglePause() {
    if (this.state === 'playing') {
      this.state = 'paused';
      // 暂停 TTS
      const audio = getState('currentAudio');
      if (audio) audio.pause();
      this._updateUI();
      console.log('[播放] 已暂停');
    } else if (this.state === 'paused') {
      this.state = 'playing';
      // 恢复 TTS
      const audio = getState('currentAudio');
      if (audio) audio.play();
      // 恢复等待中的 _checkPause
      if (this._pauseResolve) {
        this._pauseResolve();
        this._pauseResolve = null;
      }
      this._updateUI();
      console.log('[播放] 已恢复');
    }
  }

  // 跳转到指定段
  async goto(index) {
    if (index < 0 || index >= this.sections.length) return;
    if (this.state === 'idle' || this.state === 'complete') return;

    // 停止当前播放
    this._aborted = true;
    if (this._sleepTimer) { clearTimeout(this._sleepTimer); this._sleepTimer = null; }
    if (this._pauseResolve) { this._pauseResolve(); this._pauseResolve = null; }
    // 清空 TTS 队列
    emit('tts:clearQueue');
    const audio = getState('currentAudio');
    if (audio) { audio.pause(); setState('currentAudio', null); }
    setState('ttsSpeaking', false);

    // 短暂等待异步清理
    await sleep(100);

    // 重启播放，从指定段开始
    this._aborted = false;
    this.sectionIndex = index;
    this.state = 'playing';
    this._updateUI();

    console.log(`[播放] 跳转到第 ${index + 1} 段`);

    try {
      if (this.mode === 'chat') {
        await this._playChatSections();
      } else {
        await this._playSections();
      }
    } catch (e) {
      if (!this._aborted) console.error('[播放] 跳转异常:', e);
    }

    if (!this._aborted) {
      this.state = 'complete';
      this._updateUI();
      setState('demoRunning', false);
    }
  }

  // 停止播放
  stop() {
    this._aborted = true;
    this.state = 'idle';
    if (this._sleepTimer) { clearTimeout(this._sleepTimer); this._sleepTimer = null; }
    if (this._pauseResolve) { this._pauseResolve(); this._pauseResolve = null; }
    // 清空 TTS
    emit('tts:clearQueue');
    const audio = getState('currentAudio');
    if (audio) { audio.pause(); setState('currentAudio', null); }
    setState('ttsSpeaking', false);

    setState('demoRunning', false);
    this._hideBar();
    this._updateUI();
    console.log('[播放] 已停止');
  }

  // 可暂停的 sleep
  _sleep(ms) {
    if (this._aborted) return Promise.resolve();
    return new Promise(resolve => {
      this._sleepTimer = setTimeout(() => {
        this._sleepTimer = null;
        resolve();
      }, ms);
    });
  }

  // 暂停检查点：播放中遇到暂停时阻塞等待恢复
  _checkPause() {
    if (this.state !== 'paused') return Promise.resolve();
    return new Promise(resolve => {
      this._pauseResolve = resolve;
    });
  }

  // 等 TTS 队列消化到当前句基本播完（留 1 句作预加载缓冲）
  async _waitTTSAdvance() {
    const maxWait = 20000;  // 单句最多等 20s 防死等
    const start = Date.now();
    // 先给 TTS 一点时间开始入队
    await this._sleep(80);
    while (!this._aborted && Date.now() - start < maxWait) {
      const queue = getState('ttsQueue') || [];
      const speaking = getState('ttsSpeaking');
      // 队列 <= 1 且 speaking=true 说明当前句在播，下一句未开始 — 可以推进
      // speaking=false 且队列空说明没在播（可能加载失败或已播完）
      if (!speaking && queue.length === 0) return;
      if (queue.length <= 1 && speaking) return;
      await this._sleep(120);
    }
  }

  // 显示/隐藏播放控制条
  _showBar() {
    const bar = document.getElementById('playbackBar');
    const zone = document.getElementById('playbackHoverZone');
    if (bar) {
      bar.classList.add('visible');
      // 渲染段落进度点
      const dotsEl = document.getElementById('pbDots');
      if (dotsEl && this.sections.length > 0) {
        dotsEl.innerHTML = this.sections.map((_, i) => {
          const pct = this.sections.length <= 1 ? 50 : (i / (this.sections.length - 1)) * 100;
          return `<div class="pb-dot" style="position:absolute;left:${pct}%" data-idx="${i}"></div>`;
        }).join('');
        // 绑定点击事件
        dotsEl.querySelectorAll('.pb-dot').forEach(dot => {
          dot.addEventListener('click', () => {
            const idx = parseInt(dot.dataset.idx);
            playback.goto(idx);
          });
        });
      }
    }
    if (zone) zone.classList.add('active');
  }

  _hideBar() {
    const bar = document.getElementById('playbackBar');
    const zone = document.getElementById('playbackHoverZone');
    if (bar) bar.classList.remove('visible');
    if (zone) zone.classList.remove('active');
  }

  // 更新控制条 UI
  _updateUI() {
    const info = document.getElementById('pbInfo');
    const stateEl = document.getElementById('pbState');
    const fill = document.getElementById('pbFill');
    const toggle = document.getElementById('pbToggle');

    if (info) info.textContent = `${this.sectionIndex + 1} / ${this.sections.length}`;

    const stateMap = { idle: 'IDLE', playing: 'PLAYING', paused: 'PAUSED', complete: 'COMPLETE' };
    if (stateEl) stateEl.textContent = stateMap[this.state] || '';

    // 进度条
    if (fill && this.sections.length > 0) {
      const pct = ((this.sectionIndex + 1) / this.sections.length) * 100;
      fill.style.width = pct + '%';
    }

    // 进度点高亮
    document.querySelectorAll('.pb-dot').forEach(dot => {
      const idx = parseInt(dot.dataset.idx);
      dot.classList.toggle('done', idx < this.sectionIndex);
      dot.classList.toggle('active', idx === this.sectionIndex);
    });

    // 暂停/恢复按钮图标
    if (toggle) {
      toggle.innerHTML = this.state === 'paused' ? '&#9654;' : '&#10074;&#10074;';
      toggle.title = this.state === 'paused' ? '继续' : '暂停';
    }

    // 导航按钮禁用状态
    const prev = document.getElementById('pbPrev');
    const next = document.getElementById('pbNext');
    if (prev) prev.disabled = this.sectionIndex <= 0;
    if (next) next.disabled = this.sectionIndex >= this.sections.length - 1;
  }
}

// 全局播放引擎实例
export const playback = new PlaybackEngine();

// ===== 演讲模式 Demo 数据 =====
const DEMO_OUTLINE = [
  'OpenClaw 个人AI代理 — 本地优先的开源AI助手平台',
  'SOUL.md 人格定义 — 用自然语言定义AI性格',
  '记忆系统与向量检索 — sqlite-vec 语义记忆引擎',
  'AI安全与能力沙箱 — 授权边界与防越权设计',
  '多渠道集成 — Telegram/微信/Web 全覆盖',
  '模型选择策略 — Claude/GPT/本地模型灵活切换',
];

const DEMO_KNOWLEDGE = `OpenClaw 是一个开源的个人AI代理平台，核心理念是"本地优先"。
数据完全存储在用户设备上，不泄露到云端。支持 SOUL.md 人格定义机制，
让非技术用户通过自然语言定义AI人格。记忆系统采用 sqlite-vec 向量数据库，
实现低成本语义检索。安全设计包括能力沙箱、授权边界、防越权操作。
支持 Telegram、微信、Web 多渠道集成。模型选择策略灵活，
支持 Claude、GPT、Gemini、本地模型等多种后端。
技能系统支持 SKILL.md 定义，可以给代理安装各种能力插件。
定时任务调度让代理可以自主执行周期性工作。`;

// 每节的风格：演示风格切换效果
// easy=通俗 → meme=玩梗 → roast=吐槽 → pro=专业 → easy → meme
const DEMO_TONES = ['easy', 'easy', 'meme', 'roast', 'meme', 'easy'];

const DEMO_TRANSCRIPTS = [
  [
    '大家好 今天给大家介绍一个我最近一直在做的项目',
    '它叫OpenClaw 是一个开源的个人AI代理平台',
    '什么是个人AI代理呢',
    '简单来说 就是让每个人都能拥有自己的AI助手',
    '不是那种通用的ChatGPT 而是专属于你的',
    '它的核心理念是本地优先',
    '什么意思呢 就是你的数据完全在你自己的设备上',
    '不会泄露到任何云端服务器',
    '这一点在今天这个数据泄露频发的时代非常重要',
    '想象一下 你有一个只听你话的AI管家',
    '它了解你的习惯 知道你的偏好 但绝不会出卖你的隐私',
  ],
  [
    '接下来说说SOUL.md 这是OpenClaw最有创意的设计',
    '你可以通过一个叫SOUL.md的文件来定义代理的人格',
    '就像给AI写一份性格说明书',
    '比如你可以写 你是一个温柔但专业的助理',
    '遇到技术问题要耐心解释 不要用太多专业术语',
    '或者你也可以写 你是一个毒舌但有用的吐槽机器',
    '回答问题的时候顺便吐槽一下用户的愚蠢操作',
    '最关键的是 这个配置完全不需要写代码',
    '用自然语言写就行 就像写一封信一样',
    '你奶奶都能配置 只要她会打字',
    '这就是SOUL.md最厉害的地方 降低了AI定制的门槛',
  ],
  [
    '说到记忆系统 这是我个人觉得最有意思的部分',
    '代理能记住你之前说过的话 做过的事',
    '越用越懂你 就像一个认识你很多年的老朋友',
    '你跟它说过一次你不吃香菜 它就永远记住了',
    '下次帮你点外卖的时候自动避开',
    '底层用了sqlite-vec做向量检索',
    '什么是向量检索呢 简单说就是语义搜索',
    '它不是按关键词去匹配 而是真正理解你话的意思',
    '比如你说过不喜欢加班 它就知道你重视工作生活平衡',
    '成本很低 一个SQLite文件搞定所有记忆',
    '不需要装Redis 不需要装PostgreSQL',
    '单文件部署 拷贝到U盘就能带走你的AI记忆',
  ],
  [
    'AI安全这个话题其实很多人忽视了 但我认为它至关重要',
    '试想一下 你给了AI访问你电脑的权限',
    '如果它一不小心把你的工作文件全删了怎么办',
    '所以OpenClaw做了能力沙箱机制',
    '限制代理能做什么 不能做什么',
    '比如你不想让AI动你的银行账户',
    '那就在沙箱里把金融操作权限关掉 简单明了',
    '授权边界非常清晰 你说能做的才能做',
    '没有明确授权的操作 一律拒绝执行',
    '就像你给保姆一把钥匙 但只能开厨房的门',
    '这种设计让用户真正放心把事情交给AI',
    '安全感是用户愿意长期使用的前提 没有信任就没有一切',
  ],
  [
    '多渠道集成也是OpenClaw的一大亮点',
    '现在我们每天要用好多个软件 微信 钉钉 邮件 浏览器',
    '一个代理可以同时接入所有这些平台',
    'Telegram 微信 Web网页 甚至命令行都能用',
    '你在微信问它的问题 回家打开电脑也能接着聊',
    '因为记忆是共享的 跨平台同步',
    '不管你从哪个入口进来',
    '代理都知道你是谁 之前聊过什么 做过什么',
    '这种体验就像你有一个真正的私人助理',
    '不管你打电话还是发微信 他都在',
    '而且上下文完全连贯 不需要你重复任何信息',
  ],
  [
    '最后聊聊模型选择策略 这个也很关键',
    'OpenClaw不绑定任何一个AI模型',
    '你可以用Claude 也可以用GPT',
    '用Gemini也行 甚至可以跑本地的开源模型',
    '完全离线使用 飞机上都能用',
    '更聪明的是 它可以根据任务难度自动选模型',
    '简单的问题 比如帮你查个天气 用小模型就够了 又快又省钱',
    '复杂的任务 比如帮你写一份商业计划书 就自动切到大模型',
    '这种灵活性在市面上的产品里是很少见的',
    '大多数产品都把你锁死在一个模型上',
    'OpenClaw给你的是选择的自由',
    '我觉得这就是真正的AI民主化 让每个人都用得起用得好',
    '谢谢大家 欢迎去GitHub上给我们点个star',
  ],
];

// ===== 演讲模式 Demo =====
async function runDemo() {
  emit('toolbar:setSystemMode', 'speech');
  await sleep(500);

  setState('outlineItems', [...DEMO_OUTLINE]);
  setState('outlineIndex', 0);
  emit('outline:render');
  document.getElementById('knowledgeArea').value = DEMO_KNOWLEDGE;

  emit('drawer:syncHW');
  emit('meme:genFirst');
  await sleep(1000);

  const sections = PlaybackEngine.buildSections({
    outline: DEMO_OUTLINE,
    transcripts: DEMO_TRANSCRIPTS,
    tones: DEMO_TONES,
    mode: 'speech',
  });

  return playback.start(sections, { mode: 'speech' });
}

// ===== 教师模式演示数据 =====
const TEACHER_DEMO_OUTLINE = [
  '光合作用 — 光反应与暗反应的协同机制',
  '细胞呼吸 — 从糖酵解到氧化磷酸化',
  '能量转化与ATP — 生物界的能量货币循环',
];

const TEACHER_DEMO_KNOWLEDGE = `光合作用是植物利用光能将二氧化碳和水转化为有机物（葡萄糖）和氧气的过程。
发生在叶绿体中，包括光反应和暗反应两个阶段。
光反应在类囊体薄膜上进行水的光解和ATP合成。
暗反应在叶绿体基质中进行CO2固定和C3还原。
细胞呼吸是将有机物分解释放能量的过程，与光合作用互为逆过程。
包括糖酵解（细胞质基质）、柠檬酸循环（线粒体基质）和氧化磷酸化（线粒体内膜）三个阶段。
ATP是细胞的能量货币，由ADP和无机磷酸结合而成，水解时释放能量。
光合作用储能，细胞呼吸释能，二者构成生物界的能量循环。`;

// 教师模式四种tone循环
const TEACHER_DEMO_TONES = ['teach_example', 'teach_quiz', 'teach_script'];
// 教师模式级别递进
const TEACHER_DEMO_LEVELS = [3, 4, 5];

// ===== 小学科学范例（水的三态变化）=====
const SCIENCE_DEMO_OUTLINE = [
  '水的三态变化 — 固态液态气态',
  '温度的魔法 — 加热和冷却',
  '生活中的水变身 — 下雨下雪和露水',
];

const SCIENCE_DEMO_KNOWLEDGE = `水有三种形态：固态（冰）、液态（水）、气态（水蒸气）。
冰是固态的水，温度在0度以下时水会结冰。
水加热到100度会沸腾，变成水蒸气飘到空中。
水蒸气遇到冷空气会凝结成小水滴，就是我们看到的云和雾。
小水滴越聚越多就会变成雨滴落下来，这就是下雨。
温度特别低的时候，小水滴会直接变成冰晶，落下来就是雪。
早晨草地上的露水，是空气中的水蒸气遇到冷的草叶凝结而成的。
水的三态变化是可逆的，冰可以化成水，水可以变成水蒸气，水蒸气也可以变回水。`;

const SCIENCE_DEMO_TONES = ['teach_example', 'teach_example', 'teach_quiz'];
const SCIENCE_DEMO_LEVELS = [2, 2, 2]; // 小学低年级

const SCIENCE_DEMO_TRANSCRIPTS = [
  [
    '小朋友们大家好',
    '今天我们来认识一个神奇的朋友 那就是水',
    '水是我们每天都会见到的',
    '但你知道吗 水会变身哦',
    '冬天的时候 水会变成硬邦邦的冰',
    '冰就是固态的水 摸起来冷冷的硬硬的',
    '夏天的时候 冰淇淋放在外面会化掉',
    '那就是冰融化变回了水',
    '水是液态的 可以流来流去',
    '倒进杯子就是杯子的形状 倒进碗里就是碗的形状',
  ],
  [
    '那水还能怎么变身呢',
    '妈妈烧水的时候 水壶上面会冒白气',
    '那个白气就是水蒸气遇到冷空气变成的小水滴',
    '其实水蒸气是看不见的 它跑到空气里去了',
    '就像我们洗完澡 镜子上面会有一层雾',
    '那就是热热的水蒸气碰到冷的镜子变成了小水珠',
    '所以温度高了 水会变成水蒸气飞走',
    '温度低了 水蒸气又会变回小水滴',
    '温度再低 水就会变成冰',
    '这就是温度的魔法',
  ],
  [
    '我们来看看生活中水的变身',
    '天上的云是什么呢',
    '云就是好多好多的小水滴聚在一起',
    '小水滴越聚越重 就掉下来变成了雨',
    '如果天气特别特别冷',
    '小水滴会变成漂亮的冰晶 飘下来就是雪花',
    '每一片雪花的形状都不一样哦',
    '早上起来 草地上亮晶晶的是什么',
    '那是露水 是晚上空气变冷了',
    '空气里的水蒸气变成了小水珠粘在草叶上',
    '所以啊 水一直在变身',
    '从地上到天上 从天上到地上 一直在循环',
  ],
];

const TEACHER_DEMO_TRANSCRIPTS = [
  [
    '同学们好 今天我们来学习光合作用',
    '光合作用是植物非常重要的一个生理过程',
    '简单来说就是植物利用阳光把二氧化碳和水变成食物',
    '这个过程发生在叶绿体里面',
    '叶绿体就像是植物的小厨房',
    '光合作用分两步 第一步叫光反应',
    '光反应在类囊体薄膜上进行',
    '主要做两件事 一个是把水分解',
    '另一个是合成ATP 储存能量',
    '第二步叫暗反应 在叶绿体基质中进行',
    '暗反应负责把二氧化碳固定下来变成有机物',
  ],
  [
    '接下来我们学习细胞呼吸',
    '细胞呼吸和光合作用刚好是相反的过程',
    '光合作用是把光能储存到有机物里',
    '而细胞呼吸是把有机物分解 把能量释放出来',
    '细胞呼吸分三个阶段',
    '第一个阶段叫糖酵解 发生在细胞质基质中',
    '把一个葡萄糖分子分解成两个丙酮酸',
    '第二个阶段是柠檬酸循环 在线粒体基质中',
    '进一步分解有机物释放二氧化碳',
    '第三个阶段是氧化磷酸化 在线粒体内膜上',
    '这一步产生最多的ATP 是最关键的阶段',
    '剧烈运动时我们喘气 就是因为需要更多氧气来进行氧化磷酸化',
  ],
  [
    '最后我们来理解ATP和能量转化',
    'ATP的全名是三磷酸腺苷',
    '它就像细胞世界的通用货币',
    '细胞做任何事情都需要花ATP',
    '比如肌肉收缩 神经传导 物质运输',
    'ATP怎么来的呢 主要靠细胞呼吸产生',
    '光合作用也能产生一部分ATP',
    'ATP用完以后会变成ADP加上一个磷酸',
    '然后细胞再把ADP和磷酸重新组合成ATP',
    '这个过程循环往复 永不停歇',
    '一个成年人一天周转的ATP总量大约等于体重',
    '所以说光合作用储能 细胞呼吸释能 ATP传递能',
    '这就是生物界能量流动的基本规律',
  ],
];

// ===== 教师模式 Demo =====
async function runTeacherDemo() {
  emit('toolbar:setSystemMode', 'teacher');
  await sleep(500);

  // 讲义演示强制开 TTS + 清空字幕 placeholder + 清空 AI 区（含讲义库选择卡）
  setState('ttsEnabled', true);
  const ttsBtn1 = document.getElementById('ttsBtn');
  if (ttsBtn1) ttsBtn1.textContent = '朗读：开';
  const tLines1 = document.getElementById('tLines');
  if (tLines1) tLines1.innerHTML = '';
  const aiArea1 = document.getElementById('aiArea');
  if (aiArea1) aiArea1.innerHTML = '';

  setState('outlineItems', [...TEACHER_DEMO_OUTLINE]);
  setState('outlineIndex', 0);
  emit('outline:render');
  document.getElementById('knowledgeArea').value = TEACHER_DEMO_KNOWLEDGE;

  await sleep(1000);
  emit('meme:genFirst');
  emit('topology:generate');
  await sleep(2000);

  const sections = PlaybackEngine.buildSections({
    outline: TEACHER_DEMO_OUTLINE,
    transcripts: TEACHER_DEMO_TRANSCRIPTS,
    tones: TEACHER_DEMO_TONES,
    levels: TEACHER_DEMO_LEVELS,
    mode: 'teacher',
  });

  return playback.start(sections, { mode: 'teacher' });
}

// ===== 小学科学范例运行 =====
async function runScienceDemo() {
  emit('toolbar:setSystemMode', 'teacher');
  await sleep(500);

  // 讲义演示强制开 TTS + 清空字幕 placeholder + 清空 AI 区
  setState('ttsEnabled', true);
  const ttsBtn2 = document.getElementById('ttsBtn');
  if (ttsBtn2) ttsBtn2.textContent = '朗读：开';
  const tLines2 = document.getElementById('tLines');
  if (tLines2) tLines2.innerHTML = '';
  const aiArea2 = document.getElementById('aiArea');
  if (aiArea2) aiArea2.innerHTML = '';

  setState('outlineItems', [...SCIENCE_DEMO_OUTLINE]);
  setState('outlineIndex', 0);
  emit('outline:render');
  document.getElementById('knowledgeArea').value = SCIENCE_DEMO_KNOWLEDGE;

  await sleep(1000);
  emit('meme:genFirst');
  emit('topology:generate');
  await sleep(2000);

  const sections = PlaybackEngine.buildSections({
    outline: SCIENCE_DEMO_OUTLINE,
    transcripts: SCIENCE_DEMO_TRANSCRIPTS,
    tones: SCIENCE_DEMO_TONES,
    levels: SCIENCE_DEMO_LEVELS,
    mode: 'teacher',
  });

  return playback.start(sections, { mode: 'teacher' });
}

// ===== 聊天模式演示数据 =====
const CHAT_DEMO_DIALOGUE = [
  // 话题：AI 会不会取代程序员（口语化、有情绪、像真人聊天）
  { speaker: 'A', text: '卧槽你试过 Claude Code 没？我昨天用它一下午干完一周的活。' },
  { speaker: 'B', text: '用了用了，真离谱。但你不觉得慌吗？这效率，老板迟早觉得人多余。' },
  { speaker: 'A', text: '我查了下，GitHub 说用 Copilot 的人效率涨了 55%，但写的代码更多了，因为都去搞更难的东西了。' },
  { speaker: 'B', text: '老板可不管这些啊，他就看到一个人顶三个。' },
  { speaker: 'A', text: '话说回来，Excel 刚出的时候也说会计要完蛋，结果金融行业反而更大了。' },
  { speaker: 'B', text: '那不一样吧？产品经理以后自己就能写代码了，还要啥程序员？' },
  { speaker: 'A', text: '写代码跟做工程是两码事好吧。线上出 bug 了谁修？架构谁设计？' },
  { speaker: 'B', text: '你别说，现在 Agent 都能自己跑测试自己修 bug 了，真的挺吓人的。' },
  { speaker: 'A', text: '所以说嘛，不是 AI 取代程序员，是会用 AI 的人取代不会用的。' },
  { speaker: 'B', text: '行吧，那你现在在学啥？' },
  { speaker: 'A', text: '天天研究怎么写 prompt，怎么让 AI 帮我干更多的活，这玩意儿才是未来硬通货。' },
  { speaker: 'B', text: '我也是，最近在搞全栈，前后端全让 AI 写，我就负责拼和调。挺爽的。' },
];

// ===== 聊天 Demo =====
async function runChatDemo() {
  emit('toolbar:setSystemMode', 'chat');
  await sleep(600);

  document.getElementById('outlineNum').textContent = '';
  document.getElementById('outlineTitle').textContent = 'AI 会取代程序员吗？';

  const area = document.getElementById('aiArea');
  area.innerHTML = '';
  setState('chatInsightCount', 0);
  document.getElementById('tLines').innerHTML = '';

  const sections = PlaybackEngine.buildChatSections({
    title: 'AI 会取代程序员吗？',
    dialogue: CHAT_DEMO_DIALOGUE,
    tones: CHAT_DEMO_TONE_SEQUENCE,
  });

  return playback.start(sections, { mode: 'chat' });
}

// ===== 通用用户课件运行（库里取出的完整数据）=====
async function runLesson(lesson) {
  emit('toolbar:setSystemMode', lesson.systemMode || 'teacher');
  await sleep(500);

  // 讲义演示强制开 TTS（直接朗读 AI 讲稿，不走「等待录音」路径）
  setState('ttsEnabled', true);
  const ttsBtn = document.getElementById('ttsBtn');
  if (ttsBtn) ttsBtn.textContent = '朗读：开';

  // 清空 AI 区（移除讲义库选择卡，留空等待 AI 卡片流式生成）
  const aiArea = document.getElementById('aiArea');
  if (aiArea) aiArea.innerHTML = '';

  const outline = lesson.outline || [];
  setState('outlineItems', [...outline]);
  setState('outlineIndex', 0);
  emit('outline:render');

  const knowArea = document.getElementById('knowledgeArea');
  if (knowArea) knowArea.value = lesson.knowledge || '';

  // 清空字幕区里的初始 placeholder
  const tLines = document.getElementById('tLines');
  if (tLines) tLines.innerHTML = '';

  await sleep(800);
  emit('meme:genFirst');
  emit('topology:generate');
  await sleep(1500);

  const sections = PlaybackEngine.buildSections({
    outline,
    transcripts: lesson.transcripts || [],
    tones: lesson.tones && lesson.tones.length ? lesson.tones : ['teach_example', 'teach_script', 'teach_quote'],
    levels: lesson.levels || [],
    mode: 'teacher',
  });

  return playback.start(sections, { mode: 'teacher' });
}

// ===== 统一演示入口 =====
export function startDemo() {
  const demoRunning = getState('demoRunning');
  if (demoRunning) {
    // 已在播放中，停止当前播放
    playback.stop();
    return;
  }

  const currentSystemMode = getState('systemMode');
  const pendingDemoType = getState('pendingDemoType');

  // 任意模式下点演示都弹出讲义库（用户可挑历史生成 + 预置范例）
  if (!pendingDemoType) {
    _showDemoChooser();
    return;
  }

  setState('demoRunning', true);

  // 库 id 分发：preset:science / preset:teacher / user:xxxxx
  let runnable;
  if (typeof pendingDemoType === 'string' && pendingDemoType.startsWith('user:')) {
    import('./lecture-library.js').then(mod => {
      const lesson = mod.loadLesson(pendingDemoType);
      setState('pendingDemoType', null);
      if (!lesson) { setState('demoRunning', false); return; }
      runLesson(lesson)
        .then(() => { setState('demoRunning', false); console.log('[演示] 结束'); })
        .catch(e => { setState('demoRunning', false); console.error('[演示] 异常:', e); });
    });
    return;
  }

  if (pendingDemoType === 'preset:science' || pendingDemoType === 'science') {
    runnable = runScienceDemo;
  } else if (pendingDemoType === 'preset:teacher') {
    runnable = runTeacherDemo;
  } else if (pendingDemoType === 'preset:chat') {
    runnable = runChatDemo;
  } else if (pendingDemoType === 'preset:speech') {
    runnable = runDemo;
  } else if (currentSystemMode === 'teacher') {
    runnable = runTeacherDemo;
  } else if (currentSystemMode === 'chat') {
    runnable = runChatDemo;
  } else {
    runnable = runDemo;
  }
  setState('pendingDemoType', null);

  runnable().then(() => {
    setState('demoRunning', false);
    console.log('[演示] 结束');
  }).catch(e => {
    setState('demoRunning', false);
    console.error('[演示] 异常:', e);
  });
}

function _showDemoChooser() {
  import('./lecture-library.js').then(({ listLessons, removeLesson }) => {
    const area = document.getElementById('aiArea');
    if (!area) return;
    const lessons = listLessons();

    const cardHTML = (l, idx) => {
      const badge = l.source === 'user'
        ? '<span style="font-size:0.62rem;letter-spacing:0.2em;color:#1a1a1a;background:var(--warm);padding:3px 10px;margin-left:10px;font-weight:500">生成</span>'
        : '<span style="font-size:0.62rem;letter-spacing:0.2em;color:rgba(250,250,250,0.55);border:1px solid rgba(250,250,250,0.25);padding:2px 9px;margin-left:10px">范例</span>';
      const delBtn = l.source === 'user'
        ? `<button data-del="${l.id}" title="删除" style="background:transparent;border:none;color:rgba(250,250,250,0.4);cursor:pointer;font-size:1.2rem;padding:4px 10px;line-height:1">×</button>`
        : '';
      const num = String(idx + 1).padStart(2, '0');
      return `
        <div class="_lessonCard" data-lesson-id="${l.id}" style="border:1px solid rgba(200,168,130,0.2);padding:22px 24px;cursor:pointer;transition:all 0.4s cubic-bezier(0.22,1,0.36,1);display:flex;align-items:center;justify-content:space-between;gap:16px;background:rgba(255,255,255,0.02)"
             onmouseover="this.style.borderColor='var(--warm)';this.style.transform='translateY(-2px)';this.style.background='rgba(200,168,130,0.05)'"
             onmouseout="this.style.borderColor='rgba(200,168,130,0.2)';this.style.transform='none';this.style.background='rgba(255,255,255,0.02)'">
          <div style="font-family:'Noto Serif SC',serif;font-size:0.85rem;color:var(--warm);opacity:0.6;flex-shrink:0;letter-spacing:0.05em">${num}</div>
          <div style="flex:1;min-width:0">
            <div style="display:flex;align-items:center;margin-bottom:8px;flex-wrap:wrap;gap:6px">
              <span style="font-family:'Noto Serif SC',serif;font-size:1.05rem;color:rgba(250,250,250,0.95);font-weight:500;line-height:1.4">${l.title}</span>
              ${badge}
            </div>
            <div style="font-size:0.78rem;color:rgba(250,250,250,0.6);letter-spacing:0.04em;line-height:1.5">${l.subtitle || ''}</div>
          </div>
          ${delBtn}
        </div>`;
    };

    area.innerHTML = `
      <div style="display:flex;flex-direction:column;gap:10px;padding:24px 24px;height:100%;overflow-y:auto;scrollbar-width:none" class="_lectureChooser">
        <div style="margin-bottom:6px;flex-shrink:0">
          <div style="font-size:0.64rem;letter-spacing:0.4em;color:var(--warm);margin-bottom:4px">LECTURE LIBRARY</div>
          <div style="font-family:'Noto Serif SC',serif;font-size:1.2rem;color:rgba(250,250,250,0.95);letter-spacing:0.04em">讲义库 · ${lessons.length} 项</div>
          <div style="font-size:0.68rem;color:rgba(250,250,250,0.4);margin-top:4px">点击任意一项即开始播放，自动切换到对应模式</div>
        </div>
        ${lessons.map(cardHTML).join('')}
      </div>
    `;
    // 隐藏 webkit 滚动条
    const chooser = area.querySelector('._lectureChooser');
    if (chooser) chooser.style.cssText += ';scrollbar-width:none;-ms-overflow-style:none;';

    // 绑定卡片点击（播放）
    area.querySelectorAll('._lessonCard').forEach(card => {
      card.addEventListener('click', (e) => {
        if (e.target.closest('[data-del]')) return;  // 点删除按钮不播放
        const id = card.dataset.lessonId;
        if (!id) return;
        setState('pendingDemoType', id);
        startDemo();
      });
    });

    // 绑定删除按钮
    area.querySelectorAll('[data-del]').forEach(btn => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        const id = btn.dataset.del;
        if (removeLesson(id)) {
          _showDemoChooser();  // 重新渲染
        }
      });
    });
  });
}

// ===== 模块初始化 =====
export function init() {
  console.log('[playback] 模块初始化');

  // 绑定播放控制条按钮
  const toggle = document.getElementById('pbToggle');
  const stop = document.getElementById('pbStop');
  const prev = document.getElementById('pbPrev');
  const next = document.getElementById('pbNext');

  if (toggle) toggle.addEventListener('click', () => playback.togglePause());
  if (stop) stop.addEventListener('click', () => playback.stop());
  if (prev) prev.addEventListener('click', () => {
    if (playback.sectionIndex > 0) playback.goto(playback.sectionIndex - 1);
  });
  if (next) next.addEventListener('click', () => {
    if (playback.sectionIndex < playback.sections.length - 1) playback.goto(playback.sectionIndex + 1);
  });

  // 播放控制条悬停唤醒
  const zone = document.getElementById('playbackHoverZone');
  const bar = document.getElementById('playbackBar');
  if (zone && bar) {
    // 鼠标进入底部区域时唤醒控制条
    zone.addEventListener('mouseenter', () => {
      if (bar.classList.contains('visible')) bar.style.opacity = '1';
    });
    zone.addEventListener('mouseleave', () => {
      if (bar.classList.contains('visible') && !bar.matches(':hover')) bar.style.opacity = '';
    });
    bar.addEventListener('mouseleave', () => {
      bar.style.opacity = '';
    });
  }

  // 监听 playback:start 事件（供其他模块触发播放）
  on('playback:start', ({ sections, opts }) => {
    playback.start(sections, opts);
  });

  // 顶部工具栏「演示」按钮 → 按当前 systemMode 启动 Demo
  const demoBtn = document.getElementById('demoBtn');
  if (demoBtn) demoBtn.addEventListener('click', startDemo);

  // URL 带 ?demo 参数自动启动
  if (window.location.search.includes('chat-demo')) {
    setTimeout(() => { emit('toolbar:setSystemMode', 'chat'); setTimeout(startDemo, 500); }, 2000);
  } else if (window.location.search.includes('science-demo')) {
    setTimeout(() => { emit('toolbar:setSystemMode', 'teacher'); setState('pendingDemoType', 'science'); setTimeout(startDemo, 500); }, 2000);
  } else if (window.location.search.includes('teacher-demo')) {
    setTimeout(() => { emit('toolbar:setSystemMode', 'teacher'); setState('pendingDemoType', 'teacher'); setTimeout(startDemo, 500); }, 2000);
  } else if (window.location.search.includes('demo')) {
    setTimeout(startDemo, 2000);
  }
}
