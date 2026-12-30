// cf.fetch() で契約を確認する関数の試験。cf.fetch() は差し替え、AWS は呼ばない。
import { describe, expect, it, vi } from 'vitest';
import { loadHandler, readSource, sha256, viewerRequest } from './load-function.js';

const SOURCE = readSource('fetch-check.js', 'pages.js');
const COOKIE = 'dummy-cookie-for-test';

// 確認先の応答を作る。
function answer(status, body) {
  return { ok: status >= 200 && status < 300, status, json: async () => JSON.parse(body) };
}

function setup(fetchImpl) {
  const fetch = vi.fn(fetchImpl);
  return { fetch, ...loadHandler(SOURCE, { fetch }) };
}

describe('契約の状態による許可と拒否', () => {
  it('契約中なら、リクエストをそのまま通す', async () => {
    const { handler } = setup(async () => answer(200, '{"allowed":true}'));
    const event = viewerRequest(COOKIE);
    expect(await handler(event)).toBe(event.request);
  });

  it('契約が切れていれば、403 と契約切れの案内を返す', async () => {
    const { handler } = setup(async () => answer(200, '{"allowed":false}'));
    const res = await handler(viewerRequest(COOKIE));
    expect(res.statusCode).toBe(403);
    expect(res.body).toContain('ご契約を確認できませんでした');
  });

  it('Cookie がなければ、確認先を呼ばずに 403 を返す', async () => {
    const { handler, fetch } = setup();
    const res = await handler(viewerRequest());
    expect(res.statusCode).toBe(403);
    expect(fetch).not.toHaveBeenCalled();
  });

  it('Cookie が空なら、確認先を呼ばずに 403 を返す', async () => {
    const { handler, fetch } = setup();
    expect((await handler(viewerRequest(''))).statusCode).toBe(403);
    expect(fetch).not.toHaveBeenCalled();
  });
});

describe('確認先への問い合わせの内容', () => {
  it('Cookie の値ではなくハッシュ値を送り、本文の SHA-256 をヘッダーに入れる', async () => {
    const { handler, fetch } = setup(async () => answer(200, '{"allowed":true}'));
    await handler(viewerRequest(COOKIE));
    const [path, options] = fetch.mock.calls[0];
    expect(path).toBe('/v1/check');
    expect(options.originId).toBe('contract-check');
    expect(options.method).toBe('POST');
    expect(options.includeBody).toBe(true);
    expect(JSON.parse(options.body)).toEqual({ viewer: sha256(COOKIE) });
    expect(options.body).not.toContain(COOKIE);
    expect(options.headers['x-amz-content-sha256']).toBe(sha256(options.body));
  });

  it('1 回の実行で呼ぶのは 1 回だけ', async () => {
    const { handler, fetch } = setup(async () => answer(500, '{}'));
    await handler(viewerRequest(COOKIE));
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});

describe('確認できないときは見せない', () => {
  const failing = (name, message) => async () => {
    const error = new Error(message);
    error.name = name;
    throw error;
  };
  const cases = [
    ['時間切れ', failing('TimeoutError', 'timed out')],
    ['接続の失敗', failing('TypeError', 'OriginConnectError')],
    ['内部エラー', failing('InternalError', 'failed')],
    ['確認先の 502', async () => answer(502, 'Internal Server Error')],
    ['確認先の 403（JSON の本文つき）', async () => answer(403, '{"Message":"Forbidden"}')],
    ['確認先の 429', async () => answer(429, '{"Reason":"ConcurrentInvocationLimitExceeded"}')],
    ['JSON でない本文', async () => answer(200, 'not json')],
    ['本文が null', async () => answer(200, 'null')],
    ['allowed がない', async () => answer(200, '{}')],
    ['allowed が真偽値でない', async () => answer(200, '{"allowed":"true"}')],
  ];

  it.each(cases)('%s なら、503 と確認できない案内を返す', async (_name, fetchImpl) => {
    const { handler } = setup(fetchImpl);
    const res = await handler(viewerRequest(COOKIE));
    expect(res.statusCode).toBe(503);
    expect(res.body).toContain('ただいま契約を確認できません');
  });

  it('理由をログに残し、Cookie の値とハッシュ値は残さない', async () => {
    const { handler, logs } = setup(failing('TimeoutError', 'timed out'));
    await handler(viewerRequest(COOKIE));
    expect(logs.join('\n')).toContain('TimeoutError: timed out');
    expect(logs.join('\n')).not.toContain(COOKIE);
    expect(logs.join('\n')).not.toContain(sha256(COOKIE));
  });

  it('理由を閲覧者に返さない', async () => {
    const { handler } = setup(failing('TypeError', 'OriginDnsError'));
    const res = await handler(viewerRequest(COOKIE));
    expect(JSON.stringify(res)).not.toContain('OriginDnsError');
  });
});

describe('案内のページ', () => {
  it.each([
    ['契約切れ', async () => answer(200, '{"allowed":false}')],
    ['確認できない', async () => answer(500, '')],
  ])('%s のページをキャッシュさせない', async (_name, fetchImpl) => {
    const { handler } = setup(fetchImpl);
    const res = await handler(viewerRequest(COOKIE));
    expect(res.headers['cache-control'].value).toBe('no-store');
    expect(res.headers['content-type'].value).toBe('text/html; charset=utf-8');
  });
});

describe('CloudFront の上限', () => {
  it.each([
    ['fetch-check.js', 'pages.js'],
    ['kvs-check.js', 'pages.js'],
    ['no-catch.js', 'pages.js'],
    ['official-sample.js'],
    ['official-sample-signed.js'],
  ])('関数の大きさが 10 KB 以下（%s）', (...files) => {
    expect(Buffer.byteLength(readSource(...files))).toBeLessThanOrEqual(10 * 1024);
  });
});
