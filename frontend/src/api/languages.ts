import type { RepoStats } from "./types";

/**
 * Ngôn ngữ backend phân tích được và cách hiển thị số file theo ngôn ngữ. Khớp với
 * `analysis/graph.py` (PYTHON, JAVA, TYPESCRIPT, JAVASCRIPT, CSHARP, GO). Repo quét bằng pipeline
 * cũ chỉ có `python_files`, nên tóm tắt quay về khóa đó khi thiếu `files_by_language`.
 */

/** `color`: màu nhận diện ngôn ngữ (theo bảng màu quen thuộc của GitHub Linguist), dùng cho chấm
 *  màu và thanh tỉ lệ file; không phụ thuộc giao diện đang chọn. */
export const LANGUAGE_LABEL: Record<string, { name: string; ext: string; color: string }> = {
  python: { name: "Python", ext: ".py", color: "#3572a5" },
  java: { name: "Java", ext: ".java", color: "#b07219" },
  typescript: { name: "TypeScript", ext: ".ts/.tsx", color: "#3178c6" },
  javascript: { name: "JavaScript", ext: ".js/.jsx", color: "#f1e05a" },
  csharp: { name: "C#", ext: ".cs", color: "#178600" },
  go: { name: "Go", ext: ".go", color: "#00add8" },
};

/** Màu cho ngôn ngữ chưa có trong bảng (backend thêm ngôn ngữ trước frontend). */
export const UNKNOWN_LANGUAGE_COLOR = "#8b8b8b";

export interface LanguageCount {
  key: string;
  name: string;
  ext: string;
  color: string;
  count: number;
}

/** Số file theo ngôn ngữ (bỏ ngôn ngữ có 0 file), sắp nhiều trước. */
export function filesByLanguage(stats: RepoStats | null | undefined): LanguageCount[] {
  if (!stats) return [];
  const raw = stats.files_by_language ?? { python: stats.python_files };
  return Object.entries(raw)
    .filter((entry): entry is [string, number] => typeof entry[1] === "number" && entry[1] > 0)
    .map(([key, count]) => ({
      key,
      count,
      name: LANGUAGE_LABEL[key]?.name ?? key,
      ext: LANGUAGE_LABEL[key]?.ext ?? "",
      color: LANGUAGE_LABEL[key]?.color ?? UNKNOWN_LANGUAGE_COLOR,
    }))
    .sort((a, b) => b.count - a.count);
}

/** Tổng số file nguồn mọi ngôn ngữ. */
export function totalSourceFiles(stats: RepoStats | null | undefined): number {
  return filesByLanguage(stats).reduce((sum, l) => sum + l.count, 0);
}

/** Đuôi file -> khóa ngôn ngữ, khớp phần mở rộng các module `analysis/languages/` đăng ký. */
const EXTENSION_LANGUAGE: Record<string, string> = {
  ".py": "python",
  ".java": "java",
  ".ts": "typescript",
  ".tsx": "typescript",
  ".mts": "typescript",
  ".cts": "typescript",
  ".js": "javascript",
  ".jsx": "javascript",
  ".mjs": "javascript",
  ".cjs": "javascript",
  ".cs": "csharp",
  ".go": "go",
};

/** Ngôn ngữ của một file theo đuôi; null nếu không phải file nguồn đã biết. */
export function languageOfPath(path: string): { key: string; name: string; color: string } | null {
  const dot = path.lastIndexOf(".");
  const key = dot < 0 ? undefined : EXTENSION_LANGUAGE[path.slice(dot).toLowerCase()];
  const label = key ? LANGUAGE_LABEL[key] : undefined;
  return key && label ? { key, name: label.name, color: label.color } : null;
}
