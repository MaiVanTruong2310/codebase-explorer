import type { RepoStats } from "./types";

/**
 * Ngôn ngữ backend phân tích được và cách hiển thị số file theo ngôn ngữ. Khớp với
 * `analysis/graph.py` (PYTHON, JAVA, TYPESCRIPT, JAVASCRIPT, CSHARP, GO). Repo quét bằng pipeline
 * cũ chỉ có `python_files`, nên tóm tắt quay về khóa đó khi thiếu `files_by_language`.
 */

export const LANGUAGE_LABEL: Record<string, { name: string; ext: string }> = {
  python: { name: "Python", ext: ".py" },
  java: { name: "Java", ext: ".java" },
  typescript: { name: "TypeScript", ext: ".ts/.tsx" },
  javascript: { name: "JavaScript", ext: ".js/.jsx" },
  csharp: { name: "C#", ext: ".cs" },
  go: { name: "Go", ext: ".go" },
};

export interface LanguageCount {
  key: string;
  name: string;
  ext: string;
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
    }))
    .sort((a, b) => b.count - a.count);
}

/** Tổng số file nguồn mọi ngôn ngữ. */
export function totalSourceFiles(stats: RepoStats | null | undefined): number {
  return filesByLanguage(stats).reduce((sum, l) => sum + l.count, 0);
}
