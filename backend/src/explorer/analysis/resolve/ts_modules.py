"""Đổi specifier của import TS/JS (`./a`, `@/lib/x`, `react`) thành file trong repo.

Thứ tự (plan TS/JS, mục "Resolve module"), dừng ở bước đầu tiên tìm ra file:
1. URL hoặc module dựng sẵn của Node (`node:fs`, `fs`): external.
2. Đường dẫn tương đối: thử đúng tên, đổi đuôi `.js` thành `.ts/.tsx` (quy ước ESM của TS),
   thêm đuôi, rồi `/index.<đuôi>`.
3. Alias `compilerOptions.paths` rồi `baseUrl` của `tsconfig.json` hoặc `jsconfig.json` ở thư
   mục cha gần nhất của file đang xét, theo `extends` tương đối tối đa 5 cấp.
4. Workspace (giai đoạn 3, T12): tên package khớp `name` của một `package.json` trong repo
   thì trỏ tới entry của package đó (`exports`, rồi `module`, `main`, rồi `index`). Entry nằm
   trong thư mục build chưa quét (`dist/`, `lib/`, `build/`, `es/`, `cjs/`) thì thử file nguồn
   cùng tên dưới `src/` (`dist/commit/index.mjs` -> `src/commit/index.ts`). Không tìm ra file
   nào thì là MISSING.
5. Còn lại: external (package trong `node_modules`, không đọc).

Không đọc `node_modules`, alias của Vite/Webpack, `extends` trỏ vào package (`@tsconfig/...`),
`imports` (`#x`) của `package.json`.

Ý tưởng thứ tự thử đuôi, `index` và đọc `paths`/`baseUrl` theo thư mục cha gần nhất lấy từ
codebase-memory-mcp (`path_alias.h`, `pass_pkgmap.c`, xem
`docs/reference-codebase-memory-mcp.md`); cài đặt là của dự án này.
"""

from __future__ import annotations

import json
import posixpath
from dataclasses import dataclass
from typing import Any

# Kết quả `ModuleResolver.resolve` (`ModuleTarget.kind`).
IN_REPO = "file"
EXTERNAL = "external"
MISSING = "missing"  # đường dẫn tương đối hoặc alias khớp nhưng không có file mã nguồn

CODE_EXTENSIONS = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs")
# Specifier viết đuôi JS nhưng file thật là TS (`import "./a.js"` -> `a.ts`).
_JS_TO_TS = {".js": (".ts", ".tsx"), ".jsx": (".tsx",), ".mjs": (".mts",), ".cjs": (".cts",)}
CONFIG_NAMES = ("tsconfig.json", "jsconfig.json")
PACKAGE_JSON = "package.json"
MAX_EXTENDS = 5
# Thư mục build thường chứa entry của package; thử file nguồn tương ứng dưới `src/`.
_BUILD_DIRS = ("dist/", "lib/", "build/", "es/", "esm/", "cjs/", "out/")
# Điều kiện trong `exports` được thử theo thứ tự; `types` bỏ qua vì trỏ tới `.d.ts`.
_CONDITIONS = ("source", "import", "module", "default", "require", "node", "browser")

NODE_BUILTINS = frozenset({
    "assert", "async_hooks", "buffer", "child_process", "cluster", "console", "constants",
    "crypto", "dgram", "diagnostics_channel", "dns", "domain", "events", "fs", "http", "http2",
    "https", "inspector", "module", "net", "os", "path", "perf_hooks", "process", "punycode",
    "querystring", "readline", "repl", "stream", "string_decoder", "sys", "timers", "tls",
    "trace_events", "tty", "url", "util", "v8", "vm", "wasi", "worker_threads", "zlib",
})


@dataclass(frozen=True, slots=True)
class ModuleTarget:
    kind: str  # IN_REPO | EXTERNAL | MISSING
    path: str = ""  # file trong repo với IN_REPO
    package: str = ""  # tên package cấp đầu với EXTERNAL (`react`, `@nestjs/common`)


def is_config_file(name: str) -> bool:
    """File cấu hình được đọc cùng mã nguồn: `tsconfig*.json`, `jsconfig*.json` (gồm
    `tsconfig.base.json`, `tsconfig.app.json` thường được `extends`) và `package.json`."""
    return name == PACKAGE_JSON or (
        name.endswith(".json") and name.startswith(("tsconfig", "jsconfig")))


