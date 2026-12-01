import { useState } from "react";

/** Chữ cái đầu của tên, dùng khi chưa có ảnh đại diện. */
export function getInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "CE";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0] ?? ""}${parts[parts.length - 1][0] ?? ""}`.toUpperCase();
}

/** Ảnh đại diện nếu có và tải được; lỗi hoặc chưa đặt thì hiện chữ cái đầu của tên. */
export function AvatarContent({ name, src }: { name: string; src?: string }) {
  // Nhớ URL đã lỗi (không phải cờ bool) để ảnh mới sau khi đổi vẫn được thử lại.
  const [failed, setFailed] = useState<string | null>(null);
  if (src && failed !== src) {
    return <img src={src} alt="" className="ce-avatar-img" onError={() => setFailed(src)} />;
  }
  return <>{getInitials(name)}</>;
}

const MAX_AVATAR_BYTES = 256 * 1024;
const OUTPUT_SIZE = 256;
const ACCEPTED_TYPES = ["image/png", "image/jpeg", "image/webp"];

/** Lỗi người dùng đọc được khi chọn ảnh không dùng được. */
export class AvatarFileError extends Error {}

/** Vùng cắt: góc trên trái và cạnh của hình vuông, tính theo pixel của ảnh gốc. */
export interface CropRect {
  x: number;
  y: number;
  size: number;
}

/** Kiểm tra loại file rồi giải mã ảnh. Ném `AvatarFileError` khi không dùng được. */
export async function loadAvatarImage(file: File): Promise<HTMLImageElement> {
  if (!ACCEPTED_TYPES.includes(file.type)) {
    throw new AvatarFileError("Chỉ nhận ảnh PNG, JPEG hoặc WebP.");
  }
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    if (img.naturalWidth <= 0 || img.naturalHeight <= 0) throw new Error("empty");
    return img;
  } catch {
    throw new AvatarFileError("Không đọc được ảnh này.");
  } finally {
    // Ảnh đã giải mã xong, vẽ lên canvas không cần URL nữa.
    URL.revokeObjectURL(url);
  }
}

function toBlob(canvas: HTMLCanvasElement, type: string, quality: number): Promise<Blob | null> {
  return new Promise((resolve) => canvas.toBlob(resolve, type, quality));
}

/**
 * Cắt `crop` của ảnh, thu về 256x256 rồi nén (WebP, lùi về JPEG nếu trình duyệt không hỗ
 * trợ) để vừa giới hạn 256 KB của backend. Ném `AvatarFileError` khi không xuất được.
 */
export async function renderAvatar(img: HTMLImageElement, crop: CropRect): Promise<Blob> {
  const canvas = document.createElement("canvas");
  canvas.width = OUTPUT_SIZE;
  canvas.height = OUTPUT_SIZE;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new AvatarFileError("Trình duyệt không xử lý được ảnh.");
  ctx.drawImage(img, crop.x, crop.y, crop.size, crop.size, 0, 0, OUTPUT_SIZE, OUTPUT_SIZE);
  for (const type of ["image/webp", "image/jpeg"]) {
    const blob = await toBlob(canvas, type, 0.85);
    if (blob && blob.type === type && blob.size <= MAX_AVATAR_BYTES) return blob;
  }
  throw new AvatarFileError("Ảnh sau khi thu nhỏ vẫn quá lớn.");
}
