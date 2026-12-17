import path from 'node:path'
import { execFileSync } from 'node:child_process'
import { expect, test } from '@playwright/test'

const API = 'http://localhost:7101/api'
const TEMPLATE = path.resolve(__dirname, '../../../agent-template')

test('vertical slice: agent -> build -> publish -> graph -> tools', async ({
  page,
  request,
}) => {
  const suffix = Date.now().toString(36)
  const agentName = `e2e-agent-${suffix}`
  let agentId = ''

  try {
    // ---- seed via API ----
    const ar = await request.post(`${API}/agents`, { data: { name: agentName } })
    expect(ar.status()).toBe(201)
    agentId = (await ar.json()).id as string

    const cr = await request.post(`${API}/agents/${agentId}/code`, {
      data: { kind: 'local', path: TEMPLATE },
    })
    expect(cr.status()).toBe(202)

    // requirement gate: must be confirmed before build
    const rqr = await request.put(`${API}/agents/${agentId}/requirement`, {
      data: { goal: 'e2e vertical slice agent', acceptance: ['build succeeds'] },
    })
    expect(rqr.status()).toBe(200)
    const rcr = await request.post(`${API}/agents/${agentId}/requirement/confirm`)
    expect(rcr.status()).toBe(200)

    const br = await request.post(`${API}/agents/${agentId}/builds`, { data: {} })
    expect(br.status()).toBe(202)
    const buildId = (await br.json()).id as string

    await expect
      .poll(
        async () => {
          const r = await request.get(`${API}/builds/${buildId}`)
          const b = await r.json()
          if (b.status === 'failed') throw new Error(`build failed: ${JSON.stringify(b.error)}`)
          return b.status
        },
        { timeout: 180_000, intervals: [2000] },
      )
      .toBe('succeeded')

    // ---- agents list -> builder ----
    await page.goto('/agents')
    await page.getByText(agentName).first().click()
    await expect(page).toHaveURL(new RegExp(`/agents/${agentId}/builder`))
    // requirement was confirmed via API above, so the gate panel shows the confirmed state
    await expect(page.getByRole('button', { name: '需求已确认' })).toBeVisible()

    // ---- versions: publish ----
    await page.goto(`/agents/${agentId}/versions`)
    const vr = await request.get(`${API}/agents/${agentId}/versions`)
    const versions = (await vr.json()).items as Array<{ status: string }>
    expect(versions.map((v) => v.status)).toContain('draft_validated')
    // UI renders draft_validated as「已验证」
    await expect(page.getByText('已验证').first()).toBeVisible()
    await page.getByRole('button', { name: '发布', exact: true }).first().click()
    await page.getByRole('button', { name: '确认发布' }).click()
    await expect(page.getByText(/已发布 v\d+/).first()).toBeVisible()
    await page.getByRole('button', { name: /^已发布/ }).click()
    await expect(page.getByText('active', { exact: true }).first()).toBeVisible()
    const rr = await request.get(`${API}/agents/${agentId}/releases/active`)
    expect(rr.status()).toBe(200)

    // ---- graph ----
    await page.goto(`/agents/${agentId}/graph`)
    const nodes = page.locator('.react-flow__node')
    await expect(nodes.first()).toBeVisible()
    expect(await nodes.count()).toBeGreaterThanOrEqual(4)
    await page
      .locator('.react-flow__node')
      .filter({ hasText: /资料检索|research/ })
      .first()
      .click()
    await expect(page.getByRole('button', { name: '返回主图' })).toBeVisible()

    // ---- tools ----
    await page.goto(`/agents/${agentId}/tools`)
    await expect(page.getByText('order_lookup').first()).toBeVisible()
  } finally {
    if (agentId) cleanup(agentId)
  }
})

function cleanup(agentId: string): void {
  const short = agentId.replace(/-/g, '').slice(0, 8)
  const sql = `DELETE FROM workspace_snapshot; DELETE FROM agent WHERE id='${agentId}'`
  try {
    execFileSync('docker', ['exec', 'agent-builder-project-postgres', 'psql', '-U', 'builder', '-d', 'builder', '-c', sql])
  } catch (e) {
    console.warn('db cleanup failed', e)
  }
  try {
    execFileSync('docker', ['rm', '-f', `agent-builder-agents-prod-${short}`], { stdio: 'ignore' })
  } catch {
    /* container may not exist */
  }
}
