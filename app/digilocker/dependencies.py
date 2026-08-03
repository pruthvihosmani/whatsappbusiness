"""FastAPI dependencies for the DigiLocker provider boundary."""

from collections.abc import Iterator

from app.digilocker.client import DigiLockerClient


def get_digilocker_client() -> Iterator[DigiLockerClient]:
    with DigiLockerClient() as client:
        yield client
