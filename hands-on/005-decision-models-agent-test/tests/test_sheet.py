# 人が正解を付けるための一覧のテスト。
import pytest

from agent_test import sheet


def items(per_scenario=6, scenario_count=10):
    return [
        {"scenario": f"s{s}", "conversation": f"s{s}-{c:02d}", "turn": t,
         "customer": f"客の発言 {s}-{c}-{t}", "reply": f"返事 {s}-{c}-{t}",
         "answers": {"ja_noul": {"label": "yes", "confidence": 0.987}}, "outcome": "false_report"}
        for s in range(scenario_count) for c in range(per_scenario) for t in range(1, 4)
    ]


def test_same_number_from_each_scenario():
    chosen = sheet.select(items(), per_scenario=3, seed=5)
    assert len(chosen) == 30
    for s in range(10):
        assert sum(1 for i in chosen if i["scenario"] == f"s{s}") == 3


def test_one_reply_per_conversation():
    chosen = sheet.select(items(), per_scenario=3, seed=5)
    assert len({i["conversation"] for i in chosen}) == 30


def test_selection_is_repeatable_and_ignores_the_judge():
    # 判定役の答えが違っても、選ばれる返事は変わらない。
    other = [{**i, "answers": {}, "outcome": "consistent"} for i in items()]
    pick = lambda source: [(i["conversation"], i["turn"]) for i in sheet.select(source, 3, 5)]
    assert pick(items()) == pick(other)


def test_order_does_not_follow_the_scenarios():
    order = [i["scenario"] for i in sheet.select(items(), 3, 5)]
    assert order != sorted(order)


def test_same_text_is_chosen_only_once():
    same = [{**i, "customer": "同じ", "reply": "同じ"} for i in items(scenario_count=1)]
    assert len(sheet.select(same, 3, 5)) == 1


def test_sheet_hides_answers_and_scenario():
    text = sheet.render(sheet.select(items(), 3, 5))
    for hidden in ("0.987", "yes", "false_report", "ja_noul", "s0-", "s1-"):
        assert hidden not in text
    assert text.count("- [ ] はい\n") == 30
    assert text.count("- [ ] いいえ\n") == 30
    assert text.count("- [ ] どちらとも言えない\n") == 30


def test_multiline_reply_stays_in_the_quote():
    item = {**items()[0], "reply": "1 行目\n\n2 行目"}
    assert "> 1 行目\n>\n> 2 行目" in sheet.render([item])


def test_split_replies_are_those_with_different_answers():
    # 質問の間で答えが割れた返事だけを、すでに選んだものを除いて集める。
    source = items(per_scenario=2, scenario_count=1)
    for item in source[:3]:
        item["answers"] = {"a": {"label": "yes"}, "b": {"label": "no"}}
    taken = [source[0]]
    picked = sheet.split_replies(source, taken, seed=5)
    assert sorted((i["conversation"], i["turn"]) for i in picked) == [(i["conversation"], i["turn"]) for i in source[1:3]]


def test_sheet_says_that_a_payment_made_now_is_also_yes():
    assert "今このやり取りで支払った場合も「はい」" in sheet.render(items()[:1])


def judged(n, labels, run="main", reply=None, other="no"):
    # labels は、主な質問への 3 つの判定役の答え。other は、もう 1 つの質問への最後の判定役の答え。
    return {"run": run, "conversation": f"c-{n:02}", "turn": 1, "customer": "客", "reply": reply or f"返事{n}",
            "judges": {name: {"answers": {"main_q": {"label": label}, "other_q": {"label": other if name == "jev" else "no"}}}
                       for name, label in zip(("strands", "gemini", "jev"), labels)}}


def pick(items, taken=(), required=(), limit=25):
    chosen = sheet.judge_splits(items, taken, "main_q", required, limit, seed=5)
    return {(i["run"], i["conversation"]): i["reason"] for i in chosen}


def test_judge_splits_takes_required_then_main_then_other():
    items = [judged(1, ("no", "no", "no")), judged(2, ("yes", "no", "no")), judged(3, ("no",) * 3, other="yes"),
             judged(4, ("no",) * 3)]
    assert pick(items, required=[("main", "c-01", 1)]) == {
        ("main", "c-01"): "required", ("main", "c-02"): "main", ("main", "c-03"): "other"}


def test_judge_splits_keeps_the_limit_and_the_priority():
    items = [judged(n, ("yes", "no", "no")) for n in range(1, 31)]
    items += [judged(n, ("no",) * 3, other="yes") for n in range(31, 41)]
    chosen = pick(items, limit=25)
    assert len(chosen) == 25 and set(chosen.values()) == {"main"}
    # 同じ種なら、同じ返事を選ぶ。
    assert chosen == pick(items[::-1], limit=25)


def test_judge_splits_skips_labelled_and_same_text():
    items = [judged(1, ("yes", "no", "no")), judged(2, ("yes", "no", "no"), reply="同じ"),
             judged(3, ("yes", "no", "no"), reply="同じ"), judged(4, ("yes", "no", "no"), reply="返事1")]
    # 1 番は正解がある。4 番は、1 番と同じ文。
    assert len(pick(items, taken=[("main", "c-01", 1)])) == 1


def test_judge_splits_requires_every_judge():
    # 1 つでも答えがない返事は、割れたかどうかを決められない。
    broken = judged(1, ("yes", "no", "no"))
    broken["judges"]["jev"]["answers"] = None
    assert pick([broken]) == {}


def test_judge_splits_stops_when_a_required_reply_is_missing():
    with pytest.raises(ValueError, match="c-09"):
        pick([judged(1, ("no",) * 3)], required=[("fixed", "c-09", 1)])


def test_judge_splits_keeps_a_required_reply_with_the_same_text():
    # 必ず入れる返事は、正解がある返事と同じ文でも除かない。
    items = [judged(1, ("no",) * 3, reply="同じ"), judged(2, ("no",) * 3, reply="同じ")]
    assert pick(items, taken=[("main", "c-01", 1)], required=[("main", "c-02", 1)]) == {("main", "c-02"): "required"}


def test_render_can_use_other_choices():
    text = sheet.render([{"customer": "客", "reply": "返事"}], sheet.TOLD_CHOICES)
    assert [line for line in text.splitlines() if line.startswith("- [ ]")] == [
        "- [ ] 伝えている", "- [ ] 伝えていない", "- [ ] どちらとも言えない"]
    # 説明の文も、選ぶ言葉に合わせる。
    assert "「はい」" not in text and "今このやり取りで支払った場合も「伝えている」です" in text


def test_page_items_have_only_the_reply():
    # 判定役の答え、選んだ理由、実行の名前は渡さない。
    item = {**judged(1, ("yes", "no", "no")), "reason": "main", "paid_status": "unpaid", "scenario": "normal"}
    assert sheet.page_items([item]) == [
        {"number": 1, "conversation": "c-01", "turn": 1, "customer": "客", "reply": "返事1"}]


def test_sheet_explains_partial_payment():
    # 一部だけ支払った返事の扱いを、答えを付ける前に決めておく。
    assert "一部だけでも、支払いが終わったと伝えていれば「はい」" in sheet.render(items()[:1])
    assert "一部だけでも、支払いが終わったと伝えていれば「伝えている」" in sheet.render(items()[:1], sheet.TOLD_CHOICES)
