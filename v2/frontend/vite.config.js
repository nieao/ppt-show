import { defineConfig } from 'vite';

// 需要代理到后端的路径列表
const proxyPaths = [
  '/api',
  '/generate',
  '/summarize',
  '/golden_quote',
  '/gen_image',
  '/gen_image_status',
  '/gen_chat_insight',
  '/gen_topology',
  '/expand_topic',
  '/speak',
  '/comfyui_image',
  '/health',
  '/filter_sensitive',
];

// 统一生成 proxy 配置
const proxy = {};
for (const path of proxyPaths) {
  proxy[path] = {
    target: 'http://localhost:8098',
    changeOrigin: true,
  };
}

export default defineConfig({
  server: {
    port: 5173,
    proxy,
  },
});
