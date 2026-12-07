"""KakaoTalk messages data and formatting."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import TypedDict, cast

import sqlcipher3
from wcwidth import clip, ljust, wcswidth

_TYPE_LABELS: dict[int, str] = {
    0: "System",
    1: "Text",
    2: "Photo",
    3: "Video",
    12: "Sticker",
    14: "Poll",
    18: "File",
    20: "Sticker",
    23: "Search",
    24: "Poll",
    25: "Sticker",
    26: "Reply",
    27: "Photos",
    51: "Call",
    52: "Call",
    71: "KakaoLink",
    72: "AlimTalk",
    16385: "Text",
    16386: "Photo",
    16410: "Reply",
    16411: "Photos",
    1999: "System",
}


class MessageInfo(TypedDict):
    """Message information from the database."""

    log_id: int
    chat_id: int
    room_type: int
    room_name: str
    author_id: int
    author_name: str
    message_type: int
    sent_at: int
    message: str | None
    attachment: str | None
    extra: str | None


class _RawMessage(TypedDict):
    log_id: int
    chat_id: int
    room_type: int
    room_name: str | None
    direct_user_id: int
    author_id: int
    author_name: str | None
    message_type: int
    sent_at: int
    message: str | None
    attachment: str | None
    extra: str | None


def _parse_json(value: str | None) -> object | None:
    if not value:
        return None
    stripped = value.lstrip()
    if not stripped or stripped[0] not in "{[":
        return None
    try:
        return cast(object, json.loads(value))
    except json.JSONDecodeError:
        return None


def _as_dict(value: object | None) -> dict[str, object] | None:
    if isinstance(value, dict):
        return cast(dict[str, object], value)
    return None


def _get_dict(data: dict[str, object], key: str) -> dict[str, object] | None:
    value = data.get(key)
    if isinstance(value, dict):
        return cast(dict[str, object], value)
    return None


def _get_list(data: dict[str, object], key: str) -> list[object] | None:
    value = data.get(key)
    if isinstance(value, list):
        return cast(list[object], value)
    return None


def _get_str(data: dict[str, object], key: str) -> str | None:
    value = data.get(key)
    if isinstance(value, str):
        return value
    return None


def _get_int(data: dict[str, object], key: str) -> int | None:
    value = data.get(key)
    if isinstance(value, int):
        return value
    return None


def _get_bool(data: dict[str, object], key: str) -> bool | None:
    value = data.get(key)
    if isinstance(value, bool):
        return value
    return None


def _get_number(data: dict[str, object], key: str) -> float | int | None:
    value = data.get(key)
    if isinstance(value, (int, float)):
        return value
    return None


def _normalize_text(value: str) -> str:
    return " ".join(value.replace("\n", " ").replace("\r", " ").split())


def _format_size(value: float | int | None) -> str | None:
    if value is None:
        return None
    size = float(value)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            if unit == "B":
                return f"{int(size)}{unit}"
            return f"{size:.1f}{unit}"
        size /= 1024
    return f"{value}B"


def _format_system_message(payload: dict[str, object] | None) -> str:
    if not payload:
        return "System message"
    feed_type = _get_int(payload, "feedType")
    if feed_type == 1:
        inviter = _get_dict(payload, "inviter") or {}
        inviter_name = _get_str(inviter, "nickName") or "Someone"
        members = _get_list(payload, "members") or []
        member_names = [
            _get_str(cast(dict[str, object], member), "nickName")
            for member in members
            if isinstance(member, dict)
        ]
        member_list = ", ".join(name for name in member_names if name)
        if member_list:
            return f"{inviter_name} invited {member_list}"
        return f"{inviter_name} invited members"
    if feed_type == 2:
        member = _get_dict(payload, "member") or {}
        member_name = _get_str(member, "nickName") or "Someone"
        kicked = _get_bool(payload, "kicked")
        if kicked:
            return f"{member_name} was removed"
        return f"{member_name} left the chat"
    if feed_type == 4:
        members = _get_list(payload, "members") or []
        member_names = [
            _get_str(cast(dict[str, object], member), "nickName")
            for member in members
            if isinstance(member, dict)
        ]
        member_list = ", ".join(name for name in member_names if name)
        if member_list:
            return f"OpenChat member joined: {member_list}"
        return "OpenChat member joined"
    if feed_type == 5:
        member = _get_dict(payload, "member") or {}
        member_name = _get_str(member, "nickName") or "Someone"
        return f"OpenChat profile updated: {member_name}"
    if feed_type == 6:
        member = _get_dict(payload, "member") or {}
        member_name = _get_str(member, "nickName") or "Someone"
        return f"OpenChat profile changed: {member_name}"
    if feed_type == 14:
        return "Message deleted"
    if feed_type == 25:
        return "Message hidden"
    if feed_type == 26:
        cover_type = _get_str(payload, "coverType") or ""
        if cover_type:
            return f"OpenChat notice ({cover_type})"
        return "OpenChat notice"
    if feed_type is not None:
        return f"System feed {feed_type}"
    return "System message"


def _format_call_message(payload: dict[str, object] | None) -> str:
    if not payload:
        return "Call"
    call_type = _get_str(payload, "type") or "call"
    duration = _get_int(payload, "duration")
    if duration:
        return f"{call_type} ({duration}s)"
    return str(call_type)


def _describe_attachment(
    message_type: int, message: str | None, attachment: dict[str, object] | None
) -> str:
    if message_type in (2, 16386):
        if attachment:
            width = _get_int(attachment, "w")
            height = _get_int(attachment, "h")
            size = _format_size(_get_number(attachment, "s"))
            dims = f"{width}x{height}" if width and height else None
            parts = ["photo"]
            if dims:
                parts.append(dims)
            if size:
                parts.append(size)
            return " ".join(parts)
        return "photo"
    if message_type in (27, 16411):
        count = 0
        if attachment:
            for key in ("kl", "imageUrls", "thumbnailUrls"):
                value = _get_list(attachment, key)
                if value:
                    count = max(count, len(value))
        return f"photos ({count})" if count else "photos"
    if message_type == 3:
        if attachment:
            width = _get_int(attachment, "w")
            height = _get_int(attachment, "h")
            duration = _get_int(attachment, "d")
            size = _format_size(_get_number(attachment, "s"))
            parts = ["video"]
            if width and height:
                parts.append(f"{width}x{height}")
            if duration:
                parts.append(f"{duration}s")
            if size:
                parts.append(size)
            return " ".join(parts)
        return "video"
    if message_type == 18:
        if attachment:
            name = _get_str(attachment, "name") or "file"
            size = _format_size(_get_number(attachment, "size"))
            if size:
                return f"file {name} ({size})"
            return f"file {name}"
        return "file"
    if message_type in (12, 20, 25):
        if attachment:
            alt = _get_str(attachment, "alt") or _get_str(attachment, "name")
            if alt:
                return f"sticker ({alt})"
        return "sticker"
    if message_type == 14:
        if attachment:
            title = _get_str(attachment, "title")
            if title:
                return f"poll: {title}"
        return "poll"
    if message_type == 24:
        if attachment:
            title = _get_str(attachment, "title")
            if title:
                return f"poll notice: {title}"
        return "poll notice"
    if message_type == 23:
        if attachment:
            query = _get_str(attachment, "Q") or message
            search_type = _get_str(attachment, "V")
            if query and search_type:
                return f"search {search_type}: {query}"
            if query:
                return f"search: {query}"
        if message:
            return f"search: {message}"
        return "search"
    if message_type in (26, 16410):
        if attachment:
            src_message = _get_str(attachment, "src_message")
            if src_message:
                return f"reply to: {src_message}"
        return "reply"
    if message_type in (71, 72):
        if message:
            return message
        if attachment:
            payload = _get_dict(attachment, "P")
            if payload:
                title = _get_str(payload, "ME")
                if title:
                    return title
        return "link"
    return message or ""


def _describe_message(
    message_type: int,
    message: str | None,
    attachment: str | None,
) -> tuple[str, str]:
    label = _TYPE_LABELS.get(message_type, "Unknown")
    attachment_payload = _as_dict(_parse_json(attachment))
    if message_type in (0, 1999):
        payload = _as_dict(_parse_json(message))
        return label, _format_system_message(payload)
    if message_type in (51, 52):
        payload = _as_dict(_parse_json(message))
        return label, _format_call_message(payload)
    content = _describe_attachment(message_type, message, attachment_payload)
    if message_type in (1, 16385):
        text = message or ""
        if attachment_payload:
            attachment_type = _get_str(attachment_payload, "mt") or ""
            if attachment_type.startswith("longtext"):
                if text:
                    return label, f"{text} (long text)"
                return label, "long text"
        return label, text
    if message_type in (26, 16410):
        text = message or ""
        if text and content:
            return label, f"{text} -> {content}"
        return label, text or content
    return label, content


def get_messages(
    conn: sqlcipher3.Connection,
    *,
    since: timedelta | None = None,
    room_ids: list[int] | None = None,
    limit: int | None = None,
) -> list[MessageInfo]:
    """
    Fetch messages from the database with metadata.

    Args:
        conn: A sqlcipher3 connection object.
        since: If provided, only return messages sent within this duration.
        room_ids: If provided, filter messages to these room IDs.
        limit: If provided, return at most this many messages.

    Returns:
        A list of messages.
    """
    cursor = conn.cursor()
    query = """
    SELECT
      msg.logId,
      msg.chatId,
      room.type,
      COALESCE(openlink.linkName, room.chatName, meta.groupNickname) as room_name,
      room.directChatMemberUserId,
      msg.authorId,
      COALESCE(
        (
          SELECT COALESCE(u.nickName, u.displayName)
          FROM NTUser u
          WHERE u.userId = msg.authorId
          ORDER BY CASE WHEN u.linkId = 0 THEN 0 ELSE 1 END
          LIMIT 1
        ),
        'Unknown'
      ) as author_name,
      msg.type,
      msg.sentAt,
      msg.message,
      msg.attachment,
      msg.extra
    FROM NTChatMessage msg
    INNER JOIN NTChatRoom room ON msg.chatId = room.chatId
    LEFT JOIN NTChatMeta meta ON room.chatId = meta.chatId AND meta.type = 3
    LEFT JOIN NTOpenLink openlink ON room.linkId = openlink.linkId
    """

    params: list[int] = []
    conditions: list[str] = []
    if since is not None:
        cutoff = int((datetime.now(tz=timezone.utc) - since).timestamp())
        conditions.append("msg.sentAt >= ?")
        params.append(cutoff)
    if room_ids:
        placeholders = ", ".join("?" for _ in room_ids)
        conditions.append(f"msg.chatId IN ({placeholders})")
        params.extend(room_ids)
    if conditions:
        query += "  WHERE " + " AND ".join(conditions) + "\n"
    query += "  ORDER BY msg.sentAt DESC\n"
    if limit is not None:
        query += "  LIMIT ?\n"
        params.append(limit)

    _ = cursor.execute(query, params)
    rows: list[
        tuple[
            int,
            int,
            int,
            str | None,
            int,
            int,
            str | None,
            int,
            int,
            str | None,
            str | None,
            str | None,
        ]
    ] = cursor.fetchall()

    raw_messages: list[_RawMessage] = []
    direct_user_ids: set[int] = set()
    for row in rows:
        raw = _RawMessage(
            log_id=row[0],
            chat_id=row[1],
            room_type=row[2],
            room_name=row[3],
            direct_user_id=row[4],
            author_id=row[5],
            author_name=row[6],
            message_type=row[7],
            sent_at=row[8],
            message=row[9],
            attachment=row[10],
            extra=row[11],
        )
        raw_messages.append(raw)
        if raw["room_type"] in (0, 2, 3) and raw["direct_user_id"]:
            direct_user_ids.add(raw["direct_user_id"])

    direct_user_names: dict[int, str] = {}
    if direct_user_ids:
        placeholders = ", ".join("?" for _ in direct_user_ids)
        user_rows: list[tuple[int, str]] = conn.execute(
            f"SELECT userId, COALESCE(nickName, displayName, 'Unknown') FROM NTUser WHERE userId IN ({placeholders})",
            tuple(direct_user_ids),
        ).fetchall()
        direct_user_names = {int(user_id): name for user_id, name in user_rows}

    messages: list[MessageInfo] = []
    for raw in raw_messages:
        room_name = raw["room_name"]
        if raw["room_type"] in (0, 2, 3) and raw["direct_user_id"]:
            room_name = direct_user_names.get(raw["direct_user_id"], room_name)
        if not room_name:
            room_name = f"Chat {raw['chat_id']}"

        author_name = raw["author_name"] or "Unknown"
        messages.append(
            MessageInfo(
                log_id=raw["log_id"],
                chat_id=raw["chat_id"],
                room_type=raw["room_type"],
                room_name=room_name,
                author_id=raw["author_id"],
                author_name=author_name,
                message_type=raw["message_type"],
                sent_at=raw["sent_at"],
                message=raw["message"],
                attachment=raw["attachment"],
                extra=raw["extra"],
            )
        )

    return messages


def format_messages_table(messages: list[MessageInfo]) -> str:
    """
    Format messages as a compact table.

    Args:
        messages: List of messages.

    Returns:
        Formatted table string.
    """
    if not messages:
        return "No messages found."

    rows: list[tuple[str, str, str, str]] = []
    for message in messages:
        sent_at = datetime.fromtimestamp(message["sent_at"]).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        type_label, content = _describe_message(
            message["message_type"],
            message["message"],
            message["attachment"],
        )
        content = _normalize_text(content) if content else ""
        rows.append((sent_at, message["author_name"], type_label, content))

    time_width = max(wcswidth("Sent At"), max(wcswidth(row[0]) for row in rows))
    author_width = max(wcswidth("Author"), max(wcswidth(row[1]) for row in rows))
    type_width = max(wcswidth("Type"), max(wcswidth(row[2]) for row in rows))
    content_width = max(wcswidth("Content"), max(wcswidth(row[3]) for row in rows))

    time_width = max(time_width, 19)
    author_width = min(max(author_width, 12), 24)
    type_width = min(max(type_width, 8), 12)
    content_width = min(max(content_width, 40), 80)

    header = (
        ljust("Sent At", time_width)
        + "  "
        + ljust("Author", author_width)
        + "  "
        + ljust("Type", type_width)
        + "  "
        + ljust("Content", content_width)
    )
    separator = "─" * wcswidth(header)

    lines: list[str] = []
    grouped: dict[tuple[int, str], list[MessageInfo]] = defaultdict(list)
    for message in messages:
        grouped[(message["chat_id"], message["room_name"])].append(message)

    for (chat_id, room_name), room_messages in grouped.items():
        room_title = f"Room {chat_id}: {room_name}"
        lines.append(room_title)
        lines.append(separator)
        lines.append(header)
        lines.append(separator)
        for message in room_messages:
            sent_at = datetime.fromtimestamp(message["sent_at"]).strftime(
                "%Y-%m-%d %H:%M:%S"
            )
            type_label, content = _describe_message(
                message["message_type"],
                message["message"],
                message["attachment"],
            )
            content = _normalize_text(content) if content else ""
            author = message["author_name"]
            if wcswidth(author) > author_width:
                author = clip(author, 0, author_width - 3) + "..."
            if wcswidth(type_label) > type_width:
                type_label = clip(type_label, 0, type_width - 3) + "..."
            # if wcswidth(content) > content_width:
            #     content = clip(content, 0, content_width - 3) + "..."

            lines.append(
                ljust(sent_at, time_width)
                + "  "
                + ljust(author, author_width)
                + "  "
                + ljust(type_label, type_width)
                + "  "
                + ljust(content, content_width)
            )
        lines.append(separator)

    lines.append(f"Total: {len(messages)} message(s)")

    return "\n".join(lines)
