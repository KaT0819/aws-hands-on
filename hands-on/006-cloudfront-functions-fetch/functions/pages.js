// 案内のページ。infra/cloudfront.tf が、確認用の関数の後ろにつなげて 1 つの関数にする。

function noticePage(statusCode, statusDescription, title, message) {
    return {
        statusCode: statusCode,
        statusDescription: statusDescription,
        headers: {
            'content-type': { value: 'text/html; charset=utf-8' },
            // 案内のページを、ブラウザにも途中のキャッシュにも残さない。
            'cache-control': { value: 'no-store' },
        },
        body:
            '<!doctype html><html lang="ja"><head><meta charset="utf-8">' +
            '<meta name="viewport" content="width=device-width"><title>' + title + '</title>' +
            '<style>body{font-family:system-ui,sans-serif;max-width:40rem;margin:4rem auto;padding:0 1rem;' +
            'line-height:1.8;color:#1f2328}h1{font-size:1.5rem}</style></head><body><h1>' + title +
            '</h1><p>' + message + '</p></body></html>',
    };
}

// 契約が切れている場合と、契約の登録がない場合。
function contractEndedPage() {
    return noticePage(
        403,
        'Forbidden',
        'ご契約を確認できませんでした',
        'このレポートは、ご契約中の方だけがご覧になれます。契約の更新については、担当者にお問い合わせください。',
    );
}

// 契約の状態を確認できなかった場合。契約が切れたとは限らない。
function checkUnavailablePage() {
    return noticePage(
        503,
        'Service Unavailable',
        'ただいま契約を確認できません',
        'ご契約の状態を確認する処理で、問題が起きています。時間をおいて、もう一度開いてください。',
    );
}
