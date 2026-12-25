import { svelte } from '@sveltejs/vite-plugin-svelte';
import { defineConfig } from 'vite';

const API_TARGET = process.env.FLIGHTY_API ?? 'http://127.0.0.1:8787';

export default defineConfig({
  plugins: [svelte()],
  server: { proxy: { '/api': API_TARGET } },
  build: { outDir: 'dist', emptyOutDir: true },
});
