#!/usr/bin/env python3
"""내 chat id 찾기 — 봇에게 온 최근 메시지에서 chat id를 뽑아 알려줍니다.

TELEGRAM_BOT_TOKEN 만 있으면 됩니다. 실행 전에 텔레그램에서
봇에게 아무 말이나 한 번 보내주세요.
"""

import json
import os
import sys
import urllib.error
import urllib.request


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        sys.exit("TELEGRAM_BOT_TOKEN 이 등록되어 있지 않습니다.")

    try:
        with urllib.request.urlopen(
            f"https://api.telegram.org/bot{token}/getUpdates", timeout=30
        ) as response:
            data = json.load(response)
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", "replace")
        if error.code == 401:
            sys.exit("토큰이 올바르지 않습니다. TELEGRAM_BOT_TOKEN 을 다시 확인해주세요.")
        sys.exit(f"텔레그램 연결 실패 (HTTP {error.code}): {body}")
    except urllib.error.URLError as error:
        sys.exit(f"텔레그램 서버에 연결하지 못했습니다: {error.reason}")

    if not data.get("ok"):
        sys.exit(f"텔레그램 응답 오류: {data}")

    found = {}
    for update in data.get("result", []):
        for key in ("message", "edited_message", "channel_post", "my_chat_member"):
            chat = (update.get(key) or {}).get("chat")
            if not chat:
                continue
            name = chat.get("title") or " ".join(
                filter(None, [chat.get("first_name"), chat.get("last_name")])
            ) or chat.get("username") or "(이름 없음)"
            found[chat["id"]] = (chat.get("type", "?"), name)

    print()
    if not found:
        print("=" * 46)
        print("  받은 메시지가 없습니다.")
        print()
        print("  텔레그램에서 봇에게 아무 말이나 한 번 보낸 뒤")
        print("  이 작업을 다시 실행해주세요.")
        print("=" * 46)
        sys.exit(1)

    print("=" * 46)
    print("  찾았습니다. 아래 숫자를 TELEGRAM_CHAT_ID 에 넣으세요.")
    print("=" * 46)
    for chat_id, (chat_type, name) in found.items():
        kind = "개인 대화" if chat_type == "private" else f"그룹/채널 ({chat_type})"
        print()
        print(f"  CHAT ID :  {chat_id}")
        print(f"  상대     :  {name}")
        print(f"  종류     :  {kind}")
    print()
    print("=" * 46)


if __name__ == "__main__":
    main()
