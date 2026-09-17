#!/usr/bin/env python3
"""전기공사 데일리 - 매일 교재 한 편을 텔레그램으로 보냅니다.

외부 라이브러리 없이 파이썬 표준 라이브러리만 사용합니다.

환경변수
  TELEGRAM_BOT_TOKEN  (필수) BotFather에서 받은 봇 토큰
  TELEGRAM_CHAT_ID    (필수) 받을 사람/그룹의 chat id
  LESSON_NUMBER       (선택) 특정 회차를 강제로 보낼 때. 예: 3
  DRY_RUN             (선택) 1이면 실제 발송 없이 화면에만 출력
"""

import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LESSON_DIR = os.path.join(ROOT, "lessons")

# 1회차를 보내는 기준일(한국시간). 이 날짜에 lessons 폴더의 첫 번째 파일이 나갑니다.
# 이미 보낸 교재는 lessons/archive/ 로 옮기고, 이 날짜를 새 1편 발송일로 바꿔주세요.
START_DATE = date(2026, 9, 18)

TELEGRAM_LIMIT = 3500  # 텔레그램 한 통 제한(4096)보다 여유를 둡니다.


# ---------------------------------------------------------------- 교재 읽기


def parse_lesson(path):
    """--- 로 감싼 머리말과 본문을 분리합니다."""
    with open(path, encoding="utf-8") as f:
        raw = f.read()

    meta = {}
    body = raw
    if raw.startswith("---"):
        parts = raw.split("---", 2)
        if len(parts) == 3:
            for line in parts[1].strip().splitlines():
                if ":" in line:
                    key, _, value = line.partition(":")
                    meta[key.strip()] = value.strip()
            body = parts[2]

    return {
        "title": meta.get("title", os.path.basename(path)),
        "category": meta.get("category", "전기공사"),
        "series": meta.get("series", ""),
        "body": body.strip(),
        "path": path,
    }


def load_lessons():
    if not os.path.isdir(LESSON_DIR):
        sys.exit(f"교재 폴더가 없습니다: {LESSON_DIR}")
    files = sorted(f for f in os.listdir(LESSON_DIR) if f.endswith(".md"))
    if not files:
        sys.exit(f"교재 파일이 하나도 없습니다: {LESSON_DIR}")
    return [parse_lesson(os.path.join(LESSON_DIR, name)) for name in files]


def pick_lesson(lessons, today):
    """오늘 날짜로 회차를 정합니다. 교재를 다 돌면 처음부터 다시 반복합니다."""
    override = os.environ.get("LESSON_NUMBER", "").strip()
    if override:
        number = int(override)
        if not 1 <= number <= len(lessons):
            sys.exit(f"LESSON_NUMBER는 1~{len(lessons)} 사이여야 합니다.")
        return number, lessons[number - 1]

    # 기준일 이전에 실행하면 1편부터 보냅니다.
    elapsed = max((today - START_DATE).days, 0)
    index = elapsed % len(lessons)
    return index + 1, lessons[index]


# ---------------------------------------------------------------- 서식 변환


def to_telegram_html(text):
    """교재의 간단한 마크다운을 텔레그램 HTML 서식으로 바꿉니다."""
    out = []
    for line in text.splitlines():
        stripped = line.strip()

        if re.fullmatch(r"-{3,}", stripped):
            out.append("──────────")
            continue

        heading = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if heading:
            out.append("<b>" + html.escape(heading.group(2)) + "</b>")
            continue

        escaped = html.escape(line)
        escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
        escaped = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", escaped)
        escaped = re.sub(r"`(.+?)`", r"<code>\1</code>", escaped)
        escaped = re.sub(r"^(\s*)-\s+", r"\1• ", escaped)
        out.append(escaped)

    return "\n".join(out)


def build_message(number, total, lesson, today):
    series = lesson.get("series", "")
    label = f"전기공사 데일리 · {series}" if series else "전기공사 데일리"
    scope = series if series else "전체"

    header = (
        f"⚡ <b>{html.escape(label)} 제{number}편</b>\n"
        f"{today.strftime('%Y년 %m월 %d일')} · {html.escape(lesson['category'])}\n"
        "──────────\n"
    )
    footer = (
        "\n──────────\n"
        f"<i>{html.escape(scope)} {total}편 중 {number}편 · 궁금한 대목은 그냥 되물어보세요.</i>"
    )
    return header + to_telegram_html(lesson["body"]) + footer


def split_message(text, limit=TELEGRAM_LIMIT):
    """길면 문단 경계에서 잘라 여러 통으로 나눕니다."""
    if len(text) <= limit:
        return [text]

    chunks = []
    current = ""
    for block in text.split("\n\n"):
        candidate = block if not current else current + "\n\n" + block
        if len(candidate) <= limit:
            current = candidate
            continue

        if current:
            chunks.append(current)
            current = ""

        while len(block) > limit:
            cut = block.rfind("\n", 0, limit)
            if cut <= 0:
                cut = limit
            chunks.append(block[:cut])
            block = block[cut:].lstrip("\n")
        current = block

    if current:
        chunks.append(current)
    return chunks


# ---------------------------------------------------------------- 발송


def send(token, chat_id, text):
    payload = urllib.parse.urlencode(
        {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": "true",
        }
    ).encode("utf-8")

    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage", data=payload
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.load(response)
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")
        sys.exit(f"텔레그램 발송 실패 (HTTP {error.code}): {detail}")
    except urllib.error.URLError as error:
        sys.exit(f"텔레그램 서버에 연결하지 못했습니다: {error.reason}")

    if not result.get("ok"):
        sys.exit(f"텔레그램 발송 실패: {result}")


def main():
    today = datetime.now(KST).date()
    lessons = load_lessons()
    number, lesson = pick_lesson(lessons, today)
    message = build_message(number, len(lessons), lesson, today)
    parts = split_message(message)

    print(f"[{today}] 제{number}편 · {lesson['title']} · {len(parts)}통")

    if os.environ.get("DRY_RUN") == "1":
        for part in parts:
            print("-" * 40)
            print(part)
        return

    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        sys.exit("TELEGRAM_BOT_TOKEN 과 TELEGRAM_CHAT_ID 를 설정해주세요.")

    for part in parts:
        send(token, chat_id, part)
    print("발송 완료")


if __name__ == "__main__":
    main()
