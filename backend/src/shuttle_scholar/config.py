import os
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from platformdirs import user_data_path


class DataMode(StrEnum):
    SAMPLE = "sample"
    LIVE = "live"


@dataclass(frozen=True, slots=True)
class Settings:
    data_dir: Path
    data_mode: DataMode = DataMode.SAMPLE
    secure_cookies: bool = False
    trusted_origins: tuple[str, ...] = ()

    @property
    def database_path(self) -> Path:
        return self.data_dir / f"shuttle-scholar-{self.data_mode.value}.sqlite3"

    @classmethod
    def from_environment(cls) -> "Settings":
        configured_directory = os.environ.get("SHUTTLE_DATA_DIR")
        data_dir = (
            Path(configured_directory).expanduser().resolve()
            if configured_directory
            else user_data_path("ShuttleScholarAcademy", appauthor=False)
        )
        secure_value = os.environ.get("SHUTTLE_COOKIE_SECURE", "false").lower()
        if secure_value not in {"true", "false", "1", "0"}:
            raise ValueError("SHUTTLE_COOKIE_SECURE must be true, false, 1, or 0.")
        trusted_origins = tuple(
            origin.strip().rstrip("/")
            for origin in os.environ.get("SHUTTLE_TRUSTED_ORIGINS", "").split(",")
            if origin.strip()
        )
        return cls(
            data_dir=data_dir,
            data_mode=DataMode(os.environ.get("SHUTTLE_DATA_MODE", "sample")),
            secure_cookies=secure_value in {"true", "1"},
            trusted_origins=trusted_origins,
        )
