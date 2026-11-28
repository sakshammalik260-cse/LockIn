from collections.abc import Generator, Iterator
from contextlib import contextmanager
from typing import cast

from fastapi import Request
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@contextmanager
def transaction(factory: sessionmaker[Session]) -> Iterator[Session]:
    """Explicit unit of work: commit once on success, rollback on error, always close."""
    with factory() as session, session.begin():
        yield session


def get_session(request: Request) -> Generator[Session, None, None]:
    """Request scope never commits implicitly; handlers own explicit transactions."""
    factory = cast(sessionmaker[Session], request.app.state.session_factory)
    with factory() as session:
        try:
            yield session
        finally:
            session.rollback()