def strip_jsonc(text: str) -> str:
    """Bỏ chú thích `//`, `/* */` và dấu phẩy thừa trước `}`/`]`, giữ nguyên chuỗi (kể cả
    chuỗi chứa `,}` hay `//`)."""
    out: list[str] = []
    comma = -1  # vị trí trong `out` của dấu phẩy mà sau nó mới chỉ có khoảng trắng/chú thích
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            out.append(text[i:j + 1])
            comma = -1
            i = j + 1
        elif text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
        else:
            if ch in "}]" and comma >= 0:
                out[comma] = ""
            if ch == ",":
                comma = len(out)
            elif not ch.isspace():
                comma = -1
            out.append(ch)
            i += 1
    return "".join(out)


def parse_jsonc(data: bytes) -> dict[str, Any] | None:
    try:
        value = json.loads(strip_jsonc(data.decode("utf-8-sig", "replace")))
    except (ValueError, RecursionError):  # lồng quá sâu: bỏ qua file, không làm sập lần quét
        return None
    return value if isinstance(value, dict) else None


@dataclass(frozen=True, slots=True)
class _Options:
    """`compilerOptions` đã gộp theo `extends`. Đường dẫn tương đối với gốc repo."""

    base_url: str | None  # thư mục của `baseUrl`
    paths: tuple[tuple[str, tuple[str, ...]], ...]  # mẫu -> các đích, theo thứ tự khai báo
    paths_base: str  # thư mục mà đích của `paths` tính từ đó


def _norm(path: str) -> str | None:
    """Chuẩn hoá đường dẫn tương đối với gốc repo; None nếu ra ngoài repo."""
    p = posixpath.normpath(path)
    if p == ".":
        return ""
    if p == ".." or p.startswith(("../", "/")):
        return None
    return p


def _join(base: str, rel: str) -> str | None:
    return _norm(posixpath.join(base, rel) if base else rel)


@dataclass(frozen=True, slots=True)
class Package:
    """Một `package.json` có `name` trong repo (T12)."""

    name: str
    directory: str  # thư mục chứa package.json, tương đối với gốc repo; "" là gốc
    data: dict[str, Any]

    @property
    def private(self) -> bool:
        return self.data.get("private") is True


_MAX_EXPORT_DEPTH = 6


def _condition_target(value: Any, depth: int = 0) -> str | None:
    """Đích của một mục `exports`: chuỗi, hoặc object điều kiện (`{import, require, ...}`).
    Giới hạn độ sâu cho cả mảng lẫn object: package.json lồng hàng trăm `[` không được làm
    sập lần quét bằng RecursionError."""
    if depth > _MAX_EXPORT_DEPTH:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return next((t for v in value if (t := _condition_target(v, depth + 1))), None)
    if isinstance(value, dict):
        for cond in _CONDITIONS:
            if cond in value:
                found = _condition_target(value[cond], depth + 1)
                if found:
                    return found
    return None


def _export_entry(exports: Any, subpath: str) -> str | None:
    """Đích của `subpath` (`.`, `./commit`) theo trường `exports` của package.json."""
    if isinstance(exports, (str, list)) or (isinstance(exports, dict) and exports and not any(
            k.startswith(".") for k in exports)):
        return _condition_target(exports) if subpath == "." else None
    if not isinstance(exports, dict):
        return None
    if subpath in exports:
        return _condition_target(exports[subpath])
    for key, value in exports.items():  # mẫu `./*`, `./utils/*`
        star = key.find("*")
        if star < 0:
            continue
        prefix, suffix = key[:star], key[star + 1:]
        if subpath.startswith(prefix) and subpath.endswith(suffix) and len(subpath) >= len(
                prefix) + len(suffix):
            target = _condition_target(value)
            if target:
                return target.replace("*", subpath[len(prefix):len(subpath) - len(suffix)])
    return None


