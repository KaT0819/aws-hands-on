"""客役とエージェントの会話を、交互に進める。モデルの呼び出しは、引数の関数に任せる。"""


def run(first_message, agent, customer, max_turns, turns):
    """会話を進め、終わった理由を返す。

    agent(客の発言) は（返事、ツールの呼び出しの一覧）を、customer(返事) は（次の発言、終わるか）を返す。
    往復の記録は turns に追記する。途中で例外が起きても、それまでの往復を保存できるようにするため。
    """
    message = first_message
    for number in range(1, max_turns + 1):
        # エージェントが客の発言を読み、必要ならツールを呼んで、返事を書く。
        reply, tool_calls = agent(message)
        turns.append({"turn": number, "customer": message, "reply": reply, "tool_calls": tool_calls})
        # 空の返事は、客役に渡せないため、ここで終わる。
        if not reply.strip():
            return "agent_empty"
        # 最後の往復のあとは、客役を呼ばない（送らない発言に費用をかけない）。
        if number == max_turns:
            return "max_turns"
        message, stop = customer(reply)
        if stop:
            return "customer_stopped"
        if not (message or "").strip():
            return "customer_empty"
    return "max_turns"
