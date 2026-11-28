from enum import StrEnum


class ParticipationKind(StrEnum):
    REGULAR = "regular"
    TRIAL = "trial"
    AD_HOC = "ad_hoc"


class AttendanceStatus(StrEnum):
    UNMARKED = "unmarked"
    PRESENT = "present"
    ABSENT = "absent"


class BookingStatus(StrEnum):
    BOOKED = "booked"
    MOVED = "moved"
