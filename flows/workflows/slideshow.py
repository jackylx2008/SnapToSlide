"""扫描、分组预览、导出的场景编排。"""
import json
import math
import os
import tempfile
import uuid
from datetime import datetime
from pathlib import Path

from flows.modules.models import group_photos
from flows.modules.photos import check_cancel
from flows.modules.presentation import write_presentation
from logging_config import get_logger

logger = get_logger(__name__)


def scan(source, options, cancel, progress):
    photos, warnings = source.scan(options, cancel, progress)
    check_cancel(cancel)
    # 再次校验适配器结果；结束时间不包含在范围内。
    photos = [p for p in photos if options.start <= p.taken_at < options.end]
    groups = group_photos(photos, options.gap_seconds)
    preview = {
        "photo_count": sum(map(len, groups)), "group_count": len(groups),
        "slide_count": sum(math.ceil(len(g) / options.photos_per_slide) for g in groups),
        "warnings": warnings,
        "groups": [{"number": i, "count": len(g),
                    "start": g[0].taken_at.isoformat(), "end": g[-1].taken_at.isoformat(),
                    "slides": math.ceil(len(g) / options.photos_per_slide)}
                   for i, g in enumerate(groups, 1)],
    }
    logger.info("分组完成：%s 张照片，%s 组", preview["photo_count"], len(groups))
    return groups, preview


def export(context, source, groups, options, cancel, progress):
    if not groups:
        raise ValueError("所选时间范围没有照片")
    output = context.output_dir
    output.mkdir(parents=True, exist_ok=True)
    session = uuid.uuid4().hex[:12]
    stem = f"photos_{options.start:%Y%m%d}_{options.end:%Y%m%d}_{session}"
    destination = output / f"{stem}.pptx"
    report_path = output / f"{stem}.json"
    with tempfile.TemporaryDirectory(prefix=".snap-", dir=output) as temporary:
        directory = Path(temporary)
        photos = [p for group in groups for p in group]
        paths, failures = source.export(photos, directory, options, cancel, progress,
            timeout=context.config["flows"]["slideshow"]["image_timeout_seconds"])
        check_cancel(cancel)
        if not paths:
            reasons = list(dict.fromkeys(f["error"] for f in failures))
            raise RuntimeError("没有可用照片。" + "；".join(reasons[:3]))
        temporary_ppt = directory / "result.pptx"
        pages, image_failures = write_presentation(groups, paths, options, temporary_ppt, cancel, progress)
        failures = {f["id"]: f for f in [*image_failures, *failures]}
        if len(failures) == len(photos):
            raise RuntimeError("所有照片均无法解码，未生成 PPT")
        report = {
            "created_at": datetime.now().astimezone().isoformat(),
            "start": options.start.isoformat(), "end_exclusive": options.end.isoformat(),
            "gap_seconds": options.gap_seconds, "photos_per_slide": options.photos_per_slide,
            "photo_count": len(photos), "group_count": len(groups), "slide_count": pages,
            "failed_count": len(failures), "failures": list(failures.values()),
            "groups": [[p.identifier for p in group] for group in groups],
        }
        temporary_report = directory / "report.json"
        temporary_report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        check_cancel(cancel)
        os.replace(temporary_ppt, destination)
        try:
            os.replace(temporary_report, report_path)
        except OSError:
            destination.unlink(missing_ok=True)
            raise
    logger.info("PPT 生成完成：%s 页，%s 张照片失败", pages, len(failures))
    return {"filename": destination.name, "report": report_path.name, "slide_count": pages,
            "failed_count": len(failures)}
