import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';

// Default build remains network-free. Only the optional isolated endpoint
// origin is compiled into an explicitly experimental artifact, never a key.
const origin=process.env.DEMO_INFERENCE_ORIGIN ?? '';
if(origin && !/^https:\/\/[a-z0-9-]+\.onrender\.com$/.test(origin) &&
   !/^http:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/.test(origin)) throw new Error('Invalid demo inference origin');
if(origin && new URL(origin).origin!==origin)throw new Error('Expected exact inference origin');
const fixtureHash=createHash('sha256').update(readFileSync(new URL('./src/data/scenarios.json',import.meta.url),'utf8').replace(/\r\n?/g,'\n')).digest('hex');

export default defineConfig({
  root: 'demo',
  base: './',
  publicDir: false,
  envPrefix: 'DEMO_PUBLIC_',
  define:{__DEMO_INFERENCE_ORIGIN__:JSON.stringify(origin),__DEMO_FIXTURE_HASH__:JSON.stringify(fixtureHash)},
  plugins: [react(),{
    name:'demo-inference-csp',
    transformIndexHtml(html){return origin?html.replace("connect-src 'none'","connect-src "+origin):html;}
  }],
  build: { outDir: '../dist-demo', emptyOutDir: true },
});
