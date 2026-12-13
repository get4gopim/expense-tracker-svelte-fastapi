from sqlalchemy.engine import URL, make_url


def asyncpg_database_url(value: str) -> URL:
    if value.startswith("postgres://"):
        value = value.replace("postgres://", "postgresql://", 1)
    url = make_url(value)
    query = dict(url.query)
    sslmode = query.pop("sslmode", None)
    if sslmode and sslmode != "disable":
        if "ssl" in query:
            raise ValueError("Set only one of sslmode or ssl in DATABASE_URL.")
        query["ssl"] = sslmode
    return url.set(drivername="postgresql+asyncpg", query=query)
