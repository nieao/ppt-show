/**
 * 讲义库模块
 * 职责：统一管理预置范例（硬编码）和用户生成历史（localStorage）
 *       为「演示」按钮的选择卡提供数据源
 */

const STORAGE_KEY = 'ppt_show_lecture_history';
const MAX_USER_LESSONS = 20;   // 用户库最多保留数量

// ===== 预置范例（轻量元数据，真实数据在 playback.js 硬编码）=====
export const PRESET_LESSONS = [
  {
    id: 'preset:science',
    source: 'preset',
    title: '水的三态变化',
    subtitle: '教师模式 · 小学二年级 · 科学',
    systemMode: 'teacher',
  },
  {
    id: 'preset:teacher',
    source: 'preset',
    title: '光合作用与能量',
    subtitle: '教师模式 · 高中生物 · ATP 循环',
    systemMode: 'teacher',
  },
  {
    id: 'preset:speech',
    source: 'preset',
    title: '通用演讲 Demo',
    subtitle: '演讲模式 · TED 风格 · 金句举例',
    systemMode: 'speech',
  },
  {
    id: 'preset:chat',
    source: 'preset',
    title: 'AI 会取代程序员吗',
    subtitle: '聊天模式 · 双人对话 · 数据洞察',
    systemMode: 'chat',
  },
];

// ===== localStorage 读写 =====
function _readStorage() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const arr = JSON.parse(raw);
    return Array.isArray(arr) ? arr : [];
  } catch {
    return [];
  }
}

function _writeStorage(arr) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(arr));
    return true;
  } catch (e) {
    console.warn('[lecture-library] localStorage 写入失败', e);
    return false;
  }
}

// ===== 公共 API =====

/** 列出所有讲义（预置 + 用户历史，用户历史倒序在前） */
export function listLessons() {
  const user = _readStorage().map(l => ({ ...l, source: 'user' }));
  return [...user.reverse(), ...PRESET_LESSONS];
}

/** 保存用户讲义（自动去重 + 限制总数）
 *  lesson 结构：{ topic, outline, knowledge, transcripts, tones?, levels?, systemMode? }
 */
export function saveLesson(lesson) {
  if (!lesson || !lesson.topic) return null;

  const id = `user:${Date.now()}`;
  const entry = {
    id,
    source: 'user',
    title: lesson.topic,
    subtitle: _makeSubtitle(lesson),
    systemMode: lesson.systemMode || 'teacher',
    outline: lesson.outline || [],
    knowledge: lesson.knowledge || '',
    transcripts: lesson.transcripts || [],
    tones: lesson.tones || [],
    levels: lesson.levels || [],
    createdAt: Date.now(),
  };

  const list = _readStorage();
  // 同名覆盖（用户重复生成同一话题时去重）
  const idx = list.findIndex(l => l.title === entry.title);
  if (idx >= 0) list.splice(idx, 1);
  list.push(entry);

  // 限制最多数量
  while (list.length > MAX_USER_LESSONS) list.shift();

  _writeStorage(list);
  return entry;
}

/** 按 id 取讲义完整数据（用户讲义含完整 outline/knowledge/transcripts） */
export function loadLesson(id) {
  if (!id) return null;
  if (id.startsWith('preset:')) {
    return PRESET_LESSONS.find(l => l.id === id) || null;
  }
  return _readStorage().find(l => l.id === id) || null;
}

/** 删除用户讲义（预置不可删） */
export function removeLesson(id) {
  if (!id || !id.startsWith('user:')) return false;
  const list = _readStorage();
  const next = list.filter(l => l.id !== id);
  _writeStorage(next);
  return next.length !== list.length;
}

// ===== 辅助 =====
function _makeSubtitle(lesson) {
  const sections = (lesson.outline || []).length;
  const sentences = (lesson.transcripts || []).reduce((s, arr) => s + (arr?.length || 0), 0);
  const date = new Date().toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit' });
  return `${date} · ${sections} 段 · ${sentences} 句讲稿`;
}
