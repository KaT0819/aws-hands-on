// KeyValueStore で契約を確認する関数の試験。KeyValueStore は差し替え、AWS は呼ばない。
import { describe, expect, it, vi } from 'vitest';
import { loadHandler, readSource, sha256, viewerRequest } from './load-function.js';

const SOURCE = readSource('kvs-check.js', 'pages.js');
const COOKIE = 'dummy-cookie-for-test';

function setup(store, { exists } = {}) {
  const get = vi.fn(async (key) => {
    // キーがないときに get() が失敗する動きを再現する。
    if (!(key in store)) throw new Error('KeyNotFound');
    return store[key];
  });
  const kvs = { get, exists: exists ?? vi.fn(async (key) => key in store) };
  return { get, ...loadHandler(SOURCE, { kvs: () => kvs }) };
}

describe('KeyValueStore での確認', () => {
  it('契約中なら、リクエストをそのまま通す', async () => {
    const { handler } = setup({ [sha256(COOKIE)]: 'active' });
    const event = viewerRequest(COOKIE, '/kvs/report.html');
    expect(await handler(event)).toBe(event.request);
  });

  it('契約が切れていれば 403 を返す', async () => {
    const { handler } = setup({ [sha256(COOKIE)]: 'expired' });
    expect((await handler(viewerRequest(COOKIE))).statusCode).toBe(403);
  });

  it('登録がなければ 403 を返す', async () => {
    const { handler } = setup({});
    expect((await handler(viewerRequest(COOKIE))).statusCode).toBe(403);
  });

  it('Cookie がなければ、読み取らずに 403 を返す', async () => {
    const { handler, get } = setup({});
    expect((await handler(viewerRequest())).statusCode).toBe(403);
    expect(get).not.toHaveBeenCalled();
  });

  it('読み取りに失敗したら、503 と確認できない案内を返す', async () => {
    const { handler } = setup({}, { exists: async () => { throw new Error('unavailable'); } });
    const res = await handler(viewerRequest(COOKIE));
    expect(res.statusCode).toBe(503);
    expect(res.headers['cache-control'].value).toBe('no-store');
  });
});
