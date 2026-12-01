"""Value-origin labels shared by synthetic demo fixtures."""

from enum import StrEnum


class ValueOrigin(StrEnum):
    ORIGINAL = "original"
    DERIVED = "derived"
    SYNTHETIC = "synthetic"
