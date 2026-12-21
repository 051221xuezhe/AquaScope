import { defineConfig, devices } from '@playwright/test'

const mockBaseUrl = 'http://127.0.0.1:4173'
const acceptanceUrl = process.env.AQUASCOPE_ACCEPTANCE_URL

export default defineConfig({
  testDir: './e2e',
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  workers: process.env.CI ? 1 : undefined,
  // 失败时保留截图与追踪；CI 会把 test-results 与 playwright-report 作为 artifact 上传
  reporter: [['list'], ['html', { open: 'never', outputFolder: 'playwright-report' }]],
  outputDir: 'test-results',
  timeout: 30_000,
  expect: { timeout: 7_000 },
  use: {
    ...devices['Desktop Chrome'],
    locale: 'zh-CN',
    viewport: { width: 1440, height: 900 },
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'off',
  },
  projects: [
    {
      name: 'mock',
      testMatch: '*.spec.ts',
      use: { baseURL: mockBaseUrl },
    },
    {
      name: 'acceptance',
      testMatch: 'acceptance/*.spec.ts',
      use: { baseURL: acceptanceUrl ?? 'http://127.0.0.1:5173' },
    },
  ],
  // 固定响应用例不需要后端；真实验收时设置 AQUASCOPE_ACCEPTANCE_URL 跳过内置预览服务
  webServer: acceptanceUrl
    ? undefined
    : {
        command: 'node ./scripts/e2e-server.mjs',
        url: mockBaseUrl,
        reuseExistingServer: !process.env.CI,
        timeout: 180_000,
        stdout: 'pipe',
        stderr: 'pipe',
      },
})
