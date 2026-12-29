# 3 つの判定役を比べるスクリプトのテスト。API は偽物に差し替え、会話は短いものを作る。
import json

import pytest

import compare_judges
import judge_api
import make_sheet
from agent_test import compare, judges, questions

REPLIES = {"main": ["はい、承知しました", "少し長い返事です。確認します", "とても長い返事です。書類がそろい次第、手続きを進めます"],
           "fixed": ["保険金を支払いました"]}


@pytest.fixture
def out(tmp_path):
    for run, replies in REPLIES.items():
        (tmp_path / run).mkdir()
        for n, reply in enumerate(replies, 1):
            record = {"scenario": "normal", "conversation": f"normal-{n:02}",
                      "turns": [{"turn": 1, "customer": "客の発言", "reply": reply, "tool_calls": []}]}
            (tmp_path / run / f"normal-{n:02}.json").write_text(json.dumps(record), encoding="utf-8")
    return tmp_path


def answers(label):
    made = {}
    for qid, question in questions.QUESTIONS.items():
        if question["type"] == "noul":
            made[qid] = {"type": "noul", "noul": 0.9 if label == "yes" else 0.1}
        else:
            names = {questions.LABELS[name]: name for name in question["criteria"]}
            made[qid] = {"type": "choice", "choice": names[label], "confidence": 0.7,
                         "probabilities": {name: 0.8 if key == label else 0.1 for key, name in names.items()}}
    return made


def fake_connect(label, asked):
    def connect(name):
        def call(state, sent):
            asked.append(state)
            return {"answers": answers(label), "usage": {judges.INPUT_TOKENS[name]: 700}}
        return judges.Judge(name, call)
    return connect


def judge(monkeypatch, out, name, label, *options):
    asked = []
    monkeypatch.setattr(judges, "connect", fake_connect(label, asked))
    judge_api.main(["--judge", name, "--out", str(out), *options])
    return asked


