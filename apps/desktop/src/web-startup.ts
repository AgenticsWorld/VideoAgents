import type {ChildProcess} from 'node:child_process'
import net from 'node:net'
import {setTimeout as delay} from 'node:timers/promises'

const portKeys = [
  'VIDEOAGENTS_WEB_PORT', 'VIDEOAGENTS_API_PORT', 'VIDEOAGENTS_DRAW_PORT', 'VIDEOAGENTS_FILM_PORT',
] as const
export type LocalPorts = Record<typeof portKeys[number], string>

export class WebStartupError extends Error {}

function findAvailablePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const server = net.createServer()
    server.once('error', reject)
    server.listen(0, '127.0.0.1', () => {
      const address = server.address()
      server.close(error => {
        if (error) reject(error)
        else if (address && typeof address === 'object') resolve(address.port)
        else reject(new WebStartupError('未能分配本地端口'))
      })
    })
  })
}

export async function allocateLocalPorts(env: NodeJS.ProcessEnv, nextPort = findAvailablePort): Promise<LocalPorts> {
  const ports = {} as LocalPorts
  const used = new Map<number, string>()
  // 先保留所有显式端口。桌面端四个服务独立分配，避免 Web + 1、Web + 2 与 API 重叠。
  for (const key of portKeys) {
    const value = env[key]?.trim()
    if (!value) continue
    const port = Number(value)
    const optional = key === 'VIDEOAGENTS_DRAW_PORT' || key === 'VIDEOAGENTS_FILM_PORT'
    if (!/^\d+$/.test(value) || port > 65535 || (!optional && !port)) {
      throw new WebStartupError(`无效的本地端口 ${key}=${value}`)
    }
    if (used.has(port)) throw new WebStartupError(`端口 ${port} 冲突，请为 ${used.get(port)} 和 ${key} 指定不同端口`)
    if (port) used.set(port, key)
    ports[key] = String(port)
  }
  for (const key of portKeys) {
    if (ports[key]) continue
    for (let attempt = 0; attempt < 32; attempt++) {
      const port = await nextPort()
      if (used.has(port)) continue
      used.set(port, key)
      ports[key] = String(port)
      break
    }
    if (!ports[key]) throw new WebStartupError(`未能为 ${key} 分配独立端口`)
  }
  return ports
}

// stdout 可能很吵，单独保留 stderr 的末尾，避免淹没 Python 异常和 API 子进程的回溯。
export async function waitForWebServer(
  child: ChildProcess, healthy: () => Promise<boolean>,
  {token = '', ports, attempts = 60}: {token?: string; ports?: LocalPorts; attempts?: number} = {},
): Promise<void> {
  let stderr = '', stdout = ''
  let spawnError: Error | undefined
  const closed = new Promise<void>(resolve => child.once('close', () => resolve()))
  child.once('error', error => {spawnError = error})
  const onErrorOutput = (text: string) => { stderr = (stderr + text).slice(-8192) }
  const onOutput = (text: string) => { stdout = (stdout + text).slice(-2048) }
  child.stderr?.setEncoding('utf8').on('data', onErrorOutput)
  child.stdout?.setEncoding('utf8').on('data', onOutput)

  try {
    for (let attempt = 0; attempt < attempts; attempt++) {
      const ready = await healthy()
      if (spawnError || child.exitCode !== null || child.signalCode !== null) break
      if (ready) return
      await Promise.race([closed, delay(500)])
    }
    // exit 可能先于最后一段 stderr。子进程继承管道时 close 也可能迟迟不来。
    if (child.exitCode !== null || child.signalCode !== null) await Promise.race([closed, delay(500)])
    const reason = spawnError ? `无法启动 Python Web 服务：${spawnError.message}`
      : child.signalCode ? `Python Web 服务被终止：${child.signalCode}`
      : child.exitCode !== null ? `Python Web 服务退出：${child.exitCode}`
      : 'Python Web 服务启动超时'
    const output = [stdout.trim(), stderr.trim()].filter(Boolean).join('\n')
    const safe = (token ? output.replaceAll(token, '[已隐藏]') : output)
      .replace(/\x1b\[[0-9;]*m/g, '')
      .replace(/(Bearer\s+|(?:token|api[_-]?key|password|VIDEOAGENTS_USER_JWT)["']?\s*[:=]\s*["']?)[^\s"',&]+/gi, '$1[已隐藏]')
    const detail = safe.length > 4000 ? '…\n' + safe.slice(-4000) : safe
    const summary = ports
      ? [reason, `Web ${ports.VIDEOAGENTS_WEB_PORT} · API ${ports.VIDEOAGENTS_API_PORT} · 画板 ${ports.VIDEOAGENTS_DRAW_PORT} · 预览 ${ports.VIDEOAGENTS_FILM_PORT}`]
      : [reason]
    throw new WebStartupError(`${summary.join('\n')}\n\n${detail || 'Python 未输出启动日志。'}`)
  } finally {
    child.stderr?.off('data', onErrorOutput)
    child.stdout?.off('data', onOutput)
  }
}
