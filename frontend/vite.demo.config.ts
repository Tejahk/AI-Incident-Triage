import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// Separate static build: no live app entry, proxy or environment credentials.
export default defineConfig({
  root: 'demo',
  base: './',
  publicDir: false,
  plugins: [react()],
  build: { outDir: '../dist-demo', emptyOutDir: true },
});
