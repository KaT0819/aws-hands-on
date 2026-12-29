"""保存する記録から、アカウント ID を除く。"""

import re

# 前後が英数字でない、12 桁の数字。
ACCOUNT_ID = re.compile(r"(?<![0-9A-Za-z])\d{12}(?![0-9A-Za-z])")


def text(value):
    return ACCOUNT_ID.sub("123456789012", value)


def value(data):
    # 辞書とリストは、中の文字列をたどって置き換える。
    if isinstance(data, str):
        return text(data)
    if isinstance(data, dict):
        return {key: value(item) for key, item in data.items()}
    if isinstance(data, (list, tuple)):
        return [value(item) for item in data]
    return data
