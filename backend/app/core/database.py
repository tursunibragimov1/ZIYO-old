import logging

from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

logger = logging.getLogger("ziyo.db")

from app.core.config import get_settings

settings = get_settings()


def _normalize_db_url(url: str) -> str:
    url = (url or "").strip()
    if url.startswith("postgres://"):
        return "postgresql+asyncpg://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+asyncpg://" + url[len("postgresql://"):]
    if url.startswith("sqlite:///") and "+aiosqlite" not in url:
        return "sqlite+aiosqlite:///" + url[len("sqlite:///"):]
    return url


_DB_URL = _normalize_db_url(settings.DATABASE_URL)

engine = create_async_engine(
    _DB_URL,
    echo=settings.DATABASE_ECHO,
    poolclass=NullPool if "sqlite" in _DB_URL else None,
    future=True,
)

async_session_maker = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncSession:
    async with async_session_maker() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


def _migrate_legacy_constraints(sync_conn) -> None:
    """Upgrade old SQLite referral_rewards unique constraint if it lacks reward_type."""
    if sync_conn.dialect.name != "sqlite":
        return
    row = sync_conn.execute(
        text("SELECT sql FROM sqlite_master WHERE type='table' AND name='referral_rewards'")
    ).fetchone()
    if not row or not row[0]:
        return
    ddl = row[0]
    if "uq_referrer_referred" in ddl and "uq_referrer_referred_type" not in ddl:
        sync_conn.execute(text("PRAGMA foreign_keys=OFF"))
        sync_conn.execute(text("ALTER TABLE referral_rewards RENAME TO _referral_rewards_old"))
        Base.metadata.tables["referral_rewards"].create(bind=sync_conn)
        sync_conn.execute(text(
            "INSERT INTO referral_rewards "
            "(id, referrer_id, referred_id, reward_type, amount, status, transaction_id, service_usage_id, created_at, completed_at) "
            "SELECT id, referrer_id, referred_id, reward_type, amount, status, transaction_id, service_usage_id, created_at, completed_at "
            "FROM _referral_rewards_old"
        ))
        sync_conn.execute(text("DROP TABLE _referral_rewards_old"))
        sync_conn.execute(text("PRAGMA foreign_keys=ON"))
        logger.info("Migrated legacy referral_rewards unique constraint to include reward_type")


def _add_missing_columns(sync_conn) -> None:
    """Mavjud jadvallarga yetishmayotgan ustunlarni qo'shadi (faqat ADD COLUMN).

    create_all mavjud jadvalni o'zgartirmaydi, shuning uchun eski SQLite
    bazada yangi ustunlar (masalan materials.user_id) bo'lmasa ORM xato
    beradi. Bu funksiya faqat ustun qo'shadi — hech narsani o'chirmaydi,
    mavjud ma'lumotga tegmaydi. NOT NULL ustun server_default siz qo'shilsa,
    bazada nullable qilib qo'shiladi (yangi yozuvlarda ORM default to'ldiradi).
    """
    inspector = inspect(sync_conn)
    existing_tables = set(inspector.get_table_names())
    for table in Base.metadata.sorted_tables:
        if table.name not in existing_tables:
            continue  # create_all bu jadvalni allaqachon yaratgan
        existing_cols = {c["name"] for c in inspector.get_columns(table.name)}
        for column in table.columns:
            if column.name in existing_cols:
                continue
            col_type = column.type.compile(dialect=sync_conn.dialect)
            stmt = f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {col_type}'
            default_sql = None
            if column.default is not None and column.default.is_scalar:
                arg = column.default.arg
                if isinstance(arg, bool):
                    default_sql = "1" if arg else "0"
                elif isinstance(arg, (int, float)):
                    default_sql = str(arg)
                elif isinstance(arg, str):
                    safe_arg = arg.replace("'", "''")
                    default_sql = f"'{safe_arg}'"
            if not column.nullable and default_sql is not None:
                stmt += f" NOT NULL DEFAULT {default_sql}"
            elif not column.nullable and column.server_default is not None:
                stmt += " NOT NULL"
            elif not column.nullable:
                logger.warning(
                    "Adding NOT NULL column %s.%s as nullable (no server_default)",
                    table.name, column.name,
                )
            sync_conn.execute(text(stmt))
            logger.info("Added missing column %s.%s", table.name, column.name)


async def init_db() -> None:
    import app.models  # noqa: F401 — barcha modellar metadata ga tushishi uchun
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_add_missing_columns)
        await conn.run_sync(_migrate_legacy_constraints)


async def close_db() -> None:
    await engine.dispose()