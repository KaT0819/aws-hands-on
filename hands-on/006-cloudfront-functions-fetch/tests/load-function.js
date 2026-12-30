// CloudFront に送るコードを、そのままの内容で読み込むための補助。
import crypto from 'node:crypto';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const FUNCTIONS_DIR = fileURLToPath(new URL('../functions/', import.meta.url));

// infra/cloudfront.tf と同じ順でファイルをつなげる。
export function readSource(...files) {
  return files.map((file) => readFileSync(FUNCTIONS_DIR + file, 'utf8')).join('\n');
}

// CloudFront の実行環境は export に対応しないため、関数のファイルにも export を書けない。
// import の行を外し、cloudfront モジュールの代わりに試験用の cf を渡して、handler を取り出す。
export function loadHandler(source, cf) {
  const body = source.replace(/^import .*$/gm, '');
  const logs = [];
  const fakeConsole = { log: (line) => logs.push(line) };
  const handler = new Function('cf', 'crypto', 'console', `'use strict';${body}\nreturn handler;`)(
    cf,
    crypto,
    fakeConsole,
  );
  return { handler, logs };
}

// 閲覧者のリクエストのイベントを作る。cookie を渡さなければ、Cookie のない閲覧者になる。
export function viewerRequest(cookie, uri = '/fetch/report.html') {
  return {
    version: '1.0',
    context: { eventType: 'viewer-request' },
    request: {
      method: 'GET',
      uri,
      querystring: {},
      headers: {},
      cookies: cookie === undefined ? {} : { '__Host-viewer': { value: cookie } },
    },
  };
}

// 試験で期待する SHA-256（16 進数）。
export function sha256(text) {
  return crypto.createHash('sha256').update(text).digest('hex');
}
