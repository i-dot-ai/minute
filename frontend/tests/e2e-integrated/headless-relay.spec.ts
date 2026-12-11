import { expect, test } from '@playwright/test'

// Needs the real local backend and migrated Postgres, but makes no STT/LLM calls.
test('frontend relays bearer auth without falling back to browser/local identity', async ({
  request,
}) => {
  const created = await request.post('/api/proxy/users/me/api-tokens', {
    data: { name: 'Headless relay test' },
  })
  expect(created.status()).toBe(201)
  const token = await created.json()
  try {
    const missing = await request.get('/api/external/users/me', {
      headers: {
        'x-amzn-oidc-data': 'untrusted',
        Cookie: 'browser-session=untrusted',
      },
      maxRedirects: 0,
    })
    expect(missing.status()).toBe(401)
    const invalid = await request.get('/api/external/users/me', {
      headers: { Authorization: 'Bearer invalid' },
    })
    expect(invalid.status()).toBe(401)
    const headers = { Authorization: `Bearer ${token.token}` }
    const user = await request.get('/api/external/users/me', { headers })
    expect(user.status()).toBe(200)
    const browserUser = await request.get('/api/proxy/users/me')
    expect((await user.json()).id).toBe((await browserUser.json()).id)
    const list = await request.get(
      '/api/external/transcriptions?page=1&page_size=1',
      { headers }
    )
    expect(list.status()).toBe(200)
    expect((await list.json()).page_size).toBe(1)
    const management = await request.post('/api/external/users/me/api-tokens', {
      headers,
      data: { name: 'Not allowed' },
    })
    expect(management.status()).toBe(403)
  } finally {
    const revoked = await request.delete(
      `/api/proxy/users/me/api-tokens/${token.id}`
    )
    expect(revoked.status()).toBe(204)
  }
  const revoked = await request.get('/api/external/users/me', {
    headers: { Authorization: `Bearer ${token.token}` },
  })
  expect(revoked.status()).toBe(401)
})
