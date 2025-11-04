"""
Database connection and session management.
"""
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool
from contextlib import contextmanager
from typing import Generator
import os

from app.config import settings
from app.models.schema import Base


def get_database_url() -> str:
    """Get SQLite database URL."""
    # Ensure data directory exists
    db_dir = os.path.dirname(settings.database_path)
    os.makedirs(db_dir, exist_ok=True)
    
    return f"sqlite:///{settings.database_path}"


# Create engine
engine = create_engine(
    get_database_url(),
    connect_args={"check_same_thread": False},  # Needed for SQLite
    poolclass=StaticPool,  # Use static pool for SQLite
    echo=False  # Set to True for SQL debugging
)

# Enable foreign keys for SQLite
@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_conn, connection_record):
    """Enable foreign key constraints in SQLite."""
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


# Create session factory
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db():
    """Initialize database - create all tables."""
    Base.metadata.create_all(bind=engine)
    print(f"✓ Database initialized at {settings.database_path}")


@contextmanager
def get_db() -> Generator[Session, None, None]:
    """
    Context manager for database sessions.
    
    Usage:
        with get_db() as db:
            # Use db session
            pass
    """
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def get_db_dependency():
    """
    Dependency for FastAPI routes.
    
    Usage in route:
        @app.get("/something")
        def route(db: Session = Depends(get_db_dependency)):
            pass
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()