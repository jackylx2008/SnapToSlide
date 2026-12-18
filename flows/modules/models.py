"""照片、分组和用户参数。时间使用带时区的 datetime。"""
from dataclasses import dataclass
from datetime import datetime
import math


@dataclass(frozen=True)
class Photo:
    identifier: str
    taken_at: datetime


@dataclass(frozen=True)
class Options:
    start: datetime
    end: datetime
    gap_seconds: float = 10
    photos_per_slide: int = 4
    allow_icloud_download: bool = False

    def __post_init__(self):
        if self.start.tzinfo is None or self.end.tzinfo is None:
            raise ValueError("时间必须包含时区")
        if self.start >= self.end:
            raise ValueError("结束时间必须晚于开始时间")
        if not math.isfinite(self.gap_seconds) or not 0 < self.gap_seconds <= 31536000:
            raise ValueError("分组间隔必须大于 0 且不超过 31536000 秒")
        if type(self.photos_per_slide) is not int or self.photos_per_slide not in (1, 2, 4, 6, 9):
            raise ValueError("每页照片数必须为 1、2、4、6 或 9")
        if type(self.allow_icloud_download) is not bool:
            raise ValueError("iCloud 下载选项必须为布尔值")

    @classmethod
    def from_dict(cls, data):
        if "gap_minutes" in data:
            raise ValueError("分组间隔已改为秒，请刷新网页后重试")
        return cls(
            datetime.fromisoformat(data["start"]), datetime.fromisoformat(data["end"]),
            float(data.get("gap_seconds", 10)), data.get("photos_per_slide", 4),
            data.get("allow_icloud_download", False),
        )


def group_photos(photos: list[Photo], gap_seconds: float) -> list[list[Photo]]:
    if not math.isfinite(gap_seconds) or gap_seconds <= 0:
        raise ValueError("分组间隔必须大于 0")
    groups = []
    for photo in sorted(photos, key=lambda p: (p.taken_at, p.identifier)):
        if not groups or (photo.taken_at - groups[-1][-1].taken_at).total_seconds() > gap_seconds:
            groups.append([])
        groups[-1].append(photo)
    return groups
