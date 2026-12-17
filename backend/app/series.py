from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.book_kind import require_kind_fits_series
from app.database import get_session
from app.models import Book, Series, SeriesVolume
from app.schemas import (
    BookKind,
    BookResponse,
    SeriesCreate,
    SeriesResponse,
    SeriesVolumeUpdate,
)

router = APIRouter(tags=["series"])


def _error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _require_series(session: Session, series_id: str) -> Series:
    series = session.get(Series, series_id)
    if series is None:
        raise _error(404, "series_not_found", "Reihe nicht gefunden.")
    return series


def _require_book(session: Session, book_id: str) -> Book:
    book = session.get(Book, book_id)
    if book is None:
        raise _error(404, "book_not_found", "Buch nicht gefunden.")
    return book


def _require_free_name(session: Session, name: str, *, own_id: str | None = None) -> None:
    taken = {
        series.name.casefold()
        for series in session.scalars(select(Series))
        if series.id != own_id
    }
    if name.casefold() in taken:
        raise _error(409, "series_name_taken", "Eine Reihe mit diesem Namen existiert bereits.")


def _volume_taken() -> HTTPException:
    return _error(
        409,
        "series_volume_taken",
        "Diese Bandnummer ist in der Reihe bereits vergeben.",
    )


@router.get("/series", response_model=list[SeriesResponse])
def list_series(session: Session = Depends(get_session)) -> list[Series]:
    return list(session.scalars(select(Series).order_by(Series.name, Series.id)))


@router.post("/series", response_model=SeriesResponse, status_code=201)
def create_series(
    payload: SeriesCreate, session: Session = Depends(get_session)
) -> Series:
    _require_free_name(session, payload.name)
    series = Series(name=payload.name)
    session.add(series)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise _error(
            409, "series_name_taken", "Eine Reihe mit diesem Namen existiert bereits."
        ) from error
    return series


@router.patch("/series/{series_id}", response_model=SeriesResponse)
def rename_series(
    series_id: str,
    payload: SeriesCreate,
    session: Session = Depends(get_session),
) -> Series:
    series = _require_series(session, series_id)
    _require_free_name(session, payload.name, own_id=series.id)
    series.name = payload.name
    session.commit()
    return series


@router.delete("/series/{series_id}", status_code=204)
def delete_series(series_id: str, session: Session = Depends(get_session)) -> Response:
    # The books stay; their volume entries are removed with the series.
    session.delete(_require_series(session, series_id))
    session.commit()
    return Response(status_code=204)


@router.put("/books/{book_id}/series", response_model=BookResponse)
def set_book_series(
    book_id: str,
    payload: SeriesVolumeUpdate,
    session: Session = Depends(get_session),
) -> Book:
    book = _require_book(session, book_id)
    series = _require_series(session, payload.series_id)
    holder = session.scalar(
        select(SeriesVolume.book_id).where(
            SeriesVolume.series_id == series.id,
            SeriesVolume.volume == payload.volume,
            SeriesVolume.book_id != book.id,
        )
    )
    if holder is not None:
        raise _volume_taken()
    require_kind_fits_series(session, book, BookKind(book.kind), series_id=series.id)

    if book.series_membership is None:
        book.series_membership = SeriesVolume(series=series, volume=payload.volume)
    else:
        book.series_membership.series = series
        book.series_membership.volume = payload.volume
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise _volume_taken() from error
    return book


@router.delete("/books/{book_id}/series", response_model=BookResponse)
def remove_book_from_series(
    book_id: str, session: Session = Depends(get_session)
) -> Book:
    book = _require_book(session, book_id)
    book.series_membership = None
    session.commit()
    return book
