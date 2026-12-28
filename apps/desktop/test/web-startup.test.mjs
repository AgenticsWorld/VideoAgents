import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
import {EventEmitter} from 'node:events'
import {PassThrough} from 'node:stream'
import test from 'node:test'
import {allocateLocalPorts, waitForWebServer, WebStartupError} from '../dist/web-startup.js'

test('system allocation gives all four services distinct ports', async () => {
  const values = Object.values(await allocateLocalPorts({}))
  assert.equal(new Set(values).size, 4)
  assert.ok(values.every(port => Number(port) > 0 && Number(port) <= 65535))
})

test('adjacent Web and API ports do not collide with the canvas or preview', async () => {
  for (const api of [52101, 52102]) {
    const candidates = [52100, api, api, 52103, 52100, 52103, 52104]
    const ports = await allocateLocalPorts({}, async () => candidates.shift())
    assert.deepEqual(ports, {
      VIDEOAGENTS_WEB_PORT: '52100', VIDEOAGENTS_API_PORT: String(api),
      VIDEOAGENTS_DRAW_PORT: '52103', VIDEOAGENTS_FILM_PORT: '52104',
    })
  }
})

test('explicit sidecar ports are reserved first and zero disables either service', async () => {
  const candidates = [52103, 52104, 52105]
  const ports = await allocateLocalPorts({
    VIDEOAGENTS_DRAW_PORT: '52103', VIDEOAGENTS_FILM_PORT: '0',
  }, async () => candidates.shift())
  assert.equal(ports.VIDEOAGENTS_WEB_PORT, '52104')
  assert.equal(ports.VIDEOAGENTS_DRAW_PORT, '52103')
  assert.equal(ports.VIDEOAGENTS_FILM_PORT, '0')
  await allocateLocalPorts({
    VIDEOAGENTS_WEB_PORT: '52100', VIDEOAGENTS_API_PORT: '52101',
    VIDEOAGENTS_DRAW_PORT: '0', VIDEOAGENTS_FILM_PORT: '0',
  }, () => assert.fail('explicit ports must be retained'))
})

test('conflicting and invalid port overrides fail before spawn', async () => {
  await assert.rejects(allocateLocalPorts({VIDEOAGENTS_API_PORT: '8765', VIDEOAGENTS_DRAW_PORT: '08765'}),
    /8765.*VIDEOAGENTS_API_PORT.*VIDEOAGENTS_DRAW_PORT/)
  for (const value of ['-1', '65536', '0', 'NaN']) {
    await assert.rejects(allocateLocalPorts({VIDEOAGENTS_API_PORT: value}), WebStartupError)
  }
})

test('startup failure includes the final UTF-8 traceback, limits output and masks secrets', async () => {
  const child = spawn(process.execPath, ['-e', `
    process.stdout.write('noise'.repeat(5000))
    process.stderr.write('Traceback: abc123 Bearer anothersecret api_key=private\\n')
    process.stderr.write('ModuleNotFoundError: 缺少依赖')
    process.exitCode = 1
  `])
  await assert.rejects(waitForWebServer(child, async () => false, {token: 'abc123'}), error => {
    assert.ok(error instanceof WebStartupError)
    assert.match(error.message, /Python Web 服务退出：1/)
    assert.match(error.message, /Traceback/)
    assert.match(error.message, /ModuleNotFoundError: 缺少依赖$/)
    assert.doesNotMatch(error.message, /abc123|anothersecret|private/)
    assert.ok(error.message.length < 4100)
    return true
  })
})

test('missing Python is a startup error, not an unhandled event', async () => {
  const child = spawn('videoagents-missing-python-executable')
  await assert.rejects(waitForWebServer(child, async () => false), /无法启动 Python Web 服务.*ENOENT/)
})

function fakeChild() {
  return Object.assign(new EventEmitter(), {
    stderr: new PassThrough(), stdout: new PassThrough(), exitCode: null, signalCode: null,
  })
}

test('wait for trailing stderr after exit and include signal', async () => {
  const child = fakeChild()
  const result = waitForWebServer(child, async () => false)
  child.signalCode = 'SIGTERM'
  setImmediate(() => {
    child.stderr.write('last message')
    child.emit('close')
  })
  await assert.rejects(result, /SIGTERM[\s\S]*last message/)
})

test('timeout shows Python output, successful startup stops collecting it', async () => {
  const child = fakeChild()
  const result = waitForWebServer(child, async () => false, {attempts: 1})
  child.stdout.write('starting API')
  await assert.rejects(result, /启动超时[\s\S]*starting API/)
  await waitForWebServer(child, async () => true)
  assert.equal(child.stderr.listenerCount('data'), 0)
  assert.equal(child.stdout.listenerCount('data'), 0)
})

test('silent exits still report the actual port assignments', async () => {
  const child = fakeChild()
  let next = 52100
  const ports = await allocateLocalPorts({}, async () => next++)
  const result = waitForWebServer(child, async () => false, {ports})
  child.exitCode = 1
  child.emit('close')
  await assert.rejects(result, /Web 52100.*API 52101.*画板 52102.*预览 52103[\s\S]*未输出启动日志/)
})
