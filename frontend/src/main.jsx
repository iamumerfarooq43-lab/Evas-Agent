import React from 'react';
import { createRoot } from 'react-dom/client';
import App from './App.jsx';
import './styles.css';
import './extra.css';
import './themes.css';
import { store } from './api.js';
import { applyTheme } from './themes.js';

applyTheme(store.get('prefs', {}).theme);

createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
