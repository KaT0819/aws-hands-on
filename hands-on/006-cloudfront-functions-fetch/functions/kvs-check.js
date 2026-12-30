import cf from 'cloudfront';
import crypto from 'crypto';

// KeyValueStore に置いた契約の状態を読み、契約中のときだけページを返す関数（viewer request）。

// 関数に関連付けた KeyValueStore。
const store = cf.kvs();
// 閲覧者を見分ける Cookie の名前。fetch-check.js と同じ値にする。
const COOKIE_NAME = '__Host-viewer';

function sha256(text) {
    return crypto.createHash('sha256').update(text).digest('hex');
}

async function handler(event) {
    const request = event.request;
    const cookie = request.cookies[COOKIE_NAME];
    // Cookie がない閲覧者は、読み取らずに止める。
    if (!cookie || !cookie.value) {
        return contractEndedPage();
    }

    let active = false;
    try {
        const key = sha256(cookie.value);
        // get() はキーがないと例外になる。登録がない場合と、読めない場合を分けるため、先に有無を見る。
        if (await store.exists(key)) {
            active = (await store.get(key)) === 'active';
        }
    } catch (error) {
        // 確認できないときは見せない。
        console.log('contract check failed: ' + error.name + ': ' + error.message);
        return checkUnavailablePage();
    }
    return active ? request : contractEndedPage();
}
