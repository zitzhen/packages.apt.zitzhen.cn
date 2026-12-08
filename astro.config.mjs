import { defineConfig } from 'astro/config';
import sitemap from '@astrojs/sitemap';
import vue from '@astrojs/vue';
import { readFileSync } from 'node:fs';

const sources = JSON.parse(readFileSync('./config/sources.json', 'utf8'));

export default defineConfig({
  site: sources.site.baseUrl,
  trailingSlash: 'always',
  build: {
    format: 'directory',
    // Package pages are data-driven and large; keep the inline-CSS budget small
    // so each page stays under the performance budget enforced in CI.
    inlineStylesheets: 'auto'
  },
  integrations: [
    // Vue is only used for the few interactive islands (copy buttons, search
    // box). Everything else is static HTML with zero JavaScript.
    vue(),
    sitemap()
  ],
  vite: {
    build: {
      // Keep the island chunk names stable so the budget check can report them.
      chunkSizeWarningLimit: 200
    }
  }
});
