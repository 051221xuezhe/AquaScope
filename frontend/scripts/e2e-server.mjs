/**
 * 端到端测试专用预览服务：先 vite build，再以 4173 端口 preview。
 * 由 playwright.config.ts 的 webServer 调用，不依赖全局命令。
 */
import { build, preview } from 'vite'

const port = Number(process.env.E2E_PORT ?? 4173)

async function main() {
  console.log('[e2e] 构建前端…')
  await build({ logLevel: 'warn' })
  const server = await preview({
    preview: { host: '127.0.0.1', port, strictPort: true },
    logLevel: 'warn',
  })
  const shutdown = async () => {
    await server.close()
    process.exit(0)
  }
  process.on('SIGINT', shutdown)
  process.on('SIGTERM', shutdown)
  console.log(`[e2e] 预览服务已就绪：http://127.0.0.1:${port}`)
}

main().catch((error) => {
  console.error('[e2e] 预览服务启动失败：', error)
  process.exit(1)
})
