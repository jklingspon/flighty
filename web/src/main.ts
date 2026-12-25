import { mount } from 'svelte';
import '@fontsource/iosevka/400.css';
import '@fontsource/iosevka/700.css';
import App from './App.svelte';
import './theme.css';

const target = document.getElementById('app');
if (!target) throw new Error('index.html has no #app element');

mount(App, { target });
