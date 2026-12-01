import asyncio

from sqlalchemy import text

from prelimspal.config import get_settings
from prelimspal.db.session import make_engine


async def main():
    engine = make_engine(get_settings())

    try:
        async with engine.connect() as conn:
            rows = (
                (
                    await conn.execute(
                        text("""
                        SELECT id, title, doc_type, source_url
                        FROM documents
                        ORDER BY title
                    """)
                    )
                )
                .mappings()
                .all()
            )

            print(f"Total documents: {len(rows)}")
            for row in rows:
                print(dict(row))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
