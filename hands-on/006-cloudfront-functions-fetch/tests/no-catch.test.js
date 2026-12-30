// 失敗への対応を書かない関数の試験。比較のために使うので、足りない動きをそのまま確かめる。
import { describe, expect, it } from 'vitest';
import { loadHandler, readSource, viewerRequest } from './load-function.js';

const SOURCE = readSource('no-catch.js', 'pages.js');

function setup(fetchImpl) {
  return loadHandler(SOURCE, { fetch: fetchImpl });
}

describe('try / catch がない関数', () => {
  it('契約中なら通し、契約が切れていれば 403 を返す', async () => {
    const event = viewerRequest('dummy');
    const allowed = setup(async () => ({ ok: true, json: async () => ({ allowed: true }) }));
    expect(await allowed.handler(event)).toBe(event.request);
    const denied = setup(async () => ({ ok: true, json: async () => ({ allowed: false }) }));
    expect((await denied.handler(event)).statusCode).toBe(403);
  });

  it('時間切れのエラーを処理しない', async () => {
    const { handler } = setup(async () => { throw new Error('TimeoutError'); });
    await expect(handler(viewerRequest('dummy'))).rejects.toThrow('TimeoutError');
  });

  it('呼び出しを拒否した応答を、契約切れと区別できない', async () => {
    const { handler } = setup(async () => ({
      ok: false,
      status: 403,
      json: async () => ({ Message: 'Forbidden' }),
    }));
    expect((await handler(viewerRequest('dummy'))).statusCode).toBe(403);
  });
});
