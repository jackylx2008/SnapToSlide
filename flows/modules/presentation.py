"""生成 16:9 照片演示文稿，保持分组、顺序和图片比例。"""
from io import BytesIO
from math import ceil

from PIL import Image, ImageOps
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

from flows.modules.photos import check_cancel


def text(slide, value, x, y, width, height, size=14, color="CBD5E1", align=PP_ALIGN.LEFT):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(width), Inches(height))
    frame = box.text_frame
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = 0
    paragraph = frame.paragraphs[0]
    paragraph.text = value
    paragraph.alignment = align
    paragraph.font.name = "PingFang SC"
    paragraph.font.size = Pt(size)
    paragraph.font.color.rgb = RGBColor.from_string(color)


def write_presentation(groups, paths, options, target, cancel, progress):
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)
    deck.core_properties.title = "照片时光"
    deck.core_properties.author = "SnapToSlide"
    deck.core_properties.subject = f"{options.start.isoformat()} — {options.end.isoformat()}"
    capacity = options.photos_per_slide
    columns, rows = {1: (1, 1), 2: (2, 1), 4: (2, 2), 6: (3, 2), 9: (3, 3)}[capacity]
    page_total = sum(ceil(len(group) / capacity) for group in groups)
    warnings = []
    for group_no, group in enumerate(groups, 1):
        pages = ceil(len(group) / capacity)
        for page in range(pages):
            check_cancel(cancel)
            slide = deck.slides.add_slide(deck.slide_layouts[6])
            slide.background.fill.solid()
            slide.background.fill.fore_color.rgb = RGBColor.from_string("101827")
            text(slide, f"第 {group_no:02d} 组 · {page + 1}/{pages}", .48, .22, 6, .45, 22, "FFFFFF")
            first = group[0].taken_at.astimezone(options.start.tzinfo)
            last = group[-1].taken_at.astimezone(options.start.tzinfo)
            text(slide, f"{first:%Y-%m-%d %H:%M} — {last:%Y-%m-%d %H:%M}", .48, .78, 12, .3, 12)
            cell_w = (12.373 - (columns - 1) * .2) / columns
            cell_h = (5.68 - (rows - 1) * .18) / rows
            for index, photo in enumerate(group[page * capacity:(page + 1) * capacity]):
                check_cancel(cancel)
                x = .48 + (index % columns) * (cell_w + .2)
                y = 1.28 + (index // columns) * (cell_h + .18)
                image_h = cell_h - .28
                path = paths.get(photo.identifier)
                try:
                    if path is None:
                        raise ValueError("照片读取失败")
                    with Image.open(path) as source:
                        image = ImageOps.exif_transpose(source).convert("RGB")
                        image.thumbnail((2560, 2560))
                        data = BytesIO()
                        image.save(data, format="JPEG", quality=90)
                        width, height = image.size
                    scale = min(cell_w / width, image_h / height)
                    pw, ph = width * scale, height * scale
                    data.seek(0)
                    slide.shapes.add_picture(data, Inches(x + (cell_w - pw) / 2),
                        Inches(y + (image_h - ph) / 2), width=Inches(pw), height=Inches(ph))
                except (OSError, ValueError) as exc:
                    text(slide, "照片无法读取", x, y + image_h / 2 - .2, cell_w, .5,
                         16, "FBBF24", PP_ALIGN.CENTER)
                    warnings.append({"id": photo.identifier, "error": str(exc)})
                taken = photo.taken_at.astimezone(options.start.tzinfo)
                text(slide, f"{taken:%Y-%m-%d %H:%M:%S}", x, y + image_h, cell_w, .28, 10,
                     align=PP_ALIGN.CENTER)
            text(slide, f"SnapToSlide · {len(deck.slides)} / {page_total}", .48, 7.15, 12.3, .22, 9)
            progress("正在排版 PPT", len(deck.slides), page_total)
    check_cancel(cancel)
    deck.save(str(target))
    return len(deck.slides), warnings
