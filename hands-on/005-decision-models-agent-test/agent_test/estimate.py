"""PC で数えたトークン数から、API の費用を見積もる。API は呼ばない。"""

from agent_test import budget


def total(local, model, pilot=()):
    """local は、返事ごとに PC で数えたトークン数。pilot は、試した返事の（PC で数えた数、API の数）の組。"""
    # 差の多くは、要求ごとに決まった量だけ足される分と考え、1 件あたりの差の平均を足す。
    extra = sum(api - counted for counted, api in pilot) / len(pilot) if pilot else 0
    tokens = round(sum(local) + extra * len(local))
    return {"tokens": tokens, "usd": budget.cost_usd(model, tokens, 0)}
