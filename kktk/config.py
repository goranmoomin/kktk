import base64
import hashlib
import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import sqlcipher3


@dataclass
class Config:
    """Configuration for KakaoTalk database access."""

    user_id: int
    device_uuid: str

    @classmethod
    def load(cls, config_path: Path) -> "Config":
        """
        Load configuration from a TOML file.

        The TOML file must contain 'user_id' and optionally 'device_uuid'.
        If device_uuid is not specified, it will be automatically retrieved
        from the system's IOPlatformUUID.

        Args:
            config_path: Path to the TOML configuration file.

        Returns:
            A Config instance.
        """
        with open(config_path, "rb") as f:
            data = tomllib.load(f)

        user_id = cast(int, data["user_id"])
        device_uuid = data.get("device_uuid")

        if not device_uuid:
            device_uuid = get_platform_uuid()

        return cls(user_id=user_id, device_uuid=device_uuid)


def get_platform_uuid() -> str:
    """Get macOS IOPlatformUUID"""
    result = subprocess.run(
        ["ioreg", "-d2", "-c", "IOPlatformExpertDevice"], capture_output=True, text=True
    )
    for line in result.stdout.split("\n"):
        if "IOPlatformUUID" in line:
            return line.split('"')[-2]
    raise RuntimeError("Could not get IOPlatformUUID")


def get_hashed_device_uuid(device_uuid: str) -> str:
    """
    Compute hashedDeviceUUID = Base64(SHA1(uuid) + SHA256(uuid))
    From: +[LPProperties hashedDeviceUUID]
    """
    uuid_bytes = device_uuid.encode("utf-8")
    sha1 = hashlib.sha1(uuid_bytes).digest()
    sha256 = hashlib.sha256(uuid_bytes).digest()
    combined = sha1 + sha256
    return base64.b64encode(combined).decode("utf-8")


def reverse_string(s: str) -> str:
    """Reverse a string"""
    return s[::-1]


def pbkdf2_derive(
    password: str | bytes,
    salt: str | bytes,
    iterations: int = 100000,
    key_length: int = 128,
) -> str:
    """
    PBKDF2-HMAC-SHA256 key derivation
    From: -[NSData pbkdf2WithSalt:]
    """
    if isinstance(password, str):
        password = password.encode("utf-8")
    if isinstance(salt, str):
        salt = salt.encode("utf-8")

    key = hashlib.pbkdf2_hmac("sha256", password, salt, iterations, dklen=key_length)
    return key.hex()


def derive_database_name(
    user_id: int, device_uuid: str, hashed_device_uuid: str
) -> str:
    """
    Derive the database filename (78 characters).
    From: -[FCAuthController readyDatabase] (first derivation)

    Array: [".", "F", userId, "A", "F", deviceUUID.reversed, ".", "|"]
    Join with "."
    PBKDF2 with salt = hashedDeviceUUID.reversed
    Take substring [28:106]
    """
    reversed_uuid = reverse_string(device_uuid)

    # Build array and join
    components = [".", "F", str(user_id), "A", "F", reversed_uuid, ".", "|"]
    joined = ".".join(components)

    # Salt is reversed hashedDeviceUUID
    salt = reverse_string(hashed_device_uuid)

    # PBKDF2
    key_hex = pbkdf2_derive(joined, salt)

    # Take substring [28:106] = 78 characters
    return key_hex[28:106]


def derive_secure_key(user_id: int, device_uuid: str, hashed_device_uuid: str) -> str:
    """
    Derive the SQLCipher encryption key.
    From: -[FCAuthController readyDatabase] (second derivation)

    Array: ["A", hashedDeviceUUID, "|", "F", deviceUUID[0:5], "H", userId, "|", deviceUUID[7:]]
    Join with "F"
    Reverse the string
    Salt from deviceUUID middle portion
    """
    # Build array
    components = [
        "A",
        hashed_device_uuid,
        "|",
        "F",
        device_uuid[:5],
        "H",
        str(user_id),
        "|",
        device_uuid[7:],
    ]

    # Join with "F"
    joined = "F".join(components)

    # Reverse
    reversed_str = reverse_string(joined)

    # Calculate salt from deviceUUID
    # From assembly: floor(length * 0.3) as start index
    uuid_len = len(device_uuid)
    start_idx = int(uuid_len * 0.3)
    salt = device_uuid[start_idx:]

    # PBKDF2
    return pbkdf2_derive(reversed_str, salt)


def get_database_path_and_key(config: Config) -> tuple[Path, str]:
    """
    Get the database path and encryption key for the given config.

    Args:
        config: Configuration object with user_id and device_uuid.

    Returns:
        A tuple of (database_path, encryption_key).
    """
    hashed_device_uuid = get_hashed_device_uuid(config.device_uuid)
    db_name = derive_database_name(
        config.user_id, config.device_uuid, hashed_device_uuid
    )
    secure_key = derive_secure_key(
        config.user_id, config.device_uuid, hashed_device_uuid
    )

    db_path = (
        Path.home()
        / "Library/Containers/com.kakao.KakaoTalkMac/Data/Library"
        / "Application Support/com.kakao.KakaoTalkMac"
        / db_name
    )

    return db_path, secure_key


def get_sqlcipher_connection(config: Config) -> sqlcipher3.Connection:
    """
    Get a decrypted SQLCipher database connection for the given config.

    Args:
        config: Configuration object with user_id and device_uuid.

    Returns:
        A sqlcipher3 connection object with the database unlocked.
    """
    db_path, secure_key = get_database_path_and_key(config)

    conn = sqlcipher3.connect(str(db_path))
    _ = conn.execute(f"PRAGMA key = '{secure_key}'")
    _ = conn.execute("PRAGMA cipher_compatibility = 3")

    return conn