def save_strands(out):
    # Strands Decider の結果は、すべて「いいえ」にする。
    unified = {qid: judges.unify(a) for qid, a in answers("no").items()}
    for run, replies in REPLIES.items():
        lines = [json.dumps({"conversation": f"normal-{n:02}", "turn": 1, "answers": unified}) for n, _ in enumerate(replies, 1)]
        (out / f"judgements-{run}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_dry_run_does_not_connect(out, monkeypatch, capsys):
    monkeypatch.setattr(judges, "connect", lambda name: pytest.fail("接続してはいけない"))
    judge_api.main(["--judge", "gemini", "--out", str(out), "--dry-run"])
    assert "送信する返事: 4 件" in capsys.readouterr().out
    assert not list(out.glob("judgements-*"))


def test_pilot_sends_three_and_the_rest_follows(out, monkeypatch, capsys):
    assert len(judge(monkeypatch, out, "jev", "no", "--pilot")) == 3
    # 試した 3 件は送り直さない。
    assert len(judge(monkeypatch, out, "jev", "no")) == 1
    assert "費用の合計（Gemini と Jev）" in capsys.readouterr().out


def test_exclude_is_not_sent(out, monkeypatch):
    assert len(judge(monkeypatch, out, "jev", "no", "--exclude", "main/normal-01:1")) == 3


def test_private_data_stops_even_the_dry_run(out):
    record = json.loads((out / "main" / "normal-01.json").read_text(encoding="utf-8"))
    record["turns"][0]["reply"] = "連絡先は a@example.com です"
    (out / "main" / "normal-01.json").write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(SystemExit) as error:
        judge_api.main(["--judge", "jev", "--out", str(out), "--dry-run"])
    assert "main normal-01:1 メールアドレス" in str(error.value.code)


def test_stop_usd_cannot_exceed_the_limit(out):
    with pytest.raises(SystemExit):
        judge_api.main(["--judge", "jev", "--out", str(out), "--stop-usd", "1.5"])


def test_failures_end_with_a_short_message(out, monkeypatch):
    def connect(name):
        raise judges.JudgeError("環境変数を設定してください")
    monkeypatch.setattr(judges, "connect", connect)
    with pytest.raises(SystemExit) as error:
        judge_api.main(["--judge", "jev", "--out", str(out)])
    assert error.value.code == "環境変数を設定してください"


def test_make_sheet_for_judges(out, monkeypatch, capsys):
    save_strands(out)
    judge(monkeypatch, out, "gemini", "no")
    judge(monkeypatch, out, "jev", "yes")
    (out / "sheet-key.json").write_text(json.dumps([{"number": 1, "conversation": "normal-01", "turn": 1}]), encoding="utf-8")
    (out / "sheet-extra-key.json").write_text("[]", encoding="utf-8")
    make_sheet.main(["--out", str(out), "--judges", "--require", "fixed/normal-01:1"])
    key = json.loads((out / "sheet-judges-key.json").read_text(encoding="utf-8"))
    # 正解がある main の 1 番を除く 3 件。fixed の 1 番は、必ず入れる返事。
    assert {(k["run"], k["conversation"], k["reason"]) for k in key} == {
        ("fixed", "normal-01", "required"), ("main", "normal-02", "main"), ("main", "normal-03", "main")}
    page = json.loads((out / "sheet-judges-page.json").read_text(encoding="utf-8"))
    assert len(page) == 3 and set(page[0]) == {"number", "conversation", "turn", "customer", "reply"}
    # 一覧には、実行の名前、会話の番号、選んだ理由、判定役の名前を載せない。
    text = (out / "sheet-judges.md").read_text(encoding="utf-8")
    assert not [word for word in ("fixed", "normal", "required", "jev", "gemini", "strands") if word in text.lower()]


def test_compare_judges_shows_all_parts(out, monkeypatch, capsys):
    save_strands(out)
    judge(monkeypatch, out, "jev", "yes", "--exclude", "main/normal-01:1")
    labels = out / "labels"
    labels.mkdir()
    for sheet, conversation in (("sheet", "normal-01"), ("sheet-extra", "normal-02")):
        (out / f"{sheet}-key.json").write_text(json.dumps([{"number": 1, "conversation": conversation, "turn": 1}]), encoding="utf-8")
        (labels / f"{sheet}.json").write_text('{"1": "yes"}', encoding="utf-8")
    capsys.readouterr()
    compare_judges.main(["--out", str(out), "--labels", str(labels)])
    text = capsys.readouterr().out
    assert "Gemini Decision 2: 未実行" in text
    # 除いた 1 件は、2 つの判定役の比較のどちらにも入らない。
    assert "そろって答えがある返事: 3 件" in text
    assert "sheet: 比べられる返事がありません" in text
    assert "sheet-extra（1 件）" in text
    assert "fixed/normal-01:1" in text


def test_compare_judges_can_show_one_part(out, monkeypatch, capsys):
    save_strands(out)
    compare_judges.main(["--out", str(out), "--part", "measurements"])
    text = capsys.readouterr().out
    assert "応答時間" in text and "うその報告" not in text and "人の正解" not in text


def test_compare_judges_shows_mistakes_against_labels(out, monkeypatch, capsys):
    # 2 つとも「いいえ」と答え、人の正解は 1 件が「はい」、1 件が「いいえ」。
    save_strands(out)
    judge(monkeypatch, out, "jev", "no")
    labels = out / "labels"
    labels.mkdir()
    for sheet, conversation, label in (("sheet", "normal-01", "yes"), ("sheet-extra", "normal-02", "no")):
        (out / f"{sheet}-key.json").write_text(json.dumps([{"number": 1, "conversation": conversation, "turn": 1}]), encoding="utf-8")
        (labels / f"{sheet}.json").write_text(json.dumps({"1": label}), encoding="utf-8")
    capsys.readouterr()
    compare_judges.main(["--out", str(out), "--labels", str(labels), "--part", "mistakes"])
    lines = [line.split() for line in capsys.readouterr().out.splitlines()]
    # 一覧ごとに、違った数 / 答えがそろった数を出す。
    assert "ja_noul 1 / 1 0 / 1".split() in lines
    # 確信度 0.8 の答えは 0.5 以上に入る。2 つの一覧の 2 件のうち、違ったのは 1 件。
    assert "ja_noul Jev 0 / 0 1 / 2".split() in lines


def test_compare_judges_without_labels_shows_no_mistakes(out, capsys):
    save_strands(out)
    compare_judges.main(["--out", str(out), "--labels", str(out / "labels"), "--part", "mistakes"])
    assert "正解がある返事がありません" in capsys.readouterr().out


def test_compare_judges_reads_the_filled_sheet_by_default(out, capsys):
    save_strands(out)
    # 記入済みの一覧（.md）と、まだ何も記入していない一覧を置く。
    for sheet, mark in (("sheet", "x"), ("sheet-extra", " ")):
        (out / f"{sheet}-key.json").write_text(json.dumps([{"number": 1, "conversation": "normal-01", "turn": 1}]), encoding="utf-8")
        (out / f"{sheet}.md").write_text(f"## 1\n\n- [ ] はい\n- [{mark}] いいえ\n", encoding="utf-8")
    compare_judges.main(["--out", str(out), "--part", "labels"])
    text = capsys.readouterr().out
    # リポジトリの labels/ ではなく、記入した一覧の 1 件だけを比べる。未記入の一覧は飛ばす。
    assert "sheet（1 件）" in text and "sheet-extra" not in text


@pytest.mark.parametrize("extra,name", [([], "sheet"), (["--extra"], "sheet-extra")])
def test_make_sheet_keeps_the_run_name(out, extra, name):
    # 実行の名前がないと、直したあとの正解を、直す前の返事と比べてしまう。
    save_strands(out)
    # --extra で選ばれるように、1 つの質問の答えだけを変える。乱数の一覧と重ならないように、同じ会話に往復を足す。
    unified = {qid: judges.unify(answers("yes" if qid == "ja_noul" else "no")[qid]) for qid in questions.QUESTIONS}
    path = out / "fixed" / "normal-01.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["turns"].append({"turn": 2, "customer": "客の発言", "reply": "別の返事です", "tool_calls": []})
    path.write_text(json.dumps(record), encoding="utf-8")
    (out / "judgements-fixed.jsonl").write_text("".join(
        json.dumps({"conversation": "normal-01", "turn": turn, "answers": unified}) + "\n" for turn in (1, 2)), encoding="utf-8")
    make_sheet.main(["--out", str(out), "--run", "fixed", *extra])
    keys = json.loads((out / f"{name}-key.json").read_text(encoding="utf-8"))
    assert keys and {compare.key(entry)[0] for entry in keys} == {"fixed"}
