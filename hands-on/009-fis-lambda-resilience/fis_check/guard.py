# 実験を始める前に、対象と止める条件が決めたとおりかを確かめる。


def template_problems(template, function_arn):
    """実験テンプレートの問題を、文の一覧で返す。空なら始めてよい。"""
    problems = []
    targets = template.get("targets", {})
    # 対象は 1 つだけで、ARN で指定したおすすめの関数に限る。タグでの指定は、対象が増えることがあるため認めない。
    if len(targets) != 1:
        problems.append(f"対象が 1 つではありません: {len(targets)}")
    for name, target in targets.items():
        if target.get("resourceType") != "aws:lambda:function":
            problems.append(f"対象 {name} が Lambda の関数ではありません")
        if target.get("resourceTags") or target.get("filters"):
            problems.append(f"対象 {name} が、タグか条件で指定されています")
        if target.get("resourceArns") != [function_arn]:
            problems.append(f"対象 {name} が、おすすめの関数だけではありません")
    # アクションは、Lambda に障害を起こすものだけに限る。
    actions = template.get("actions", {})
    if not actions:
        problems.append("アクションがありません")
    for name, action in actions.items():
        if not action.get("actionId", "").startswith("aws:lambda:"):
            problems.append(f"アクション {name} が aws:lambda: ではありません")
    # 止める条件は必須で、CloudWatch のアラームに限る。
    conditions = template.get("stopConditions", [])
    if not conditions or any(c.get("source") != "aws:cloudwatch:alarm" or not c.get("value") for c in conditions):
        problems.append("止める条件に、CloudWatch のアラームが指定されていません")
    return problems
