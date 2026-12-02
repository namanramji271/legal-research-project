import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { APP_NAME } from './src/brand.js'

// https://vite.dev/config/
export default defineConfig({
  plugins: [
    react(),
    {
      // index.html's <title> comes from the same constant as the in-app name (src/brand.js).
      name: 'app-name-title',
      transformIndexHtml: (html) => html.replaceAll('%APP_NAME%', APP_NAME),
    },
  ],
})
