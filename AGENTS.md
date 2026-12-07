## Overview
CLI tool for reading macOS KakaoTalk app database (SQLCipher-encrypted).

## Commands
- Running: `uv run python -m kktk`
- Type checking: `uvx basedpyright`

## Guidelines
- See `kktk/cli.py` for the CLI entrypoint.
- Try run the tool directly when implementing features.
- See `docs/sqlite_schema.md` for info on the database schema.
- When info on the database schema is needed, run `kktk db` to obtain the 
  sqlcipher connection command. Explore the database with the sqlcipher CLI.

## Code Style
- Use `TypedDict` and `@dataclass` pervasively if needed.
- Type-annotate functions, use `cast()` for untyped third-party returns.
- Do not write comments unless code is non-obvious.
