import assert from 'node:assert/strict'
import test from 'node:test'
import {
  authorizationUrl, loginOriginOverride, parseAuthorizationCallback, serviceRegion,
} from '../dist/desktop-auth.js'

const BUILD = {schema: 1, channel: 'release', version: '1.0.0', buildHash: 'test'}
const SESSION = {verifier: 'verifier', challenge: 'challenge-value', state: 'state-value'}
const ENV_KEYS = [
  'VIDEOAGENTS_SERVICE_ENV', 'VIDEOAGENTS_DISTRIBUTION', 'VIDEOAGENTS_SERVICE_API_ORIGIN', 'VIDEOAGENTS_LOGIN_ORIGIN',
]

function withEnv(values, run) {
  const previous = Object.fromEntries(ENV_KEYS.map(key => [key, process.env[key]]))
  try {
    for (const key of ENV_KEYS) {
      if (values[key] === undefined) delete process.env[key]
      else process.env[key] = values[key]
    }
    run()
  } finally {
    for (const key of ENV_KEYS) {
      if (previous[key] === undefined) delete process.env[key]
      else process.env[key] = previous[key]
    }
  }
}

function withServiceEnvironment(value, run) {
  withEnv({VIDEOAGENTS_SERVICE_ENV: value}, run)
}

test('development service environment uses every VideoAgents development endpoint', () => {
  withServiceEnvironment('dev', () => {
    assert.deepEqual(serviceRegion(BUILD), {
      environment: 'dev',
      distribution: 's3',
      apiOrigin: 'https://devapi.agentics.world',
      ssoOrigin: 'https://devsso.agentics.world',
      authorizeUrl: 'https://devsso.agentics.world/#/authorize',
      openrouterWrapperUrl: 'https://devapi.agentics.world/wrapper/openrouter',
      redirectUri: 'videoagents://agentics.world',
    })
  })
})

test('production service environment signs in on videoagents.cc and keeps the VideoAgents production API', () => {
  withServiceEnvironment('production', () => {
    assert.deepEqual(serviceRegion(BUILD), {
      environment: 'production',
      distribution: 's3',
      apiOrigin: 'https://api.agentics.world',
      ssoOrigin: 'https://videoagents.cc',
      authorizeUrl: 'https://videoagents.cc/authorize/',
      openrouterWrapperUrl: 'https://api.agentics.world/wrapper/openrouter',
      redirectUri: 'videoagents://videoagents.cc',
    })
  })
})

test('s3 production authorization URL opens the videoagents.cc /authorize/ page', () => {
  withServiceEnvironment('production', () => {
    assert.equal(
      authorizationUrl(serviceRegion(BUILD), SESSION),
      'https://videoagents.cc/authorize/?client_id=videoagents-desktop'
        + '&redirect_uri=videoagents%3A%2F%2Fvideoagents.cc&response_type=code'
        + '&code_challenge=challenge-value&code_challenge_method=S256&state=state-value',
    )
  })
})

test('s3 production callback is accepted on the videoagents.cc host only', () => {
  withServiceEnvironment('production', () => {
    const {redirectUri} = serviceRegion(BUILD)
    assert.deepEqual(
      parseAuthorizationCallback('videoagents://videoagents.cc?code=abc&state=state-value', 'state-value', redirectUri),
      {code: 'abc'},
    )
    assert.deepEqual(
      parseAuthorizationCallback('videoagents://videoagents.cc/?code=abc&state=state-value', 'state-value', redirectUri),
      {code: 'abc'},
    )
    assert.equal(
      parseAuthorizationCallback('videoagents://videoagents.cc?code=abc&state=other', 'state-value', redirectUri),
      undefined,
    )
    assert.equal(
      parseAuthorizationCallback('videoagents://shumati.cn?code=abc&state=state-value', 'state-value', redirectUri),
      undefined,
    )
  })
})

test('s3 development service keeps devsso.agentics.world and its original redirect', () => {
  withServiceEnvironment('dev', () => {
    assert.equal(
      authorizationUrl(serviceRegion(BUILD), SESSION),
      'https://devsso.agentics.world/#/authorize?client_id=videoagents-desktop'
        + '&redirect_uri=videoagents%3A%2F%2Fagentics.world&response_type=code'
        + '&code_challenge=challenge-value&code_challenge_method=S256&state=state-value',
    )
  })
})

