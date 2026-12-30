# Lambda のログから、実行時間と起動の時間を読む。
import re

NUMBER = r"([\d.]+)"


def parse_report(line):
    # 実行の終わりに出る REPORT の行だけを対象にする。
    if not line.startswith("REPORT"):
        return None
    init = re.search(rf"Init Duration: {NUMBER} ms", line)
    return {
        "duration": float(re.search(rf"\tDuration: {NUMBER} ms", line).group(1)),
        # 起動済みの環境で実行された回には、Init Duration がない。
        "init": float(init.group(1)) if init else None,
        "memory": int(re.search(r"Max Memory Used: (\d+) MB", line).group(1)),
    }


def reports(client, group, start_ms):
    pages = client.get_paginator("filter_log_events").paginate(
        logGroupName=group, startTime=start_ms, filterPattern="REPORT"
    )
    lines = [parse_report(event["message"]) for page in pages for event in page["events"]]
    return [line for line in lines if line]
