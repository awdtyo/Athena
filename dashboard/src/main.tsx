import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import { createRuntimeApi } from './api';
import { readDashboardConfig } from './config';
import './styles/tokens.css';
import './styles/base.css';
import './styles/components.css';
import './styles/shell.css';
import './styles/landing.css';
import './styles/chat.css';
import './styles/pages.css';
import './styles/styleguide.css';
import './styles/responsive.css';
import './styles/utilities.css';

const rootElement = document.getElementById('root');
if (!rootElement) {
  throw new Error('Root element not found.');
}
const root = createRoot(rootElement);

async function boot() {
  try {
    const api = await createRuntimeApi();
    const config = readDashboardConfig();
    root.render(
      <StrictMode>
        <App api={api} apiBaseUrl={config.apiBaseUrl} />
      </StrictMode>,
    );
  } catch (error) {
    const message =
      error instanceof Error
        ? error.message
        : 'The dashboard configuration could not be loaded.';
    root.render(
      <main className="fatal-screen" role="alert">
        <div className="fatal-card">
          <p className="eyebrow">Configuration error</p>
          <h1>ATHENA could not start</h1>
          <p>{message}</p>
          <p className="fatal-hint">
            Check <code>dashboard/.env.local</code> against <code>dashboard/.env.example</code>.
          </p>
        </div>
      </main>,
    );
  }
}

void boot();

if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    void navigator.serviceWorker.register('/sw.js').catch(() => undefined);
  });
}
