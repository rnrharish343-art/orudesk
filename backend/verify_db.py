
from sqlalchemy import create_engine, text
from app.config import settings

engine = create_engine(settings.DATABASE_URL)

try:
    with engine.connect() as connection:
        result = connection.execute(
            text("""
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public'
                ORDER BY table_name
            """)
        )

        print("OruDesk database tables:")
        for row in result:
            print("-", row[0])

finally:
    engine.dispose()
