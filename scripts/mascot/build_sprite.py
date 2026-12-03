"""Dựng sprite sheet cho mascot từ các ảnh lưới sinh bằng AI (nền hồng #FF00FF).

Quy trình, mỗi trạng thái một ảnh lưới (idle, thinking, talking, wave, oops):
  1. Tách nền hồng thành trong suốt, khử viền hồng ở mép lông.
  2. Cắt từng ô, căn theo chân (đáy) và tâm phần thân dưới để các khung không bị trượt.
  3. Đưa các trạng thái về cùng tỉ lệ, ghép thành một sprite sheet WebP có alpha
     và ghi file manifest JSON (kích thước khung, số khung, thời lượng từng khung).

Script này chỉ chạy một lần khi có ảnh mới. Nó cần Pillow và numpy, vốn KHÔNG phải thư viện
của dự án (không nằm trong requirements), nên chạy bằng Python hệ thống chứ không phải
backend/.venv, và không được import từ mã ứng dụng.

Ví dụ:
    python scripts/mascot/build_sprite.py --src <thư_mục_ảnh> \
        --out frontend/src/features/mascot --preview <thư_mục_xem_thử>

Thư mục --src chứa idle.webp, thinking.webp, talking.webp, wave.webp, oops.webp
(png/jpg cũng được). Ảnh nguồn không được đưa vào repo.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

KEY = np.array([255.0, 0.0, 255.0], dtype=np.float32)
# Độ "hồng" m = min(R, B) - G. Nền thật có m gần 255, lông trắng và nét viền có m gần 0.
M_OPAQUE = 25.0  # m không quá ngưỡng này: giữ nguyên, coi là đặc
M_CLEAR = 225.0  # m từ ngưỡng này trở lên: nền, trong suốt hoàn toàn
# Mảnh rời không có pixel nào đặc hơn mức này bị coi là nhiễu nền. Đo trên 5 ảnh hiện có:
# nhiễu ở mép ảnh có độ đặc tối đa 56, còn vạch "tai vẫy" mảnh nhất đạt 135.
SOLID_ALPHA = 100
FEET_BAND = 0.30  # phần thân dưới (theo tỉ lệ chiều cao ô) dùng để tìm tâm ngang
TARGET_LOWER_W = 170  # bề rộng phần thân dưới sau khi co về, tính bằng pixel
MARGIN = 6  # lề trong suốt quanh khung, tránh cụt viền sau khi co ảnh
MAX_COLUMNS = 6


@dataclass(frozen=True)
class Sheet:
    """Một trạng thái: tên, kích thước lưới và thời lượng (ms) của từng khung."""

    name: str
    cols: int
    rows: int
    durations_ms: tuple[int, ...]

    @property
    def frames(self) -> int:
        return len(self.durations_ms)


SHEETS = (
    Sheet("idle", 2, 2, (800, 700, 140, 700)),
    Sheet("thinking", 3, 2, (320, 300, 300, 300, 300, 320)),
    Sheet("talking", 2, 2, (160, 130, 160, 130)),
    Sheet("wave", 2, 2, (220, 260, 260, 220)),
    Sheet("oops", 2, 2, (350, 450, 450, 450)),
)


def key_out(rgb: np.ndarray) -> np.ndarray:
    """Tách nền hồng, trả về mảng RGBA uint8 (màu đã khử phần hồng ở mép)."""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    m = np.minimum(r, b) - g
    alpha = 1.0 - np.clip(m / 255.0, 0.0, 1.0)
    alpha = np.where(m <= M_OPAQUE, 1.0, alpha)
    alpha = np.where(m >= M_CLEAR, 0.0, alpha)
    # Pixel mép là hỗn hợp màu thật và màu nền: obs = a*F + (1-a)*KEY, giải ngược ra F.
    fg = (rgb - (1.0 - alpha)[..., None] * KEY) / np.maximum(alpha, 1e-3)[..., None]
    fg = np.clip(fg, 0.0, 255.0)
    fg[alpha <= 0.0] = 0.0
    return np.dstack([fg, alpha * 255.0]).round().astype(np.uint8)


def label_components(mask: np.ndarray) -> tuple[np.ndarray, int]:
    """Gán nhãn cho các vùng pixel liền nhau (8 hướng); nhãn 0 là nền. Không cần scipy."""
    height, width = mask.shape
    flat = mask.ravel().tolist()
    labels = [0] * (height * width)
    count = 0
    for start in np.flatnonzero(mask).tolist():
        if labels[start]:
            continue
        count += 1
        labels[start] = count
        stack = [start]
        while stack:
            pos = stack.pop()
            y, x = divmod(pos, width)
            for ny in range(max(y - 1, 0), min(y + 2, height)):
                for nx in range(max(x - 1, 0), min(x + 2, width)):
                    near = ny * width + nx
                    if flat[near] and not labels[near]:
                        labels[near] = count
                        stack.append(near)
    return np.array(labels, dtype=np.int32).reshape(height, width), count


def drop_specks(rgba: np.ndarray) -> np.ndarray:
    """Xoá các mảnh nhiễu tách rời: mảnh nào không có pixel đặc (alpha >= SOLID_ALPHA)."""
    alpha = rgba[..., 3]
    labels, count = label_components(alpha > 8)
    strongest = np.zeros(count + 1, dtype=np.uint8)
    np.maximum.at(strongest, labels.ravel(), alpha.ravel())
    noise = (strongest[labels] < SOLID_ALPHA) & (labels > 0)
    cleaned = rgba.copy()
    cleaned[noise] = 0
    return cleaned


@dataclass
class Frame:
    image: Image.Image  # RGBA, đã tách nền, chưa co
    anchor_x: float  # tâm ngang phần thân dưới, tính trong ảnh của ô
    anchor_y: float  # đáy chân
    lower_w: float  # bề rộng phần thân dưới


def cut_frames(path: Path, sheet: Sheet) -> list[Frame]:
    rgb = np.asarray(Image.open(path).convert("RGB"), dtype=np.float32)
    rgba = drop_specks(key_out(rgb))
    height, width = rgba.shape[:2]
    frames: list[Frame] = []
    for index in range(sheet.frames):
        row, col = divmod(index, sheet.cols)
        x0, x1 = round(col * width / sheet.cols), round((col + 1) * width / sheet.cols)
        y0, y1 = round(row * height / sheet.rows), round((row + 1) * height / sheet.rows)
        cell = rgba[y0:y1, x0:x1]
        ys, xs = np.nonzero(cell[..., 3] > 127)
        if ys.size == 0:
            raise SystemExit(
                f"{path.name}: ô {index + 1} không có hình, kiểm tra lưới {sheet.cols}x{sheet.rows}"
            )
        feet = int(ys.max())
        band = ys >= feet - FEET_BAND * (y1 - y0)
        low_xs = xs[band]
        frames.append(
            Frame(
                image=Image.fromarray(cell, "RGBA"),
                anchor_x=(int(low_xs.min()) + int(low_xs.max())) / 2.0,
                anchor_y=float(feet),
                lower_w=float(low_xs.max() - low_xs.min()),
            )
        )
    return frames


def scale_frame(frame: Image.Image, factor: float) -> Image.Image:
    """Co ảnh trên không gian alpha nhân sẵn để mép không bị viền màu."""
    size = (max(1, round(frame.width * factor)), max(1, round(frame.height * factor)))
    return frame.convert("RGBa").resize(size, Image.Resampling.LANCZOS).convert("RGBA")


def build(src: Path, out: Path, preview: Path | None) -> None:
    scaled: dict[str, list[tuple[Image.Image, float, float]]] = {}
    for sheet in SHEETS:
        found = [
            p for p in src.glob(f"{sheet.name}.*") if p.suffix.lower() in {".webp", ".png", ".jpg"}
        ]
        if not found:
            raise SystemExit(f"Thiếu ảnh cho trạng thái '{sheet.name}' trong {src}")
        frames = cut_frames(found[0], sheet)
        factor = TARGET_LOWER_W / statistics.median(f.lower_w for f in frames)
        scaled[sheet.name] = [
            (scale_frame(f.image, factor), f.anchor_x * factor, f.anchor_y * factor) for f in frames
        ]

    # Khung chung đủ chứa mọi tư thế (tay giơ, tai vẫy, giọt nước...) quanh điểm neo.
    left = right = top = bottom = 0.0
    for items in scaled.values():
        for img, ax, ay in items:
            box = img.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
            if box is None:
                continue
            left, right = max(left, ax - box[0]), max(right, box[2] - ax)
            top, bottom = max(top, ay - box[1]), max(bottom, box[3] - ay)
    frame_w = int(np.ceil(left + right)) + 2 * MARGIN
    frame_h = int(np.ceil(top + bottom)) + 2 * MARGIN
    origin_x, origin_y = left + MARGIN, top + MARGIN

    atlas = Image.new("RGBA", (frame_w * MAX_COLUMNS, frame_h * len(SHEETS)), (0, 0, 0, 0))
    states: dict[str, dict[str, object]] = {}
    for row, sheet in enumerate(SHEETS):
        for col, (img, ax, ay) in enumerate(scaled[sheet.name]):
            # Dán vào ô đệm đúng cỡ khung trước: ảnh của ô nguồn rộng hơn khung, dán thẳng vào
            # sheet thì phần trong suốt của nó đè mất khung bên cạnh.
            tile = Image.new("RGBA", (frame_w, frame_h), (0, 0, 0, 0))
            tile.paste(img, (round(origin_x - ax), round(origin_y - ay)))
            atlas.paste(tile, (col * frame_w, row * frame_h))
        states[sheet.name] = {
            "row": row,
            "frames": sheet.frames,
            "durationsMs": list(sheet.durations_ms),
        }

    out.mkdir(parents=True, exist_ok=True)
    atlas.save(out / "snow-fox.webp", "WEBP", quality=88, alpha_quality=100, method=6)
    manifest = {
        "frameWidth": frame_w,
        "frameHeight": frame_h,
        "columns": MAX_COLUMNS,
        "states": states,
    }
    (out / "snow-fox.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    size_kb = (out / "snow-fox.webp").stat().st_size / 1024
    print(f"Khung {frame_w}x{frame_h}, sheet {atlas.width}x{atlas.height}, {size_kb:.0f} KB")

    if preview is not None:
        preview.mkdir(parents=True, exist_ok=True)
        for name, bg in (("dark", (18, 20, 32, 255)), ("light", (247, 248, 251, 255))):
            sheet_bg = Image.new("RGBA", atlas.size, bg)
            sheet_bg.alpha_composite(atlas)
            sheet_bg.convert("RGB").save(preview / f"contact-{name}.png")
        # Chồng các khung của mỗi trạng thái lên nhau để thấy khung nào bị trượt.
        for row, sheet in enumerate(SHEETS):
            stack = Image.new("RGBA", (frame_w, frame_h), (18, 20, 32, 255))
            for col in range(sheet.frames):
                left_px, top_px = col * frame_w, row * frame_h
                tile = atlas.crop((left_px, top_px, left_px + frame_w, top_px + frame_h))
                tile.putalpha(tile.getchannel("A").point(lambda v: v * 45 // 100))
                stack.alpha_composite(tile)
            stack.convert("RGB").save(preview / f"overlay-{sheet.name}.png")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--src", type=Path, required=True, help="thư mục chứa ảnh lưới nguồn")
    parser.add_argument("--out", type=Path, required=True, help="thư mục ghi snow-fox.webp/.json")
    parser.add_argument("--preview", type=Path, help="thư mục ghi ảnh xem thử (không bắt buộc)")
    args = parser.parse_args()
    build(args.src, args.out, args.preview)
    return 0


if __name__ == "__main__":
    sys.exit(main())
