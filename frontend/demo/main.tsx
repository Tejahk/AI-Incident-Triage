import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import ProductWorkspace from '../src/workspace/ProductWorkspace';
import { createDemoClient } from './demoClient';
import '../src/styles.css';

declare const __DEMO_INFERENCE_ORIGIN__: string;
declare const __DEMO_FIXTURE_HASH__: string;
const experimental=Boolean(__DEMO_INFERENCE_ORIGIN__);
const client=createDemoClient(experimental?{origin:__DEMO_INFERENCE_ORIGIN__,fixtureHash:__DEMO_FIXTURE_HASH__}:undefined);
createRoot(document.getElementById('root')!).render(<StrictMode><ProductWorkspace client={client} origin="simulated" demo experimentalInference={experimental}/></StrictMode>);
