import { defineConfig } from 'vite';

export default defineConfig({
  root: 'replay',
  base: './',
  publicDir: false,
  build: { outDir: '../dist-replay', emptyOutDir: true, modulePreload: { polyfill: false } },
  preview: { host: '127.0.0.1', port: 4173, strictPort: true },
});
