"""Resolve lời gọi TS/JS tới hàm, class, method trong repo (giai đoạn 1).

Thứ tự (plan TS/JS, mục "Resolve lời gọi"), theo binding của tên đầu tiên mà extractor đã
tính:
- `scope`: tên khai báo trong file (hàm lồng, hàm hoặc class cùng file, namespace);
- `import`: binding import, theo vết `export` và re-export (`export { x } from`, `export *`)
  tới file định nghĩa thật, tối đa 8 bước, có chống vòng; `ns.f()` với `import * as ns`;
- `self`: `this.m()` tìm trong class rồi lên lớp cha trong repo;
- `super`: `super.m()` và `super(...)`;
- `new A()` trỏ tới `A.constructor` nếu có, không thì tới node class;
- `jsx`: `<Comp />` tìm như một lời gọi qua scope/import, ghi `via = "jsx"`.

Không tạo cạnh:
- tên toàn cục không khai báo trong file (`console.log`, `fetch`, `expect`): external,
  `via = "global"`;
- binding import tới package ngoài repo: external, `via = "import_external"`;
- method của lớp cha ngoài repo (`class A extends Component`, `this.setState()`): external,
  `via = "inherited_external"`.

Không đoán theo tên (quyết định T6): `x.m()` với `x` là biến hoặc tham số thành
`unresolved_internal`, `reason = "unknown_receiver"`. Suy kiểu receiver là giai đoạn 2.

Ý tưởng nối symbol qua re-export lấy từ Graphify (xem `docs/reference-graphify.md`); cài đặt
là của dự án này.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..parsing.typescript.model import (
    B_DEF,
    B_FREE,
    B_IMPORT,
    B_LOCAL,
    B_NONE,
    B_SUPER,
    B_THIS,
    DEFAULT,
    F_CLASS,
    F_ENUM,
    F_INTERFACE,
    F_NAMESPACE,
    JSX,
    NAMESPACE,
    NEW,
    SUPER_CALL,
    TsCall,
    TsDef,
    TsFile,
    TsImport,
)
from .call_resolver import EXTERNAL, RESOLVED, UNRESOLVED, Resolution
from .ts_modules import IN_REPO, MISSING, ModuleResolver

MAX_REEXPORT_DEPTH = 8
CONSTRUCTOR = "constructor"
CLASS_FORMS = frozenset({F_CLASS, F_INTERFACE, F_ENUM})

# `via` riêng của TS/JS (xem confidence.py): "jsx" là mức high.
VIA_JSX = "jsx"
VIA_GLOBAL = "global"
VIA_IMPORT_EXTERNAL = "import_external"
VIA_INHERITED_EXTERNAL = "inherited_external"

# Lý do không resolve được (`Resolution.reason`).
UNKNOWN_RECEIVER = "unknown_receiver"  # receiver là biến, tham số hoặc biểu thức
LOCAL_VALUE = "local_value"  # gọi biến hoặc tham số (callback, prop): giá trị không biết
UNKNOWN_METHOD = "unknown_method"  # class trong repo nhưng không có method tên này
UNKNOWN_EXPORT = "unknown_export"  # module trong repo không export tên này
VALUE_EXPORT = "value_export"  # tên trỏ tới giá trị không phải hàm (`memo(...)`, object)
MISSING_MODULE = "missing_module"  # import tương đối hoặc alias không tìm thấy file
NOT_CALLABLE = "not_callable"  # gọi namespace hoặc cả module

# Loại đích trung gian khi đi theo đường dẫn tên.
_DEF = "def"
_MODULE = "module"
_EXT = "external"
_MISSING = "missing"
_VALUE = "value"
_NONE = "none"


@dataclass(frozen=True, slots=True)
class Target:
    kind: str
    file: str = ""
    qual: str = ""
    package: str = ""
    reason: str = ""


def node_id(rel_path: str, qual: str) -> str:
    return f"{rel_path}::{qual}"


class TsIndex:
    """Định nghĩa, import và export của mọi file TS/JS trong repo."""

    def __init__(self, files: list[TsFile], modules: ModuleResolver) -> None:
        self.files = {f.rel_path: f for f in files}
        self.modules = modules
        self.defs: dict[tuple[str, str], TsDef] = {}
        for f in files:
            for d in f.defs:
                self.defs.setdefault((f.rel_path, d.qualname), d)

    def get(self, target: Target) -> TsDef | None:
        return self.defs.get((target.file, target.qual)) if target.kind == _DEF else None

    # --- import và export ------------------------------------------------------------------

    def import_target(self, from_file: str, imp: TsImport) -> Target:
        mod = self.modules.resolve(from_file, imp.specifier)
        if mod.kind == MISSING:
            return Target(_MISSING, reason=MISSING_MODULE)
        if mod.kind != IN_REPO:
            return Target(_EXT, package=mod.package)
        if imp.imported == NAMESPACE:
            return Target(_MODULE, mod.path)
        return self.export_target(mod.path, imp.imported or DEFAULT)

    def export_target(self, rel_path: str, name: str, depth: int = 0,
                      seen: frozenset[tuple[str, str]] = frozenset()) -> Target:
        """Định nghĩa mà `name` được export từ file trỏ tới, theo vết re-export."""
        key = (rel_path, name)
        f = self.files.get(rel_path)
        if f is None or depth > MAX_REEXPORT_DEPTH or key in seen:
            return Target(_NONE, reason=UNKNOWN_EXPORT)
        seen = seen | {key}
        for e in f.exports:
            if e.exported != name or e.exported == NAMESPACE:
                continue
            if e.specifier is None:
                if e.local is None:
                    return Target(_VALUE, reason=VALUE_EXPORT)
                return self.local_target(rel_path, e.local, depth + 1, seen)
            mod = self.modules.resolve(rel_path, e.specifier)
            if mod.kind == MISSING:
                return Target(_MISSING, reason=MISSING_MODULE)
            if mod.kind != IN_REPO:
                return Target(_EXT, package=mod.package)
            if e.imported == NAMESPACE:
                return Target(_MODULE, mod.path)
            return self.export_target(mod.path, e.imported or name, depth + 1, seen)
        if name == DEFAULT:  # `export *` không mang theo default
            return Target(_NONE, reason=UNKNOWN_EXPORT)
        external: Target | None = None
        for e in f.exports:
            if e.exported != NAMESPACE or e.specifier is None:
                continue
            mod = self.modules.resolve(rel_path, e.specifier)
            if mod.kind == IN_REPO:
                found = self.export_target(mod.path, name, depth + 1, seen)
                if found.kind not in (_NONE,):
                    return found
            elif mod.kind != MISSING and external is None:
                external = Target(_EXT, package=mod.package)
        return external or Target(_NONE, reason=UNKNOWN_EXPORT)

    def local_target(self, rel_path: str, local: str, depth: int = 0,
                     seen: frozenset[tuple[str, str]] = frozenset()) -> Target:
        """Tên cấp module của một file: định nghĩa, binding import, hoặc giá trị khác."""
        f = self.files[rel_path]
        if local in f.module_defs:
            return Target(_DEF, rel_path, f.module_defs[local])
        imp = f.import_bindings.get(local)
        if imp is not None:
            mod = self.modules.resolve(rel_path, imp.specifier)
            if mod.kind == MISSING:
                return Target(_MISSING, reason=MISSING_MODULE)
            if mod.kind != IN_REPO:
                return Target(_EXT, package=mod.package)
            if imp.imported == NAMESPACE:
                return Target(_MODULE, mod.path)
            return self.export_target(mod.path, imp.imported or DEFAULT, depth + 1, seen)
        return Target(_VALUE, reason=VALUE_EXPORT)

    # --- thành viên và kế thừa -------------------------------------------------------------

    def member(self, target: Target, name: str) -> Target:
        """`<target>.<name>`: export của module, thành viên namespace, thành viên tĩnh của
        class (gồm lớp cha trong repo)."""
        if target.kind == _MODULE:
            return self.export_target(target.file, name)
        if target.kind != _DEF:
            return target  # external giữ external; lỗi giữ lý do
        d = self.get(target)
        if d is None:
            return Target(_NONE, reason=UNKNOWN_EXPORT)
        if d.form == F_NAMESPACE:
            qual = f"{d.qualname}.{name}"
            if (target.file, qual) in self.defs:
                return Target(_DEF, target.file, qual)
            return Target(_NONE, reason=UNKNOWN_EXPORT)
        if d.form in CLASS_FORMS:
            return self.find_member(target.file, d.qualname, name)
        return Target(_NONE, reason=UNKNOWN_METHOD)

    def find_member(self, rel_path: str, cls: str, name: str,
                    seen: frozenset[tuple[str, str]] = frozenset()) -> Target:
        """Method `name` của class, tìm lên các lớp cha trong repo. External nếu không thấy và
        có lớp cha ngoài repo (ví dụ `React.Component`)."""
        key = (rel_path, cls)
        if key in seen or len(seen) > MAX_REEXPORT_DEPTH:
            return Target(_NONE, reason=UNKNOWN_METHOD)
        seen = seen | {key}
        qual = f"{cls}.{name}"
        if (rel_path, qual) in self.defs:
            return Target(_DEF, rel_path, qual)
        external = False
        for sup in self.supers(rel_path, cls):
            if sup.kind == _DEF:
                found = self.find_member(sup.file, sup.qual, name, seen)
                if found.kind == _DEF:
                    return found
                external = external or found.kind == _EXT
            elif sup.kind == _EXT:
                external = True
        if external:
            return Target(_EXT, reason=VIA_INHERITED_EXTERNAL)
        return Target(_NONE, reason=UNKNOWN_METHOD)

    def supers(self, rel_path: str, cls: str, implements: bool = False) -> list[Target]:
        d = self.defs.get((rel_path, cls))
        if d is None:
            return []
        names = [*d.extends, *d.implements] if implements else d.extends
        return [self.type_target(rel_path, d, n) for n in names]

    def type_target(self, rel_path: str, at: TsDef, dotted: str) -> Target:
        """Tên kiểu ở mệnh đề extends/implements của `at`, tìm như một tên trong file."""
        parts = dotted.split(".")
        head = parts[0]
        f = self.files[rel_path]
        target: Target | None = None
        scope = at.parent
        while scope:  # class lồng trong hàm hoặc class khác
            if (rel_path, f"{scope}.{head}") in self.defs:
                target = Target(_DEF, rel_path, f"{scope}.{head}")
                break
            scope = scope.rpartition(".")[0] or None
        if target is None:
            if head in f.module_defs:
                target = Target(_DEF, rel_path, f.module_defs[head])
            elif head in f.import_bindings:
                target = self.import_target(rel_path, f.import_bindings[head])
            else:
                target = Target(_EXT)  # tên toàn cục: `Error`, `HTMLElement`
        for part in parts[1:]:
            target = self.member(target, part)
        return target


class TsResolver:
    def __init__(self, index: TsIndex) -> None:
        self.index = index

    def resolve(self, call: TsCall, f: TsFile) -> Resolution:
        res = self._resolve(call, f)
        if call.kind == JSX and res.kind == RESOLVED:
            return Resolution(RESOLVED, VIA_JSX, res.callee_id, res.candidates)
        return res

    def _resolve(self, call: TsCall, f: TsFile) -> Resolution:
        b = call.binding
        if b == B_NONE:
            return Resolution(UNRESOLVED, "", reason=UNKNOWN_RECEIVER)
        if b == B_LOCAL:
            reason = LOCAL_VALUE if len(call.path) == 1 else UNKNOWN_RECEIVER
            return Resolution(UNRESOLVED, "", reason=reason)
        if b == B_FREE:
            return Resolution(EXTERNAL, VIA_GLOBAL, external_root=call.path[0])
        if b == B_THIS:
            if call.cls is None or len(call.path) != 2:
                return Resolution(UNRESOLVED, "", reason=UNKNOWN_RECEIVER)
            found = self.index.find_member(f.rel_path, call.cls, call.path[1])
            return self._finish(call, found, "self")
        if b == B_SUPER:
            return self._super(call, f)
        if b == B_DEF:
            target = Target(_DEF, f.rel_path, call.binding_qual)
            via = "scope"
        elif b == B_IMPORT:
            target = self.index.import_target(f.rel_path, f.import_bindings[call.path[0]])
            via = "import"
        else:
            return Resolution(UNRESOLVED, "", reason=UNKNOWN_RECEIVER)
        for part in call.path[1:]:
            target = self.index.member(target, part)
        return self._finish(call, target, via)

    def _super(self, call: TsCall, f: TsFile) -> Resolution:
        if call.cls is None:
            return Resolution(UNRESOLVED, "", reason=UNKNOWN_RECEIVER)
        name = CONSTRUCTOR if call.kind == SUPER_CALL else (
            call.path[1] if len(call.path) == 2 else "")
        if not name:
            return Resolution(UNRESOLVED, "", reason=UNKNOWN_RECEIVER)
        external = False
        for sup in self.index.supers(f.rel_path, call.cls):
            if sup.kind == _EXT:
                external = True
                continue
            d = self.index.get(sup)
            if d is None:
                continue
            found = self.index.find_member(sup.file, sup.qual, name)
            if found.kind == _DEF:
                return self._finish(call, found, "super")
            if call.kind == SUPER_CALL and found.kind != _EXT:
                # Lớp cha không có constructor: trỏ tới class như `new B()`.
                return self._finish(call, sup, "super")
            external = external or found.kind == _EXT
        if external:
            return Resolution(EXTERNAL, VIA_INHERITED_EXTERNAL)
        return Resolution(UNRESOLVED, "", reason=UNKNOWN_METHOD)

    def _finish(self, call: TsCall, target: Target, via: str) -> Resolution:
        if target.kind == _DEF:
            d = self.index.get(target)
            if d is None:
                return Resolution(UNRESOLVED, "", reason=UNKNOWN_EXPORT)
            if d.form == F_NAMESPACE:
                return Resolution(UNRESOLVED, "", reason=NOT_CALLABLE)
            qual = d.qualname
            if d.form in CLASS_FORMS and call.kind in (NEW, SUPER_CALL):
                ctor = f"{qual}.{CONSTRUCTOR}"
                if (target.file, ctor) in self.index.defs:
                    qual = ctor
            callee = node_id(target.file, qual)
            return Resolution(RESOLVED, via, callee, [callee])
        if target.kind == _EXT:
            if via in ("self", "super") or target.reason == VIA_INHERITED_EXTERNAL:
                return Resolution(EXTERNAL, VIA_INHERITED_EXTERNAL)
            root = target.package or call.path[0]
            return Resolution(EXTERNAL, VIA_IMPORT_EXTERNAL, external_root=root)
        if target.kind == _MODULE:
            return Resolution(UNRESOLVED, "", reason=NOT_CALLABLE)
        return Resolution(UNRESOLVED, "", reason=target.reason or UNKNOWN_EXPORT)


__all__ = ["CONSTRUCTOR", "LOCAL_VALUE", "MISSING_MODULE", "NOT_CALLABLE", "UNKNOWN_EXPORT",
           "UNKNOWN_METHOD", "UNKNOWN_RECEIVER", "VALUE_EXPORT", "VIA_GLOBAL",
           "VIA_IMPORT_EXTERNAL", "VIA_INHERITED_EXTERNAL", "VIA_JSX", "Target", "TsIndex",
           "TsResolver", "node_id"]
