"""KakaoTalk rooms data and queries."""

import plistlib
from datetime import datetime, timedelta, timezone
from typing import TypedDict, cast

import sqlcipher3
from wcwidth import clip, ljust, wcswidth


class RoomInfo(TypedDict):
    """Room information from the database."""

    chat_id: int
    type: int
    name: str
    active_members_count: int
    last_updated_at: int


def parse_display_member_ids(blob: bytes | None) -> list[int]:
    """
    Parse bplist-encoded displayMemberIds blob into list of user IDs.

    Args:
        blob: The binary blob from displayMemberIds column.

    Returns:
        List of user IDs, or empty list if parsing fails.
    """
    if not blob:
        return []

    try:
        parsed = plistlib.loads(blob)  # pyright: ignore[reportAny]
        if isinstance(parsed, (list, tuple)):
            return [int(uid) for uid in parsed]  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
    except Exception:
        pass

    return []


def get_rooms(
    conn: sqlcipher3.Connection,
    *,
    since: timedelta | None = None,
    limit: int | None = None,
) -> list[RoomInfo]:
    """
    Fetch all rooms from the database with their metadata.

    Args:
        conn: A sqlcipher3 connection object.
        since: If provided, only return rooms updated within this duration.
        limit: If provided, return at most this many rooms.

    Returns:
        A list of room information.
    """
    cursor = conn.cursor()

    query = """
    SELECT
      room.chatId,
      room.type,
      COALESCE(openlink.linkName, room.chatName, meta.groupNickname) as room_name,
      room.directChatMemberUserId,
      room.activeMembersCount,
      COALESCE(room.lastUpdatedAt, 0) as last_updated_at
    FROM NTChatRoom room
    LEFT JOIN NTChatMeta meta ON room.chatId = meta.chatId AND meta.type = 3
    LEFT JOIN NTOpenLink openlink ON room.linkId = openlink.linkId
    """

    params: list[int] = []
    if since is not None:
        cutoff = int((datetime.now(tz=timezone.utc) - since).timestamp())
        query += "  WHERE last_updated_at >= ?\n"
        params.append(cutoff)

    query += "  ORDER BY last_updated_at DESC\n"

    if limit is not None:
        query += "  LIMIT ?\n"
        params.append(limit)

    _ = cursor.execute(query, params)
    rows: list[tuple[int, int, str | None, int, int, int]] = cursor.fetchall()

    rooms: list[RoomInfo] = []
    for row in rows:
        chat_id: int = row[0]
        chat_type: int = row[1]
        room_name: str | None = row[2]
        direct_user_id: int = row[3]
        active_count: int = row[4]
        last_updated_at: int = row[5]

        # For 1-on-1 direct chats (type 0, 2, 3), fetch the other user's display name
        # Type 0: Regular direct chats
        # Type 2: Direct chats with business accounts/bots
        # Type 3: Direct chats (regular users or openlink visitors)
        if chat_type in (0, 2, 3) and direct_user_id:
            user_cursor = conn.cursor()
            _ = user_cursor.execute(
                """
                SELECT COALESCE(nickName, displayName, 'Unknown')
                FROM NTUser
                WHERE userId = ?
                LIMIT 1
                """,
                (direct_user_id,),
            )
            user_result = cast(tuple[str] | None, user_cursor.fetchone())
            if user_result:
                display_name: str = user_result[0] or "Unknown"
            else:
                display_name = "Unknown"
            room_name = display_name

        # If still no name, use a fallback
        if not room_name:
            room_name = f"Chat {chat_id}"

        rooms.append(
            RoomInfo(
                chat_id=chat_id,
                type=chat_type,
                name=room_name,
                active_members_count=active_count,
                last_updated_at=last_updated_at,
            )
        )

    return rooms


def format_rooms_table(rooms: list[RoomInfo]) -> str:
    """
    Format rooms as a compact table similar to amp cli output.

    Args:
        rooms: List of room information.

    Returns:
        Formatted table string.
    """
    if not rooms:
        return "No rooms found."

    # Filter out invalid rooms (type > 100, etc)
    valid_rooms: list[RoomInfo] = [
        r for r in rooms if r["type"] <= 10 and r["chat_id"] > 0
    ]

    if not valid_rooms:
        return "No valid rooms found."

    # Determine column widths
    chat_id_width = max(
        wcswidth("Chat ID"), max(wcswidth(str(r["chat_id"])) for r in valid_rooms)
    )
    name_width = max(wcswidth("Room"), max(wcswidth(r["name"]) for r in valid_rooms))
    type_width = wcswidth("Type")
    members_width = wcswidth("Members")
    updated_width = wcswidth("Last Updated")

    # Ensure minimum widths for readability
    chat_id_width = max(chat_id_width, 15)
    name_width = min(max(name_width, 40), 50)  # Cap name width for long names
    type_width = max(type_width, 9)
    updated_width = max(updated_width, 19)  # For datetime format "2024-01-15 12:30:45"

    # Build header
    header: str = (
        ljust("Chat ID", chat_id_width)
        + "  "
        + ljust("Room", name_width)
        + "  "
        + ljust("Type", type_width)
        + "  "
        + ljust("Members", members_width)
        + "  "
        + ljust("Last Updated", updated_width)
    )
    separator: str = "─" * wcswidth(header)

    lines: list[str] = [header, separator]

    # Add rooms
    for room in valid_rooms:
        chat_id: int = room["chat_id"]
        name_str: str = room["name"]
        room_type: int = room["type"]
        active_count: int = room["active_members_count"]
        last_updated_at: int = room["last_updated_at"]

        chat_id_str: str = str(chat_id)

        # Truncate name if too long
        if wcswidth(name_str) > name_width:
            name_str = clip(name_str, 0, name_width - 3) + "..."

        type_str: str = {
            0: "1:1",
            1: "Group",
            2: "1:1",
            3: "1:1",
            4: "OpenLink",
            5: "SavedChat",
        }.get(room_type, "Unknown")

        members_str: str = str(active_count)

        # Convert timestamp to datetime (KakaoTalk uses seconds)
        if last_updated_at > 0:
            updated_dt = datetime.fromtimestamp(last_updated_at).strftime(
                "%Y-%m-%d %H:%M:%S"
            )
        else:
            updated_dt = "Unknown"

        lines.append(
            ljust(chat_id_str, chat_id_width)
            + "  "
            + ljust(name_str, name_width)
            + "  "
            + ljust(type_str, type_width)
            + "  "
            + ljust(members_str, members_width)
            + "  "
            + ljust(updated_dt, updated_width)
        )

    # Add summary
    lines.append(separator)
    lines.append(f"Total: {len(valid_rooms)} room(s)")

    return "\n".join(lines)
