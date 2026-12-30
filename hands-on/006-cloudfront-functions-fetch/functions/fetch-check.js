import cf from 'cloudfront';
import crypto from 'crypto';

// 閲覧者のリクエストが届くたびに、キャッシュを見る前に実行される関数（viewer request）。
// 確認先（Lambda の関数 URL）に契約の状態を問い合わせ、契約中のときだけページを返す。

// 確認先のオリジンの ID。infra/cloudfront.tf の origin_id と同じ値にする。
const CHECK_ORIGIN_ID = 'contract-check';
// 閲覧者を見分ける Cookie の名前。__Host- を付けると、Secure と Path=/ が必須になる。
const COOKIE_NAME = '__Host-viewer';

function sha256(text) {
    return crypto.createHash('sha256').update(text).digest('hex');
}

// 契約中なら true、契約が切れていれば false を返す。確認できなければ例外にする。
async function isContractActive(cookieValue) {
    // Cookie の値そのものは送らず、ハッシュ値だけを送る。
    const body = JSON.stringify({ viewer: sha256(cookieValue) });
    const response = await cf.fetch('/v1/check', {
        originId: CHECK_ORIGIN_ID,
        method: 'POST',
        headers: {
            'content-type': 'application/json',
            // Lambda の関数 URL は、本文のハッシュ値がない POST を受け付けない。
            'x-amz-content-sha256': sha256(body),
        },
        body: body,
        // 既定は false で、本文が空になる。
        includeBody: true,
    });
    // 403 や 502 の応答は例外にならないため、ここで止める。
    if (!response.ok) {
        throw new Error('contract check returned ' + response.status);
    }
    const decision = await response.json();
    // true と false 以外は、契約の状態がわからないものとして扱う。
    if (!decision || typeof decision.allowed !== 'boolean') {
        throw new Error('contract check returned an unexpected body');
    }
    return decision.allowed;
}

async function handler(event) {
    const request = event.request;
    const cookie = request.cookies[COOKIE_NAME];
    // Cookie がない閲覧者は、問い合わせずに止める。
    if (!cookie || !cookie.value) {
        return contractEndedPage();
    }

    let active;
    try {
        active = await isContractActive(cookie.value);
    } catch (error) {
        // 確認できないときは見せない。理由はログにだけ残し、閲覧者には返さない。
        console.log('contract check failed: ' + error.name + ': ' + error.message);
        return checkUnavailablePage();
    }
    // 契約中なら、リクエストをそのまま通す（キャッシュがあれば、キャッシュから返る）。
    return active ? request : contractEndedPage();
}
