from __future__ import annotations

import re
from abc import ABC
from abc import abstractmethod
from contextlib import contextmanager
from importlib import resources
from pathlib import Path
from typing import Iterator
from typing import Optional


PRICE_FILE_PATTERN = re.compile(r"prices_round_(\d+)_day_(-?\d+)\.csv$")


class FileReader(ABC):
    @abstractmethod
    def read_text(self, path_parts: list[str]) -> Optional[str]:
        raise NotImplementedError()

    @abstractmethod
    def list_days(self, round_num: int) -> list[int]:
        raise NotImplementedError()


class PackageResourcesReader(FileReader):
    def read_text(self, path_parts: list[str]) -> Optional[str]:
        try:
            package = "btv2.resources"
            for part in path_parts[:-1]:
                package = f"{package}.{part}"
            container = resources.files(package)
            candidate = container / path_parts[-1]
            if not candidate.is_file():
                return None
            return candidate.read_text(encoding="utf-8")
        except Exception:
            return None

    def list_days(self, round_num: int) -> list[int]:
        try:
            round_pkg = resources.files(f"btv2.resources.round{round_num}")
        except Exception:
            return []
        days: list[int] = []
        for child in round_pkg.iterdir():
            if not child.is_file():
                continue
            match = PRICE_FILE_PATTERN.match(child.name)
            if match and int(match.group(1)) == round_num:
                days.append(int(match.group(2)))
        return sorted(set(days))


class FileSystemReader(FileReader):
    def __init__(self, data_root: Path):
        self.data_root = data_root

    def read_text(self, path_parts: list[str]) -> Optional[str]:
        path = self.data_root.joinpath(*path_parts)
        if not path.is_file():
            return None
        return path.read_text(encoding="utf-8")

    def list_days(self, round_num: int) -> list[int]:
        round_dir = self.data_root / f"round{round_num}"
        if not round_dir.is_dir():
            return []
        days: list[int] = []
        for child in round_dir.iterdir():
            if not child.is_file():
                continue
            match = PRICE_FILE_PATTERN.match(child.name)
            if match and int(match.group(1)) == round_num:
                days.append(int(match.group(2)))
        return sorted(set(days))


@contextmanager
def text_lines(raw: Optional[str]) -> Iterator[list[str]]:
    if raw is None:
        yield []
        return
    yield raw.splitlines()
