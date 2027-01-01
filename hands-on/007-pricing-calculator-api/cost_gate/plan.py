"""Terraform の計画の JSON（terraform show -json）から、変更のあとに残るリソースを取り出す。AWS は呼ばない。"""

import re
from dataclasses import dataclass

# アドレスに付く番号と名前（[0]、["a"]）。コードの側のアドレスには付かないため、照合の前に取り除く。
INDEX = re.compile(r'\[(?:\d+|"(?:[^"\\]|\\.)*")\]')


@dataclass(frozen=True)
class Resource:
    """計画に出てくるリソース 1 つ。"""

    # 計画の中のアドレス（例: aws_nat_gateway.main[0]）。
    address: str
    # リソースの種類（例: aws_nat_gateway）。
    type: str
    # 変更のあとの設定の値。
    values: dict
    # コードに書いてあるのに、計画の時点では値が決まっていない設定の名前。
    undecided: frozenset
    # 計画では削除になるが、AWS に残るもの。このときの values は、変更の前の値。
    left_behind: bool = False


def _has_unknown(value):
    # after_unknown は入れ子になるため、中に 1 つでも true があるかを調べる。
    if isinstance(value, dict):
        return any(_has_unknown(item) for item in value.values())
    if isinstance(value, list):
        return any(_has_unknown(item) for item in value)
    return value is True


def _written_settings(module, prefix=""):
    # Terraform のコードに書いてある設定の名前を、リソースごとに集める。モジュールの中もたどる。
    written = {prefix + item["address"]: set(item.get("expressions", {})) for item in module.get("resources", [])}
    for name, call in module.get("module_calls", {}).items():
        written |= _written_settings(call.get("module", {}), f"{prefix}module.{name}.")
    return written


def read_resources(plan):
    # 一部だけの計画（-target など）や、計画ではない JSON を受け取ると、残りの費用を見落とすため、ここで止める。
    if plan.get("complete") is not True or plan.get("errored"):
        raise ValueError("最後まで作られた計画の JSON ではありません（-target を付けた計画、失敗した計画、状態の JSON など）")

    # -refresh-only の計画には、変更の一覧がない。リソースが 1 つもない環境と見分けられないため、ここで止める。
    if not plan.get("resource_changes"):
        raise ValueError("リソースの一覧がない計画です（-refresh-only を付けた計画など）")

    written = _written_settings(plan.get("configuration", {}).get("root_module", {}))
    resources = []
    for item in plan["resource_changes"]:
        # Terraform の管理から外すだけの変更では、リソースは AWS に残り、料金がかかり続ける。削除と同じ扱いにしない。
        if "forget" in item["change"]["actions"]:
            raise ValueError(f"{item['address']} は、管理から外れるだけで AWS に残るため、月額を計算できません")
        # データソースは何も作らない。
        if item["mode"] != "managed":
            continue
        before, after = item["change"].get("before") or {}, item["change"]["after"]
        # 変更の前の値が skip_destroy = true のリソースは、削除されずに AWS に残る。置き換えでは、古いほうが残る。
        if "delete" in item["change"]["actions"] and before.get("skip_destroy"):
            resources.append(Resource(item["address"], item["type"], before, frozenset(), left_behind=True))
        # after が空のものは、この変更で Terraform の管理からなくなる。
        if after is None:
            continue
        # 書いていない設定も after_unknown は true になる。見分けるために、コードに書いた設定だけを残す。
        in_code = written.get(INDEX.sub("", item["address"]), set())
        unknown = {name for name, value in item["change"].get("after_unknown", {}).items() if _has_unknown(value)}
        resources.append(Resource(item["address"], item["type"], after, frozenset(unknown & in_code)))
    return resources
