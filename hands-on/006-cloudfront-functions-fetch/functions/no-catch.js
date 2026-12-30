import cf from 'cloudfront';
import crypto from 'crypto';

// 比較用。確認に失敗したときの処理（try / catch と、応答の状態の確認）を書いていない関数。
// 実際の配信では使わない。

function sha256(text) {
    return crypto.createHash('sha256').update(text).digest('hex');
}

async function handler(event) {
    const request = event.request;
    const cookie = request.cookies['__Host-viewer'];
    if (!cookie || !cookie.value) {
        return contractEndedPage();
    }

    const body = JSON.stringify({ viewer: sha256(cookie.value) });
    // 時間切れなどで例外になると、関数の実行が失敗する。
    const response = await cf.fetch('/v1/check', {
        originId: 'contract-check',
        method: 'POST',
        headers: { 'content-type': 'application/json', 'x-amz-content-sha256': sha256(body) },
        body: body,
        includeBody: true,
    });
    // 403 や 502 の応答かどうかを見ずに、本文を読んでいる。
    const decision = await response.json();
    return decision.allowed ? request : contractEndedPage();
}
