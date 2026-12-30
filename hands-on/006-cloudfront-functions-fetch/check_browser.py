# ブラウザでページを開いたまま契約を切り、次の表示で止まるかを確かめる。画面を images/ に保存する。
from pathlib import Path

from playwright.sync_api import sync_playwright

from report_gate import viewers
from report_gate.settings import required, stores
from report_gate.web import COOKIE_NAME

IMAGES = Path(__file__).parent / "images"
# 案内のページは短いので、上の部分だけを保存する。
NOTICE = {"x": 0, "y": 0, "width": 900, "height": 240}


def open_as(browser, domain, token):
    # 閲覧者ごとに、別の Cookie とキャッシュを持つブラウザの環境を作る。
    context = browser.new_context(viewport={"width": 900, "height": 560}, device_scale_factor=2)
    context.add_cookies([{
        "name": COOKIE_NAME,
        "value": token,
        "url": f"https://{domain}/",
        "secure": True,  # HTTPS のときだけ送る
        "httpOnly": True,  # ページの JavaScript から読めないようにする
        "sameSite": "Lax",  # ほかのサイトからの読み込みでは送らない
    }])
    return context


def show(label, response, page):
    cache = response.headers.get("x-cache", "-")
    control = response.headers.get("cache-control", "-")
    print(f"{label}: {response.status} 「{page.title()}」 [x-cache: {cache}] [cache-control: {control}]", flush=True)


def main():
    domain = required("SITE_DOMAIN")
    url = f"https://{domain}/fetch/report.html"
    tokens = viewers.load()
    dynamo = stores()["dynamodb"]
    key = viewers.digest(tokens["active"])
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        context = open_as(browser, domain, tokens["active"])
        page = context.new_page()
        try:
            show("契約中に開く", page.goto(url), page)
            show("もう一度開く", page.reload(), page)
            page.screenshot(path=IMAGES / "01-browser-active.png")
            # ブラウザを開いたまま、契約を切る。
            dynamo.set(key, "expired")
            print("--- 契約を切った ---")
            show("再読み込み", page.reload(), page)
            page.screenshot(path=IMAGES / "02-browser-expired.png", clip=NOTICE)
            tab = context.new_page()
            show("別のタブで開く", tab.goto(url), tab)
        finally:
            dynamo.set(key, "active")
        # 契約中のページから別のページへ移り、契約が切れたあとに「戻る」で開く。
        try:
            page.goto(url)
            page.goto(f"https://{domain}/open/report.html")
            dynamo.set(key, "expired")
            show("「戻る」で開く", page.go_back(), page)
        finally:
            dynamo.set(key, "active")
        # 契約中だが、確認先がエラーになる閲覧者。allow_faults=true のときだけエラーになる。
        page = open_as(browser, domain, tokens["fault-error"]).new_page()
        show("確認先がエラー", page.goto(url), page)
        page.screenshot(path=IMAGES / "03-browser-unavailable.png", clip=NOTICE)
        browser.close()


if __name__ == "__main__":
    main()
