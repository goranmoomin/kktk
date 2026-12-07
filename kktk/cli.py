import re
from datetime import timedelta
from pathlib import Path
from typing import TypedDict, cast

import click
import sqlcipher3

from .config import Config, get_database_path_and_key, get_sqlcipher_connection
from .messages import format_messages_table, get_messages
from .rooms import format_rooms_table, get_rooms

_DURATION_SEGMENT = re.compile(r"(\d+)([smhdw])")
_DURATION_UNITS: dict[str, str] = {
    "s": "seconds",
    "m": "minutes",
    "h": "hours",
    "d": "days",
    "w": "weeks",
}


def parse_duration(value: str) -> timedelta:
    segments: list[tuple[str, str]] = _DURATION_SEGMENT.findall(value)
    if not segments or _DURATION_SEGMENT.sub("", value):
        raise click.BadParameter(
            f"Invalid duration format: '{value}'. Use e.g. '30m', '2h', '1d12h', '1w'."
        )
    kwargs: dict[str, int] = {}
    for amount_str, unit_char in segments:
        key = _DURATION_UNITS[unit_char]
        kwargs[key] = kwargs.get(key, 0) + int(amount_str)
    return timedelta(**kwargs)


class ContextObj(TypedDict):
    config: Config


def get_ctx_object(ctx: click.Context) -> ContextObj:
    """Get the context object with type safety."""
    return cast(ContextObj, ctx.obj)


def get_conn(ctx: click.Context) -> sqlcipher3.Connection:
    obj = get_ctx_object(ctx)
    return get_sqlcipher_connection(obj["config"])


@click.group()
@click.option(
    "--config",
    type=click.Path(exists=True),
    default="config.toml",
    help="Path to configuration TOML file",
)
@click.pass_context
def cli(ctx: click.Context, config: str):
    """KakaoTalk CLI tool for retrieving messages and room information."""
    _ = ctx.ensure_object(dict)  # pyright: ignore[reportUnknownVariableType]
    try:
        cfg = Config.load(Path(config))
        obj = get_ctx_object(ctx)
        obj["config"] = cfg
    except FileNotFoundError:
        click.echo(f"Error: Config file not found: {config}", err=True)
        raise click.FileError(config, "Config file not found")


@cli.command()
@click.option(
    "--since",
    type=str,
    default=None,
    help="Time filter for messages (e.g., '2h', '1d')",
)
@click.option(
    "--room-id",
    "room_ids",
    type=int,
    multiple=True,
    help="Filter by specific room ID (can be specified multiple times)",
)
@click.option(
    "--limit",
    type=int,
    default=200,
    show_default=True,
    help="Maximum number of messages to display",
)
@click.pass_context
def messages(ctx: click.Context, since: str | None, room_ids: list[int], limit: int):
    """Retrieve messages from KakaoTalk rooms."""
    conn = get_conn(ctx)
    since_delta: timedelta | None = None
    if since:
        since_delta = parse_duration(since)
    try:
        message_list = get_messages(
            conn,
            since=since_delta,
            room_ids=list(room_ids) or None,
            limit=limit,
        )
        output = format_messages_table(message_list)
        click.echo(output)
    except Exception as e:
        raise click.ClickException(f"Error fetching messages: {e}")


@cli.command()
@click.option(
    "--since",
    type=str,
    default=None,
    help="Show rooms updated within this duration (e.g., '2h', '1d', '30m')",
)
@click.option(
    "--limit",
    type=int,
    default=None,
    help="Maximum number of rooms to display",
)
@click.pass_context
def rooms(ctx: click.Context, since: str | None, limit: int | None):
    """List all KakaoTalk rooms."""
    conn = get_conn(ctx)
    since_delta: timedelta | None = None
    if since:
        since_delta = parse_duration(since)
    try:
        room_list = get_rooms(conn, since=since_delta, limit=limit)
        output = format_rooms_table(room_list)
        click.echo(output)
    except Exception as e:
        raise click.ClickException(f"Error fetching rooms: {e}")


@cli.command()
@click.pass_context
def db(ctx: click.Context):
    """Print the sqlcipher command to connect to the KakaoTalk database."""
    obj = get_ctx_object(ctx)
    db_path, secure_key = get_database_path_and_key(obj["config"])
    click.echo(
        f"sqlcipher -cmd \"PRAGMA key = '{secure_key}'; PRAGMA cipher_compatibility = 3;\" '{db_path}'"
    )
