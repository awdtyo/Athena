import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

// Loopback remains the default. Set ATHENA_DASHBOARD_HOST to bind a LAN or
// Tailscale address, and ATHENA_DASHBOARD_ALLOWED_HOSTS to permit a custom
// hostname (Tailscale Serve/MagicDNS names under .ts.net are allowed by default).
const dashboardHost = process.env.ATHENA_DASHBOARD_HOST?.trim() || '127.0.0.1';
const configuredAllowedHosts = (process.env.ATHENA_DASHBOARD_ALLOWED_HOSTS ?? '')
  .split(',')
  .map((host) => host.trim())
  .filter(Boolean);
const dashboardAllowedHosts =
  configuredAllowedHosts.length > 0 ? configuredAllowedHosts : ['.ts.net'];

export default defineConfig({
  plugins: [react()],
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (!id.includes('node_modules')) {
            return undefined;
          }
          if (
            /node_modules\/(react|react-dom|scheduler)\//.test(id) ||
            id.includes('node_modules/react/jsx-runtime')
          ) {
            return 'react-vendor';
          }
          if (
            /react-markdown|remark-|rehype-|unified|micromark|mdast|hast-util|unist-util|vfile|property-information|markdown-table|character-entities|decode-named-character-reference|trim-lines|devlop|space-separated-tokens|comma-separated-tokens|zwitch|estree-util|longest-streak|stringify-entities|ccount/.test(
              id,
            )
          ) {
            return 'markdown-vendor';
          }
          return undefined;
        },
      },
    },
  },
  server: {
    host: dashboardHost,
    port: 5173,
    strictPort: true,
    allowedHosts: dashboardAllowedHosts,
  },
  preview: {
    host: dashboardHost,
    port: 4173,
    strictPort: true,
    allowedHosts: dashboardAllowedHosts,
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: './src/test/setup.ts',
    css: true,
  },
});
