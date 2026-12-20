import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import ProductWorkspace from '../src/workspace/ProductWorkspace';
import { createDemoClient } from './demoClient';
import '../src/styles.css';

const client=createDemoClient();
createRoot(document.getElementById('root')!).render(<StrictMode><ProductWorkspace client={client} origin="simulated" demo/></StrictMode>);
