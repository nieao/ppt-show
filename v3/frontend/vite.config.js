import { defineConfig } from 'vite';

// LLM 服务 (8098) 的代理路径
const llmPaths = [
  '/api',
  '/generate',
  '/summarize',
  '/golden_quote',
  '/gen_image',
  '/gen_image_status',
  '/gen_chat_insight',
  '/gen_topology',
  '/expand_topic',
  '/comfyui_image',
  '/health',
  '/filter_sensitive',
];

// TTS 服务 (8097) 的代理路径
const ttsPaths = [
  '/speak',    // 前端 store.js API.TTS
  '/tts',      // 直接调用
  '/voices',   // 音色列表
];

const proxy = {};

for (const path of llmPaths) {
  proxy[path] = {
    target: 'http://localhost:8098',
    changeOrigin: true,
  };
}

for (const path of ttsPaths) {
  proxy[path] = {
    target: 'http://localhost:8097',
    changeOrigin: true,
  };
}

export default defineConfig({
  server: {
    port: 5173,
    proxy,
  },
});
