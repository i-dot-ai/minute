import { defineConfig } from '@hey-api/openapi-ts'

export default defineConfig({
  input: {
    path: 'http://localhost:8080/api/openapi.json',
    filters: { tags: { exclude: ['Healthcheck'] } },
  },
  output: { path: 'lib/client', format: 'prettier' },
  plugins: [
    { name: '@hey-api/client-next', baseUrl: false },
    '@tanstack/react-query',
  ],
})
