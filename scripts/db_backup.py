"""Dump every public table of a Postgres DB to CSV files (data only).

Usage:  python scripts/db_backup.py <postgres url> [out_dir]
        (or set DATABASE_PUBLIC_URL and omit the url)
Schema is NOT dumped: the bot creates/migrates it itself on startup.
"""
import asyncio, json, os, sys
import asyncpg


async def main() -> None:
    url = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("DATABASE_PUBLIC_URL", "")
    out = sys.argv[2] if len(sys.argv) > 2 else "backup_out"
    if not url:
        sys.exit("Missing database URL")
    url = url.replace("postgresql+asyncpg://", "postgresql://")
    os.makedirs(out, exist_ok=True)
    conn = await asyncpg.connect(url, ssl="require")
    try:
        tables = [r["tablename"] for r in await conn.fetch(
            "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY 1")]
        manifest = {}
        async with conn.transaction(isolation="repeatable_read", readonly=True):
            for t in tables:
                cols = [r["column_name"] for r in await conn.fetch(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema='public' AND table_name=$1 ORDER BY ordinal_position", t)]
                path = os.path.join(out, f"{t}.csv")
                await conn.copy_from_table(t, columns=cols, output=path,
                                           format="csv", header=True)
                n = await conn.fetchval(f'SELECT count(*) FROM public."{t}"')
                manifest[t] = {"columns": cols, "rows": n}
                print(f"{t}: {n} rows")
        with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)
    finally:
        await conn.close()
    print(f"Done -> {out}/ ({len(manifest)} tables)")


asyncio.run(main())
