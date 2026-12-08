import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [{
    name: 'preview-github-pages-path',
    configurePreviewServer(server) {
      server.middlewares.use((request, _response, next) => {
        if (request.url?.startsWith('/IncidentIQ/')) request.url = request.url.slice('/IncidentIQ'.length);
        next();
      });
    },
  }],
  root: 'replay',
  base: './',
  publicDir: false,
  build: { outDir: '../dist-replay', emptyOutDir: true, modulePreload: { polyfill: false } },
  preview: { host: '127.0.0.1', port: 4173, strictPort: true },
});
