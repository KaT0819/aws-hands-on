"""月額と、計算できなかった項目から、変更を止める理由を返す。AWS は呼ばない。"""


def judge(total, limit, problems):
    # 理由が 1 つもなければ通過。
    reasons = []
    # 計算できなかった項目は合計に入っていない。合計が上限より低くても、通さない。
    if problems:
        reasons.append(f"計算できない項目が {len(problems)} 件あり、合計に含まれていない")
    if total > limit:
        reasons.append(f"月額 {total:.2f} USD が、上限の {limit} USD を超えている")
    return reasons