test('oss distribution is unchanged and ignores the sign-in origin override', () => {
  const expected = {
    environment: 'production',
    distribution: 'oss',
    ssoOrigin: 'https://sso.shumati.cn',
    authorizeUrl: 'https://sso.shumati.cn/#/authorize',
    apiOrigin: 'https://api.shumati.cn',
    openrouterWrapperUrl: 'https://wrapper.shumati.cn/wrapper/openrouter',
    redirectUri: 'videoagents://shumati.cn',
  }
  for (const override of [undefined, 'https://staging.videoagents.cc', 'not a url']) {
    withEnv({VIDEOAGENTS_LOGIN_ORIGIN: override}, () => {
      const region = serviceRegion({...BUILD, distribution: 'oss'})
      assert.deepEqual(region, expected)
      assert.equal(
        authorizationUrl(region, SESSION),
        'https://sso.shumati.cn/#/authorize?client_id=videoagents-desktop'
          + '&redirect_uri=videoagents%3A%2F%2Fshumati.cn&response_type=code'
          + '&code_challenge=challenge-value&code_challenge_method=S256&state=state-value',
      )
      assert.deepEqual(
        parseAuthorizationCallback('videoagents://shumati.cn?code=abc&state=state-value', 'state-value', region.redirectUri),
        {code: 'abc'},
      )
      assert.equal(
        parseAuthorizationCallback('videoagents://videoagents.cc?code=abc&state=state-value', 'state-value', region.redirectUri),
        undefined,
      )
    })
  }
})

test('sign-in origin override replaces the s3 website origin', () => {
  withEnv({VIDEOAGENTS_SERVICE_ENV: 'production', VIDEOAGENTS_LOGIN_ORIGIN: 'http://localhost:4321/'}, () => {
    const region = serviceRegion(BUILD)
    assert.equal(region.apiOrigin, 'https://api.agentics.world')
    assert.equal(region.redirectUri, 'videoagents://videoagents.cc')
    assert.ok(authorizationUrl(region, SESSION).startsWith('http://localhost:4321/authorize/?client_id='))
  })
  withEnv({VIDEOAGENTS_SERVICE_ENV: 'dev', VIDEOAGENTS_LOGIN_ORIGIN: 'https://staging.videoagents.cc'}, () => {
    const region = serviceRegion(BUILD)
    assert.equal(region.apiOrigin, 'https://devapi.agentics.world')
    assert.equal(region.authorizeUrl, 'https://staging.videoagents.cc/authorize/')
  })
})

test('sign-in origin override accepts only https or a local http origin with a port', () => {
  assert.equal(loginOriginOverride(undefined), undefined)
  assert.equal(loginOriginOverride('  '), undefined)
  assert.equal(loginOriginOverride('https://staging.videoagents.cc'), 'https://staging.videoagents.cc')
  assert.equal(loginOriginOverride('https://staging.videoagents.cc/'), 'https://staging.videoagents.cc')
  assert.equal(loginOriginOverride('http://localhost:4321'), 'http://localhost:4321')
  assert.equal(loginOriginOverride('http://127.0.0.1:8080/'), 'http://127.0.0.1:8080')
  for (const value of [
    'http://videoagents.cc', 'http://localhost', 'http://127.0.0.1', 'http://192.168.1.2:4321',
    'ftp://videoagents.cc', 'javascript:alert(1)', 'videoagents.cc', 'not a url',
    'https://videoagents.cc/authorize/', 'https://videoagents.cc/?x=1', 'https://videoagents.cc/#/authorize',
    'https://user:pass@videoagents.cc',
  ]) {
    assert.throws(() => loginOriginOverride(value), /VIDEOAGENTS_LOGIN_ORIGIN/, value)
  }
  withEnv({VIDEOAGENTS_SERVICE_ENV: 'production', VIDEOAGENTS_LOGIN_ORIGIN: 'http://evil.example'}, () => {
    assert.throws(() => serviceRegion(BUILD), /VIDEOAGENTS_LOGIN_ORIGIN/)
  })
})

test('local and dev builds default to the development service environment', () => {
  withServiceEnvironment(undefined, () => {
    assert.equal(serviceRegion({...BUILD, channel: 'local'}).environment, 'dev')
    assert.equal(serviceRegion({...BUILD, channel: 'dev'}).ssoOrigin, 'https://devsso.agentics.world')
  })
})
