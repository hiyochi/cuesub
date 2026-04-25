PAUSE = set(",，、.。!?！？;；")
OPEN_TO_CLOSE = {"(": ")", "（": "）", '"': '"', "“": "”"}
CLOSE_SET = set(OPEN_TO_CLOSE.values())


def split_by_punctuation(text: str) -> list[str]:
    s = text.strip()
    if not s:
        return []

    out: list[str] = []
    buf: list[str] = []
    stack: list[str] = []

    for ch in s:
        buf.append(ch)
        if ch in OPEN_TO_CLOSE:
            if ch == '"' and stack and stack[-1] == '"':
                stack.pop()
            else:
                stack.append(OPEN_TO_CLOSE[ch])
        elif ch in CLOSE_SET and stack and ch == stack[-1]:
            stack.pop()

        if ch in PAUSE and not stack:
            out.append("".join(buf).strip())
            buf = []

    if buf:
        out.append("".join(buf).strip())
    return [x for x in out if x]
