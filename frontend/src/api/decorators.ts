/**
 * Cách hiển thị `decorators` và `entry_decorator` của node.
 *
 * Ngoài decorator thật (Python `@app.get`, Java `@Test`, attribute C#...), backend gắn
 * "decorator giả" có dạng `<tiền tố>:<loại>` cho điểm vào theo quy ước của ngôn ngữ, không phải
 * decorator viết trong code: `go:*` (`analysis/languages/go.py`), `csharp:main`, `next:*`,
 * `package:export`, `alembic:migration` (`analysis/entry_points.py`). Hiện các giá trị này với
 * dấu `@` sẽ gây hiểu nhầm, nên đổi sang nhãn mô tả.
 */

const PSEUDO_LABEL: Record<string, string> = {
  "go:main": "func main (package main)",
  "go:init": "func init",
  "go:exported": "Go: hàm exported của thư viện",
  "go:interface": "Go: cài method của interface chuẩn",
  "go:abstract": "Go: method khai báo trong interface",
  "go:generated": "Go: code sinh tự động",
  "csharp:main": "C#: Main",
  "package:export": "export của package",
  "alembic:migration": "migration Alembic",
};

/** Có phải decorator giả do backend gắn (không có trong code) hay không. */
export function isPseudoDecorator(name: string): boolean {
  return /^[a-z]+:/.test(name);
}

/** Nhãn hiển thị: decorator thật thêm `@`, decorator giả đổi sang mô tả. */
export function decoratorLabel(name: string): string {
  if (!isPseudoDecorator(name)) return `@${name}`;
  const known = PSEUDO_LABEL[name];
  if (known) return known;
  if (name.startsWith("next:")) return `Next.js: ${name.slice("next:".length)}`;
  return name;
}
