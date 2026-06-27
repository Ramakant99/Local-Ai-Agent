import { vitePreprocess } from '@sveltejs/vite-plugin-svelte'

/** @type {import("@sveltejs/vite-plugin-svelte").SvelteConfig} */
export default {
  preprocess: vitePreprocess(),
  onwarn: (warning, handler) => {
    // Ignore all accessibility warnings during compilation
    if (warning.code && warning.code.startsWith('a11y_')) return;
    handler(warning);
  }
}
