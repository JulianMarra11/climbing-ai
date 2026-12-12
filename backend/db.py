"""The database: SQLite on your own computer, Postgres on the live site.

SQLAlchemy writes the SQL for whichever database the URL names, so the rest of
the code doesn't care which one it is. A URL looks like sqlite:///data/climbs.db
(a file) or postgresql://user:password@host/name (a server). The live site's
URL comes from the DATABASE_URL setting on Render and is a secret: it holds the
database password.
"""
import threading
from pathlib import Path

from sqlalchemy import MetaData, create_engine, make_url

metadata = MetaData()  # every table registers itself here, so they can be created together
# Functions that bring an older database up to date, run once per engine after the
# missing tables are made: create_all adds missing tables but not missing columns.
upgrades = []

_engines = {}
_engines_lock = threading.Lock()


def _normalize(url):
    """Hosting providers hand out postgres:// or postgresql:// URLs; tell SQLAlchemy
    to talk to them with psycopg (version 3), the driver in requirements.txt."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def kind_of(url):
    """Which database a URL names, as "sqlite" or "postgresql": safe to show anyone,
    unlike the URL itself, which can hold a password. Doesn't connect."""
    return make_url(_normalize(url)).get_backend_name()


def engine_for(url):
    """The engine (a pool of connections) for a database URL, made once per URL. The
    first time, it creates any missing tables and, for SQLite, the file's folder."""
    url = _normalize(url)
    with _engines_lock:
        if url not in _engines:
            parsed = make_url(url)
            if parsed.get_backend_name() == "sqlite" and parsed.database:
                Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)
            # pool_pre_ping checks a connection still works before using it: hosted
            # databases close idle connections, and the free plan sleeps a lot.
            engine = create_engine(url, pool_pre_ping=True)
            metadata.create_all(engine)
            for upgrade in upgrades:
                upgrade(engine)
            _engines[url] = engine
        return _engines[url]
