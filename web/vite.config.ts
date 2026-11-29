import { svelte } from '@sveltejs/vite-plugin-svelte';
import { defineConfig } from 'vite';
import { sandboxApi } from './sandbox/mock-api';

// Paths are relative to web/ (npm runs scripts there). The site is built at release time into the Python package (src/clara/web/dist): the machine needs no Node.
// `npm run sandbox` (vite --mode sandbox) answers /v1 from the recorded fixtures instead of the server: see sandbox/mock-api.ts.
export default defineConfig(({ mode }) => ({
  plugins: [svelte(), ...(mode === 'sandbox' ? [sandboxApi()] : [])],
  build: {
    outDir: '../src/clara/web/dist',
    emptyOutDir: true,
    assetsDir: 'assets',
    assetsInlineLimit: 0, // no data: URIs: the site's CSP allows fonts and images from itself only
    sourcemap: false,
    cssCodeSplit: true,
  },
  server: { proxy: { '/v1': 'http://127.0.0.1:8765', '/health': 'http://127.0.0.1:8765' } },
}));
