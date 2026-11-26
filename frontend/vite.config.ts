import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '.', '');
  const apiTarget = env.VITE_DEV_API_PROXY;

  return {
    plugins: [react(), tailwindcss()],
    // Always a literal, even when unset, so builds without demo mode drop src/mocks entirely.
    define: { 'import.meta.env.VITE_USE_MOCKS': JSON.stringify(env.VITE_USE_MOCKS ?? 'false') },
    server: apiTarget
      ? { proxy: { '/api': { target: apiTarget, changeOrigin: true } } }
      : undefined,
  };
});
