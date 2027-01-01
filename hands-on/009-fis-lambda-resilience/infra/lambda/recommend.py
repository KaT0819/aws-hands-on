# おすすめ商品を返す関数。FIS で障害を起こす対象はこの関数で、コードには障害のための処理を書かない。
import time

# 検索にかかる時間の代わりに待つ秒数。
# FIS の拡張は、関数の実行中に設定を読みに行く（平均で約 70 ミリ秒）。それより長くして、読み終わる時間を確保する。
LOOKUP_SECONDS = 0.1

# 商品ごとのおすすめ（実際にはデータベースや推薦の仕組みから取る）。
RECOMMENDATIONS = {"P-100": ["P-201", "P-202", "P-203"]}


def lambda_handler(event, context):
    # 検索の代わりに、一定の時間だけ待つ。
    time.sleep(LOOKUP_SECONDS)
    # 商品に合わせたおすすめを返す。登録のない商品では、空の一覧を返す。
    return {"items": RECOMMENDATIONS.get(event["productId"], [])}
