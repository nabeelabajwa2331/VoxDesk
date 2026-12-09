import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

type ProxyEvents = {
  on(
    event: 'proxyReq',
    listener: (
      proxyReq: { setHeader(name: string, value: string): void },
      req: { headers: Record<string, string | string[] | undefined> },
    ) => void,
  ): void;
};

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '.', '');
  const apiTarget = env.VITE_DEV_API_PROXY;

  return {
    plugins: [react(), tailwindcss()],
    // Always a literal, even when unset, so builds without demo mode drop src/mocks entirely.
    define: { 'import.meta.env.VITE_USE_MOCKS': JSON.stringify(env.VITE_USE_MOCKS ?? 'false') },
    server: apiTarget
      ? {
          proxy: {
            '/api': {
              target: apiTarget,
              changeOrigin: true,
              // changeOrigin only rewrites Host. A page served by this dev server is
              // same-origin with the proxy, so present it to the API as same-origin too;
              // otherwise the backend's origin guard rejects it whenever the dev URL
              // isn't exactly one listed in CORS_ORIGINS (127.0.0.1, another port, LAN IP).
              configure: (proxy) => {
                // Typed locally: @types/node isn't installed, so the EventEmitter base is untyped.
                (proxy as unknown as ProxyEvents).on('proxyReq', (proxyReq, req) => {
                  const origin = req.headers.origin;
                  const host = req.headers.host;
                  if (typeof origin === 'string' && origin !== 'null' && new URL(origin).host === host) {
                    proxyReq.setHeader('origin', new URL(apiTarget).origin);
                  }
                });
              },
            },
          },
        }
      : undefined,
  };
});
