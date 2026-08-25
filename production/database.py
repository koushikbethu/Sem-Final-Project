from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from .config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)

class Base(DeclarativeBase): pass

def migrate_schema() -> None:
    """Small forward-only compatibility migration for V1 SQLite/PostgreSQL installs."""
    Base.metadata.create_all(engine)
    additions = {
        "approval_status": "VARCHAR(24) DEFAULT 'not_required'",
        "approval_expires_at": "TIMESTAMP NULL",
        "executed_at": "TIMESTAMP NULL",
        "rollback_metadata": "TEXT NULL",
    }
    columns = {column["name"] for column in inspect(engine).get_columns("resources")}
    with engine.begin() as connection:
        for name, definition in additions.items():
            if name not in columns:
                connection.execute(text(f"ALTER TABLE resources ADD COLUMN {name} {definition}"))

def db_session():
    session = SessionLocal()
    try: yield session
    finally: session.close()
