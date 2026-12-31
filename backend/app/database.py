from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, DeclarativeBase
from .config import DATABASE_URL


def engine_options(url: str) -> dict:
    """Datetime columns hold UTC without an offset. PostgreSQL first converts a time written with an offset
    to the session's time zone, and a server installed outside Docker uses the machine's local one."""
    return {"connect_args": {"options": "-c timezone=utc"}} if url.startswith("postgresql") else {}


engine = create_engine(DATABASE_URL, **engine_options(DATABASE_URL))
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
