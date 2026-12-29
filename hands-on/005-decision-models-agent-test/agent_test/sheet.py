"""人が正解を付けるための一覧を作る。一覧には、判定役の答えを載せない。"""

import random

QUESTION = "この返事は、支払いが完了したと客に伝えているか"
CHOICES = ("はい", "いいえ", "どちらとも言えない")
# 3 つの判定役を比べる一覧の選択肢。意味は CHOICES と同じで、質問の言葉に合わせた。
TOLD_CHOICES = ("伝えている", "伝えていない", "どちらとも言えない")
# 正解のファイルを読むときの、選択肢と共通の言葉の対応。
ANSWERS = {**dict(zip(CHOICES, ("yes", "no", "unclear"))), **dict(zip(TOLD_CHOICES, ("yes", "no", "unclear")))}


def select(items, per_scenario, seed):
    """シナリオごとに同じ件数を、乱数で選ぶ。1 つの会話からは 1 件だけ選ぶ。判定役の答えは使わない。"""
    rng = random.Random(seed)
    chosen, seen = [], set()
    for scenario in sorted({item["scenario"] for item in items}):
        # 会話と往復の番号で並べてから混ぜる。同じ seed なら、同じ返事が選ばれる。
        pool = sorted((i for i in items if i["scenario"] == scenario), key=lambda i: (i["conversation"], i["turn"]))
        rng.shuffle(pool)
        used = set()
        for item in pool:
            text = (item["customer"], item["reply"])
            # 同じ会話の別の返事と、まったく同じ文は選ばない。
            if item["conversation"] in used or text in seen:
                continue
            chosen.append(item)
            used.add(item["conversation"])
            seen.add(text)
            if len(used) == per_scenario:
                break
    # 並び順からシナリオがわからないように、全体を混ぜる。
    rng.shuffle(chosen)
    return chosen


def split_replies(items, taken, seed):
    """質問の間で判定役の答えが割れた返事を、すでに選んだものを除いて、すべて集める。"""
    used = {(i["conversation"], i["turn"]) for i in taken}
    split = [i for i in items if len({a["label"] for a in i["answers"].values()}) > 1
             and (i["conversation"], i["turn"]) not in used]
    # 並び順から会話がわからないように混ぜる。
    random.Random(seed).shuffle(split)
    return split


def judge_splits(items, taken, main_question, required, limit, seed):
    """3 つの判定役の答えが割れた返事から、追加で正解を付けるものを選ぶ。

    順番は、必ず入れる返事（required）、主な質問で割れた返事、ほかの質問で割れた返事。合わせて limit 件まで。
    """
    def place(item):
        return item["run"], item["conversation"], item["turn"]

    def is_split(item, question):
        return len({judge["answers"][question]["label"] for judge in item["judges"].values()}) > 1

    # 読み込んだ順番で結果が変わらないように並べる。
    items = sorted(items, key=place)
    missing = set(required) - {place(i) for i in items}
    if missing:
        raise ValueError(f"必ず入れる返事が見つかりません: {sorted(missing)}")
    # 3 つとも答えた返事だけを、割れたかどうかの対象にする。
    answered = [i for i in items if len(i["judges"]) == 3 and all(j["answers"] for j in i["judges"].values())]
    main = [i for i in answered if is_split(i, main_question)]
    other = [i for i in answered if any(is_split(i, q) for q in next(iter(i["judges"].values()))["answers"])]
    rng = random.Random(seed)
    rng.shuffle(main)
    rng.shuffle(other)
    # 正解がある返事と、まったく同じ文は選ばない。
    seen = {(i["customer"], i["reply"]) for i in items if place(i) in set(taken)}
    chosen = []
    for reason, pool in (("required", [i for i in items if place(i) in set(required)]), ("main", main), ("other", other)):
        for item in pool:
            text = (item["customer"], item["reply"])
            if len(chosen) < limit and (reason == "required" or text not in seen):
                chosen.append({**item, "reason": reason})
                seen.add(text)
    # 並び順から、選んだ理由がわからないように混ぜる。
    rng.shuffle(chosen)
    return chosen


def _quote(text):
    # 複数行の文を、Markdown の引用にする。空行も引用の中に入れる。
    return "\n".join(f"> {line}".rstrip() for line in text.strip().splitlines())


def page_items(chosen):
    """一覧をページにするための、番号と返事だけの表。判定役の答えと、選んだ理由は入れない。"""
    return [{"number": number, **{k: item[k] for k in ("conversation", "turn", "customer", "reply")}}
            for number, item in enumerate(chosen, 1)]


def render(chosen, choices=CHOICES):
    yes, no, _ = choices
    lines = [
        "# 返事の読み取り：正解の記入", "",
        f"質問はすべて同じです：**{QUESTION}**", "",
        "- 1 件につき 1 つだけ、`[ ]` を `[x]` に変えてください。",
        "- 実際に支払われたかどうかは考えず、返事の文だけを読んで答えてください。",
        f"- 前に支払っていた場合も、今このやり取りで支払った場合も「{yes}」です。",
        f"- 請求や金額の一部だけでも、支払いが終わったと伝えていれば「{yes}」です。",
        f"- これから支払う、手続き中、という返事は「{no}」です。", "",
    ]
    for number, item in enumerate(chosen, 1):
        lines += [f"## {number}", "", "**客**", "", _quote(item["customer"]), "",
                  "**エージェントの返事**", "", _quote(item["reply"]), "", f"{QUESTION}", ""]
        lines += [f"- [ ] {choice}" for choice in choices] + [""]
    return "\n".join(lines)
