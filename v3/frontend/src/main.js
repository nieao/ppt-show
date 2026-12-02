// 样式导入
import './styles/tokens.css';
import './styles/layout.css';
import './styles/components.css';
import './styles/animations.css';

// 模块导入
import { init as initOutline } from './modules/outline.js';
import { init as initRecorder } from './modules/recorder.js';
import { init as initAiGenerator } from './modules/ai-generator.js';
import { init as initMeme } from './modules/meme.js';
import { init as initTts } from './modules/tts.js';
import { init as initPlayback } from './modules/playback.js';
import { init as initTopicExpand } from './modules/topic-expand.js';
import { init as initToolbar } from './modules/toolbar.js';
import { init as initListener } from './modules/listener.js';
import { init as initTopology } from './modules/topology.js';
import { init as initRemote } from './modules/remote.js';
import { init as initBook } from './modules/book.js';
import { init as initDrawer } from './modules/drawer.js';
import { init as initLecture } from './modules/lecture.js';
import { init as initLensCards } from './modules/lens-cards.js';

// 按依赖顺序初始化
// 1. 基础模块（无依赖）
initToolbar();    // 模式切换、工具栏
initListener();   // 听众透镜
initOutline();    // 大纲管理
initRecorder();   // 录音 + ASR
initTts();        // TTS 语音

// 2. 内容模块
initAiGenerator(); // AI 生成
initMeme();        // 梗图系统
initTopology();    // 知识拓扑图

// 3. 复合模块（依赖上述模块）
initPlayback();    // PlaybackEngine
initTopicExpand(); // 话题展开
initBook();        // 书籍导入
initDrawer();      // 设置抽屉
initLecture();     // 知识点讲解浮窗
initLensCards();   // Lens Cards 多角度卡片（阶段 3）

// 4. 通信模块（最后初始化）
initRemote();      // 远控 SSE + 弹幕

console.log('PPT Show v3 启动完成 (VibeVoice TTS)');

// URL 参数处理
const params = new URLSearchParams(location.search);
if (params.has('chat-demo')) {
  import('./modules/playback.js').then(m => {
    // 延迟启动聊天 Demo
    setTimeout(() => m.startDemo?.(), 500);
  });
}
