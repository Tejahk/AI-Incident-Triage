import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';

const verifiedOrigin = 'https://ai-incident-triage-gemini.onrender.com';

export default defineConfig(({mode}) => {
  // Even a stale environment variable cannot opt the default build in.
  const origin = mode === 'live-demo' ? process.env.DEMO_INFERENCE_ORIGIN ?? '' : '';
  if (mode === 'live-demo' && !origin) throw new Error('Explicit demo inference origin required');
  if (origin && origin !== verifiedOrigin && !/^http:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/.test(origin)) throw new Error('Invalid demo inference origin');
  if (origin && new URL(origin).origin !== origin) throw new Error('Expected exact inference origin');
  const fixtureHash = createHash('sha256').update(readFileSync(new URL('./src/data/scenarios.json',import.meta.url),'utf8').replace(/\r\n?/g,'\n')).digest('hex');
  return {
    root: 'demo',
    base: './',
    publicDir: false,
    // Do not forward any environment variables to the browser.
    envPrefix: [],
    define: {__DEMO_INFERENCE_ORIGIN__:JSON.stringify(origin),__DEMO_FIXTURE_HASH__:JSON.stringify(fixtureHash)},
    plugins: [react(),{
      name: 'demo-inference-csp',
      transformIndexHtml(html) {return origin?html.replace("connect-src 'none'","connect-src "+origin):html;}
    }],
    build: {outDir: '../dist-demo', emptyOutDir: true},
  };
});
