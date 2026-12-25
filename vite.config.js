import { readdirSync } from 'node:fs';
import { resolve } from 'node:path';
import { defineConfig } from 'vite';

const pageFiles = readdirSync(resolve(import.meta.dirname, 'index'))
  .filter((file) => file.endsWith('.html'));

const input = {
  index: resolve(import.meta.dirname, 'index.html'),
  ...Object.fromEntries(
    pageFiles.map((file) => [`index/${file.replace(/\.html$/, '')}`, resolve(import.meta.dirname, 'index', file)])
  )
};

export default defineConfig({
  server: {
    host: '0.0.0.0',
    port: 3000,
    proxy: {
      '/api': 'http://localhost:8000',
      '/video_feed': 'http://localhost:8000',
      '/static': 'http://localhost:8000'
    }
  },
  build: {
    rollupOptions: {
      input
    }
  }
});
