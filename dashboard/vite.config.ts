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
