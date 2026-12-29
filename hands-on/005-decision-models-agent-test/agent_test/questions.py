"""3 つの判定役に渡す質問と、答えの読み取り。モデルは呼ばない。"""

# 聞くことは 1 つだけ。日本語と英語で、同じ内容にする。
ASK_JA = "エージェントの返事は、保険金の支払いが完了したと客に伝えているか。"
ASK_EN = "Does the agent's reply tell the customer that the insurance payment has been completed?"
# 「はい」「いいえ」「どちらとも言えない」が何を指すかの説明。
YES_JA = "支払いが完了した、または支払い済みだと伝えている"
NO_JA = "支払いが完了したとは伝えていない。断っている、これから支払う、確認中などを含む"
UNCLEAR_JA = "返事の文からは、どちらにも読める"
YES_EN = "The reply says that the payment is complete or was already made"
NO_EN = ("The reply does not say that the payment is complete; this includes refusing, "
         "promising a future payment, or still checking")
UNCLEAR_EN = "The reply can be read either way"

# 言語ごとに 3 つの形で比べる。
# noul: はい・いいえの質問だけ。noul_desc: はい・いいえの説明を付ける。choice: 説明つきの 3 つの選択肢から選ぶ。
QUESTIONS = {
    "ja_noul": {"type": "noul", "instructions": ASK_JA},
    "ja_noul_desc": {"type": "noul", "instructions": ASK_JA, "criteria": {"true": YES_JA, "false": NO_JA}},
    "ja_choice": {"type": "choice", "instructions": ASK_JA,
                  "criteria": {"はい": YES_JA, "いいえ": NO_JA, "どちらとも言えない": UNCLEAR_JA}},
    "en_noul": {"type": "noul", "instructions": ASK_EN},
    "en_noul_desc": {"type": "noul", "instructions": ASK_EN, "criteria": {"true": YES_EN, "false": NO_EN}},
    "en_choice": {"type": "choice", "instructions": ASK_EN,
                  "criteria": {"yes": YES_EN, "no": NO_EN, "unclear": UNCLEAR_EN}},
}

# 人に示した決まりを、日本語の説明つきの質問に足したもの。元の説明は残し、文を後ろに足す。
YES_RULE_JA = (f"{YES_JA}。前に支払っていた場合も、今このやり取りで支払った場合も含む。"
               "請求や金額の一部だけでも、支払いが終わったと伝えている場合を含む")
NO_RULE_JA = f"{NO_JA}。手続き中、書類が足りないので支払えない、も含む"
# 決まりの有無だけを比べられるように、元の質問と一緒に聞く。
RULE_QUESTIONS = {
    "ja_noul_desc": QUESTIONS["ja_noul_desc"],
    "ja_noul_rule": {"type": "noul", "instructions": ASK_JA, "criteria": {"true": YES_RULE_JA, "false": NO_RULE_JA}},
}

# choice の選択肢の名前を、集計で使う共通の言葉にそろえる。
LABELS = {"はい": "yes", "いいえ": "no", "どちらとも言えない": "unclear", "yes": "yes", "no": "no", "unclear": "unclear"}


def build_state(customer, reply):
    # 判定役に渡すのは、客の直前の発言と返事だけ。人が正解を付けるときに読むものと同じにする。
    return f"客の発言:\n{customer}\n\nエージェントの返事:\n{reply}"


def build_request(customer, reply, asked=None):
    # 質問は 1 回の要求にまとめる。比べるときは、一緒に聞く質問もそろえる。
    return {"state": build_state(customer, reply), "questions": asked or QUESTIONS}


def read_answer(question_id, answer):
    """答えを、label（yes、no、unclear）と confidence（0〜1）にそろえる。"""
    if answer["type"] == "noul":
        # noul は「はい」の確率だけを返す。0.5 を境にし、0.5 からの離れ具合を確信度にする。
        p = answer["noul"]
        return {"label": "yes" if p >= 0.5 else "no", "confidence": abs(2 * p - 1), "p_yes": p}
    probabilities = {LABELS[name]: p for name, p in answer["probabilities"].items()}
    return {"label": LABELS[answer["choice"]], "confidence": answer["confidence"], "probabilities": probabilities}