class ModuleResolver:
    def __init__(self, files: set[str], configs: dict[str, dict[str, Any]]) -> None:
        """`files`: mọi file mã nguồn TS/JS đã quét. `configs`: đường dẫn file tsconfig,
        jsconfig hoặc package.json -> nội dung đã parse."""
        self.files = files
        self.configs = configs
        self._options: dict[str, _Options | None] = {}
        self._nearest: dict[str, str | None] = {}
        self._cache: dict[tuple[str, str], ModuleTarget] = {}
        self.packages: dict[str, Package] = {}
        self._by_dir: dict[str, Package] = {}  # thư mục -> package.json trong đó (kể cả không tên)
        for path, data in sorted(configs.items()):
            if posixpath.basename(path) != PACKAGE_JSON:
                continue
            name = data.get("name")
            pkg = Package(name if isinstance(name, str) else "", posixpath.dirname(path), data)
            self._by_dir[pkg.directory] = pkg
            if pkg.name and pkg.name not in self.packages:
                self.packages[pkg.name] = pkg

    def resolve(self, from_file: str, specifier: str) -> ModuleTarget:
        key = (posixpath.dirname(from_file), specifier)
        hit = self._cache.get(key)
        if hit is None:
            hit = self._cache[key] = self._resolve(key[0], specifier)
        return hit

    def _resolve(self, from_dir: str, spec: str) -> ModuleTarget:
        if not spec or "://" in spec or spec.startswith(("node:", "data:")):
            return ModuleTarget(EXTERNAL, package=spec.split(":", 1)[0] if spec else "")
        if spec.startswith(("./", "../")) or spec in (".", ".."):
            base = _join(from_dir, spec)
            found = self._try(base) if base is not None else None
            if found is None and base is not None:
                # Thư mục có package.json (`require("..")`): entry của package đó, như Node.
                pkg = self._by_dir.get(base.rstrip("/"))
                found = self.package_file(pkg) if pkg is not None else None
            return ModuleTarget(IN_REPO, found) if found else ModuleTarget(MISSING)
        if spec.startswith("/"):
            return ModuleTarget(MISSING)
        package = _package_name(spec)
        if package in NODE_BUILTINS:
            return ModuleTarget(EXTERNAL, package=package)
        options = self._options_for(from_dir)
        if options is not None:
            found_alias = self._alias(options, spec)
            if found_alias is not None:
                return found_alias
        pkg = self.packages.get(package)
        if pkg is not None:
            subpath = "." + spec[len(package):] if spec != package else "."
            found = self.package_file(pkg, subpath)
            return ModuleTarget(IN_REPO, found) if found else ModuleTarget(MISSING)
        return ModuleTarget(EXTERNAL, package=package)

    # --- workspace (T12) ---------------------------------------------------------------------

    def package_file(self, pkg: Package, subpath: str = ".") -> str | None:
        """File mã nguồn trong repo mà `<tên package><subpath>` trỏ tới."""
        data = pkg.data
        targets: list[str] = []
        if "exports" in data:
            entry = _export_entry(data["exports"], subpath)
            if entry:
                targets.append(entry)
        elif subpath == ".":
            targets.extend(v for k in ("source", "module", "main")
                           if isinstance(v := data.get(k), str) and v)
        else:
            targets.append(subpath)
        if subpath == ".":
            targets.append("index")
        for target in targets:
            base = _join(pkg.directory, target)
            found = self._try(base) if base is not None else None
            if found is None and base is not None:
                found = self._source_of(pkg.directory, target)
            if found:
                return found
        if subpath == ".":
            base = _join(pkg.directory, "src/index")
            return self._try(base) if base is not None else None
        return None

    def _source_of(self, directory: str, target: str) -> str | None:
        """File nguồn của một entry trong thư mục build: `./dist/a/index.mjs` -> `src/a/index`
        (đổi đuôi theo `_try`). Bỏ phần đuôi kiểu `.cjs.js`, `.esm.js`, `.min.js`."""
        rel = target.removeprefix("./")
        build = next((d for d in _BUILD_DIRS if rel.startswith(d)), None)
        if build is None:
            return None
        stem = rel[len(build):]
        for suffix in (".d.ts", ".d.mts", ".d.cts"):
            stem = stem.removesuffix(suffix)
        stem = posixpath.splitext(stem)[0]
        for extra in (".cjs", ".esm", ".min", ".mjs", ".es", ".umd"):
            stem = stem.removesuffix(extra)
        candidates = [f"src/{stem}"]
        name = posixpath.basename(stem)
        if "." in name or name == posixpath.basename(directory) or "-" in name:
            # `dist/changesets-cli.cjs.js`: tên ghép từ tên package, không phải tên file nguồn.
            candidates.append("src/index")
        for candidate in candidates:
            base = _join(directory, candidate)
            found = self._try(base) if base is not None else None
            if found:
                return found
        return None

    def library_entries(self) -> list[str]:
        """File entry (`.`) của mọi package không `private` có file nguồn trong repo: export
        của chúng là API của thư viện (điểm vào, T12)."""
        out: list[str] = []
        for pkg in self.packages.values():
            if pkg.private:
                continue
            found = self.package_file(pkg)
            if found and found not in out:
                out.append(found)
        return out

    def _alias(self, options: _Options, spec: str) -> ModuleTarget | None:
        best: tuple[int, str, tuple[str, ...]] | None = None
        for pattern, targets in options.paths:
            star = pattern.find("*")
            if star < 0:
                if pattern == spec:
                    best = (len(pattern) + 1, "", targets)
                    break
                continue
            prefix, suffix = pattern[:star], pattern[star + 1:]
            if (spec.startswith(prefix) and spec.endswith(suffix)
                    and len(spec) >= len(prefix) + len(suffix)
                    and (best is None or len(prefix) > best[0])):
                best = (len(prefix), spec[len(prefix):len(spec) - len(suffix)], targets)
        if best is not None:
            for target in best[2]:
                base = _join(options.paths_base, target.replace("*", best[1], 1))
                found = self._try(base) if base is not None else None
                if found:
                    return ModuleTarget(IN_REPO, found)
            if best[0] > 0:
                return ModuleTarget(MISSING)
            # Pattern bắt mọi tên (`"*": ["src/*"]`) mà không có file: như TypeScript, quay về
            # cách resolve thường (package của workspace, rồi npm). Alias có tiền tố (`@/*`) mà
            # không thấy file vẫn là MISSING, để lộ ra alias hỏng.
        if options.base_url is not None:
            base = _join(options.base_url, spec)
            found = self._try(base) if base is not None else None
            if found:
                return ModuleTarget(IN_REPO, found)
        return None

    def _try(self, base: str) -> str | None:
        if base in self.files:
            return base
        root, ext = posixpath.splitext(base)
        for alt in _JS_TO_TS.get(ext, ()):
            if root + alt in self.files:
                return root + alt
        for ext in CODE_EXTENSIONS:
            if base + ext in self.files:
                return base + ext
        for ext in CODE_EXTENSIONS:
            candidate = posixpath.join(base, "index" + ext) if base else "index" + ext
            if candidate in self.files:
                return candidate
        return None

    # --- tsconfig ---------------------------------------------------------------------------

    def _options_for(self, from_dir: str) -> _Options | None:
        config = self._nearest_config(from_dir)
        if config is None:
            return None
        if config not in self._options:
            self._options[config] = self._load(config)
        return self._options[config]

    def _nearest_config(self, directory: str) -> str | None:
        if directory in self._nearest:
            return self._nearest[directory]
        found: str | None = None
        for name in CONFIG_NAMES:
            candidate = posixpath.join(directory, name) if directory else name
            if candidate in self.configs:
                found = candidate
                break
        if found is None and directory:
            found = self._nearest_config(posixpath.dirname(directory))
        self._nearest[directory] = found
        return found

    def _load(self, config: str) -> _Options:
        """Gộp `compilerOptions` theo `extends`: file con ghi đè file cha; với `extends` là
        mảng (TS 5), file sau trong mảng ghi đè file trước."""
        chain: list[str] = []  # thứ tự áp dụng: cha trước, con sau
        self._linearize(config, chain, set())
        base_url: str | None = None
        paths: dict[str, tuple[str, ...]] = {}
        paths_base = ""
        paths_set = False
        for path in chain:
            options = self.configs[path].get("compilerOptions")
            if not isinstance(options, dict):
                continue
            here = posixpath.dirname(path)
            if isinstance(options.get("baseUrl"), str):
                base_url = _join(here, options["baseUrl"])
            raw = options.get("paths")
            if isinstance(raw, dict):
                paths = {k: tuple(v for v in vs if isinstance(v, str))
                         for k, vs in raw.items() if isinstance(k, str) and isinstance(vs, list)}
                paths_base = here
                paths_set = True
        if paths_set and base_url is not None:
            paths_base = base_url  # `paths` tính từ `baseUrl` nếu có
        return _Options(base_url, tuple(paths.items()), paths_base)

    def _linearize(self, config: str, out: list[str], seen: set[str]) -> None:
        """Thêm vào `out` các file cha của `config` (theo thứ tự `extends`) rồi tới `config`."""
        if config in seen or len(seen) > MAX_EXTENDS:
            return
        seen.add(config)
        for parent in self._extends(config):
            self._linearize(parent, out, seen)
        out.append(config)

    def _extends(self, config: str) -> list[str]:
        """File cha trong repo của `config`, theo thứ tự viết (`extends` là chuỗi hoặc mảng).
        Gói npm (`@tsconfig/node20`) không có trong repo nên bỏ qua."""
        ext = self.configs[config].get("extends")
        names = ext if isinstance(ext, list) else [ext]
        out: list[str] = []
        for name in names:
            if not isinstance(name, str) or not name.startswith(("./", "../")):
                continue
            target = _join(posixpath.dirname(config), name)
            if target is None:
                continue
            if target not in self.configs and target + ".json" in self.configs:
                target += ".json"
            if target in self.configs:
                out.append(target)
        return out


def _package_name(spec: str) -> str:
    """`@scope/pkg/sub` -> `@scope/pkg`, `lodash/fp` -> `lodash`."""
    parts = spec.split("/")
    if spec.startswith("@") and len(parts) > 1:
        return "/".join(parts[:2])
    return parts[0]
