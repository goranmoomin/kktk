# KakaoTalk macOS SQLite Schema

## NTChatRoom

**Type field values:**
- 0: Regular 1:1 direct chats
- 1: Regular group chats
- 2: Direct chats with business accounts/bots
- 3: Direct chats (includes regular users and openlink visitors)
- 4: OpenLink rooms (public profile chats)
- 5: Saved chat (나와의 채팅 - chat with myself)

**directChatMemberUserId:**
- For type 0, 2: Contains actual user ID
- For type 3: May contain large temporary visitor ID (openlink visitors) or 0 if visitor identity not populated
- For openlink visitors with directChatMemberUserId set, the visitor info can be retrieved from NTUser
- For openlink visitors with directChatMemberUserId = 0, visitor identity is not available locally

**Room name resolution order:**
1. NTOpenLink.linkName (for type 4 openlink chats and some type 3 openlink visitor chats)
2. NTChatRoom.chatName
3. NTChatMeta.groupNickname (left join on meta.type = 3)
4. NTUser.nickName/displayName (for direct chats via directChatMemberUserId)

**displayMemberIds:**
- BLOB field containing bplist-encoded list of user IDs
- Requires plistlib to decode

**lastUpdatedAt:**
- Integer timestamp in seconds (not milliseconds)
- Often 0 or NULL for inactive/archived chats

## NTOpenLink

**User ID field:**
- linkId: Primary key for the openlink profile
- userId: Owner/creator of the openlink profile
- linkName: Display name of the profile

## NTUser

**Visitor IDs:**
- Openlink visitors are stored as NTUser records with large integer user IDs (e.g., 4894501094191609546)
- Regular users have smaller IDs
- Both use nickName and displayName fields

**linkId field:**
- 0 for regular users
- Non-zero for other entry types
- Multiple rows can exist for the same userId; prefer linkId = 0 when resolving names

## NTChatMessage

**authorId field:**
- 0: System message or metadata
- Regular user ID: Registered contact
- Large ID: Openlink visitor

**Message types:**
- 0: System feed (JSON in message with feedType)
- 1: Regular text message
- 2: Photo (JSON attachment with size/dimensions/urls)
- 3: Video (JSON attachment with size/dimensions/duration/urls)
- 12: Sticker (PNG)
- 14: Poll
- 18: File attachment (JSON attachment with name/size/url)
- 20: Sticker (WebP, includes animated-sticker payload)
- 23: Search/quiz result (JSON attachment with query + card metadata)
- 24: Poll notice (timers/summary)
- 25: Sticker (xcon/WebP)
- 26: Reply (JSON attachment with src_logId/src_type/src_message)
- 27: Photo bundle (JSON attachment with list fields)
- 51: Voice/video call
- 52: Voice-only call
- 71: KakaoLink card (JSON attachment with P/C payload)
- 72: AlimTalk/PlusFriend template (JSON attachment with P/C payload)
- 16385: Text (long text stored in attachment when mt=longtext/*)
- 16386: Photo (openchat variant)
- 16410: Reply (openchat variant)
- 16411: Photo bundle (openchat variant)
- 1999: System/metadata message (often empty content)

**System feedType values (type=0 message JSON):**
- 1: Inviter added members
- 2: Member left or was removed (kicked=true)
- 4: OpenChat member joined
- 5: OpenChat profile updated
- 6: OpenChat profile changed
- 14: Message deleted
- 25: Message hidden
- 26: OpenChat notice/cover (coverType=...)
