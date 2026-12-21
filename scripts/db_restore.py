"""Restore CSVs made by db_backup.py into a (local) Postgres DB.

Usage:  python scripts/db_restore.py <postgres url> [backup_dir]
Run the bot once first so it creates the schema, then stop it and restore.
Target tables are TRUNCATEd before loading. Needs a superuser (Termux default).
"""
import asyncio, json, os, sys
import asyncpg


async def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    url = sys.argv[1].replace("postgresql+asyncpg://", "postgresql://")
    src = sys.argv[2] if len(sys.argv) > 2 else "backup_out"
    with open(os.path.join(src, "manifest.json"), encoding="utf-8") as f:
        manifest = json.load(f)
    conn = await asyncpg.connect(url)
    try:
        existing = {r["tablename"] for r in await conn.fetch(
            "SELECT tablename FROM pg_tables WHERE schemaname='public'")}
        async with conn.transaction():
            await conn.execute("SET LOCAL session_replication_role = replica")  # skip FK checks
            for t, info in manifest.items():
                if t not in existing:
                    print(f"SKIP {t}: not in target schema")
                    continue
                tcols = {r["column_name"] for r in await conn.fetch(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema='public' AND table_name=$1", t)}
                cols = [c for c in info["columns"] if c in tcols]
                await conn.execute(f'TRUNCATE public."{t}" RESTART IDENTITY CASCADE')
                if info["rows"]:
                    await conn.copy_to_table(t, source=os.path.join(src, f"{t}.csv"),
                                             columns=cols, format="csv", header=True)
                n = await conn.fetchval(f'SELECT count(*) FROM public."{t}"')
                flag = "OK" if n == info["rows"] else "MISMATCH"
                print(f"{t}: {n}/{info['rows']} {flag}")
            # realign serial/identity sequences
            for r in await conn.fetch(
                "SELECT table_name t, column_name c FROM information_schema.columns "
                "WHERE table_schema='public'"):
                seq = await conn.fetchval("SELECT pg_get_serial_sequence($1,$2)",
                                          f'public."{r["t"]}"', r["c"])
                if seq:
                    await conn.execute(
                        f'SELECT setval($1, COALESCE((SELECT MAX("{r["c"]}") FROM public."{r["t"]}"),1))', seq)
    finally:
        await conn.close()
    print("Restore complete")


asyncio.run(main())
