import { defineConfig } from 'vite';

const proxy = {};
for (const p of ['/bridge', '/health']) {
  proxy[p] = { target: 'http://localhost:8298', changeOrigin: true };
}

export default defineConfig({
  server: {
    port: 5373,
    proxy,
  },
});
