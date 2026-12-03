"""Resolve lời gọi hàm tới định nghĩa trong cùng repo, theo tên (heuristic, không suy kiểu).

Phân loại mỗi lời gọi:
- resolved: đúng một ứng viên.
- ambiguous: nhiều ứng viên cùng tên.
- unresolved_internal: không thấy định nghĩa trong repo (hoặc không thể biết, xem `reason`).
- external: thư viện ngoài hoặc builtin, nhận ra qua import hoặc tên builtin.

`via` cho biết đường resolve: scope, import, self, super, star_import, assigned
(kiểu của biến suy từ phép gán đơn giản `x = Foo()`), receiver (kiểu của kết quả lời
gọi trước, `f().m()`), name, builtin, builtin_method, inherited_external.
Kết quả `via=name` là đoán theo tên toàn repo, kém tin cậy nhất.
"""

from __future__ import annotations

import builtins
import sys
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from ..parsing.python import (
    CALL_ATTR,
    CALL_DYNAMIC,
    CALL_EXPR,
    CALL_NAME,
    CALL_SUPER,
    CLASS,
    METHOD,
    Call,
    CallShape,
    Definition,
    FileResult,
)

RESOLVED = "resolved"
AMBIGUOUS = "ambiguous"
UNRESOLVED = "unresolved_internal"
EXTERNAL = "external"
KINDS = (RESOLVED, AMBIGUOUS, UNRESOLVED, EXTERNAL)

BUILTIN_NAMES = frozenset(dir(builtins))
STDLIB_NAMES = frozenset(sys.stdlib_module_names)
BUILTIN_METHODS = frozenset(
    name
    for typ in (str, bytes, bytearray, list, dict, set, frozenset, tuple, int, float,
                complex, object, memoryview, range, slice)
    for name in dir(typ)
    if not name.startswith("_")
)

_MAX_DEPTH = 6
# Module chỉ chứa công cụ khai báo kiểu: annotation trỏ vào đây không cho biết kiểu thật.
_UNINFORMATIVE_TYPE_ROOTS = frozenset({"typing", "typing_extensions"})


@dataclass(slots=True)
class Resolution:
    kind: str
    via: str
    callee_id: str | None = None
    candidates: list[str] = field(default_factory=list)
    reason: str = ""  # lý do phụ với unresolved_internal
    external_root: str = ""  # tên module ngoài cấp đầu, ví dụ "os"
    # Đoán theo tên method khi không biết kiểu receiver, và tên đó trùng method của kiểu
    # builtin (`items.append()` có thể là list.append): dễ là cạnh sai.
    shadows_builtin: bool = False


def _from_ids(ids: list[str], via: str) -> Resolution:
    unique = sorted(set(ids))
    if len(unique) == 1:
        return Resolution(RESOLVED, via, unique[0], unique)
    return Resolution(AMBIGUOUS, via, None, unique)


class RepoIndex:
    """Chỉ mục toàn repo: định nghĩa, module, package, tên."""

    def __init__(self, files: Iterable[FileResult]) -> None:
        self.files: dict[str, FileResult] = {}
        self.defs: dict[str, Definition] = {}
        self.top_level_by_name: dict[str, list[str]] = defaultdict(list)
        self.methods_by_name: dict[str, list[str]] = defaultdict(list)
        self.packages: set[str] = set()
        self.module_suffix: dict[str, list[str]] = defaultdict(list)
        self._mro_cache: dict[str, tuple[list[str], bool]] = {}

        for fr in files:
            self.files.setdefault(fr.module_id, fr)
            for d in fr.definitions:
                if d.id in self.defs:
                    continue  # định nghĩa lại cùng tên trong cùng phạm vi: giữ cái đầu
                self.defs[d.id] = d
                if d.kind == METHOD:
                    self.methods_by_name[d.name].append(d.id)
                elif d.parent_id == d.module_id:
                    self.top_level_by_name[d.name].append(d.id)

        # Mọi tiền tố thư mục là một package (kể cả namespace package không có __init__.py).
        for module_id in list(self.files):
            parts = module_id.split(".")
            for i in range(1, len(parts) + 1):
                self.packages.add(".".join(parts[:i]))
        # sorted: thứ tự trong module_suffix quyết định ứng viên được chọn; lặp trên set thì
        # thứ tự đổi theo PYTHONHASHSEED và cùng repo có thể ra cạnh khác nhau giữa hai lần quét.
        for name in sorted(self.packages):
            parts = name.split(".")
            for i in range(1, len(parts)):
                self.module_suffix[".".join(parts[i:])].append(name)

    # ----- module -----

    def find_modules(self, dotted: str, from_module: str) -> list[str]:
        """Tìm module/package trong repo khớp `dotted`: khớp chính xác hoặc khớp hậu tố
        (repo có thư mục gốc lồng, ví dụ `src/app/x.py` được import là `app.x`)."""
        if dotted in self.packages:
            return [dotted]
        top = dotted.split(".")[0]
        if top in STDLIB_NAMES:
            return []  # `import logging` không trỏ vào `myapp/logging.py`
        matches = self.module_suffix.get(dotted, [])
        if len(matches) <= 1:
            return list(matches)
        # Ưu tiên module có cùng tiền tố gốc với file đang import.
        def shared(m: str) -> int:
            root = m[: len(m) - len(dotted)].rstrip(".")
            return len(root) if from_module == root or from_module.startswith(root + ".") else -1
        best = max(shared(m) for m in matches)
        return [m for m in matches if shared(m) == best] if best >= 0 else list(matches)

    def _reexports_attribute(self, pkg: str, name: str) -> bool:
        """Package `pkg` có định nghĩa hoặc re-export thuộc tính `name` (khác submodule
        `pkg.name`) không. `from pkg import name` lấy thuộc tính của `pkg/__init__` trước,
        chỉ khi không có mới lấy submodule.

        Với `from .x import *`, chỉ xét định nghĩa và phép gán trực tiếp trong module `x`
        (không đi tiếp), để tránh đệ quy qua `split_module` và để `__init__` chỉ có import
        `*` không che submodule cùng tên."""
        if f"{pkg}.{name}" in self.defs:
            return True
        fr = self.files.get(pkg)
        if fr is None:
            return False
        if name in fr.assignments.get(pkg, {}):
            return True
        if name in fr.imports and fr.imports[name] != f"{pkg}.{name}":
            return True
        for star in fr.star_imports:
            for m in self.find_modules(star, pkg):
                star_fr = self.files.get(m)
                if f"{m}.{name}" in self.defs or (
                        star_fr is not None and name in star_fr.assignments.get(m, {})):
                    return True
        return False

    def split_module(self, dotted: str, from_module: str) -> list[tuple[str, list[str]]]:
        parts = dotted.split(".")
        for i in range(len(parts), 0, -1):
            mods = self.find_modules(".".join(parts[:i]), from_module)
            if mods:
                if i == len(parts) and len(parts) >= 2:
                    pkg_parts = parts[:-1]
                    name = parts[-1]
                    pkg_mods = self.find_modules(".".join(pkg_parts), from_module)
                    reexported = [
                        (pkg, [name]) for pkg in pkg_mods
                        if self._reexports_attribute(pkg, name)
                    ]
                    if reexported:
                        return reexported
                return [(m, parts[i:]) for m in mods]
        return []

    def _is_repo_class_attr(self, class_id: str, attr_name: str, depth: int) -> bool:
        """Kiểm tra xem thuộc tính `attr_name` của class `class_id` (hoặc các lớp cha trong MRO)
        có được gán bằng một object thuộc class trong repo hay không."""
        if depth > _MAX_DEPTH:
            return False
        order, _ = self.mro(class_id)
        for cls in order:
            nested_id = f"{cls}.{attr_name}"
            if nested_id in self.defs and self.defs[nested_id].kind == CLASS:
                return True
            cls_def = self.defs.get(cls)
            if cls_def is None:
                continue
            fr = self.files.get(cls_def.module_id)
            if fr is None:
                continue
            val = fr.assignments.get(cls, {}).get(attr_name)
            if val is None:
                continue
            if val.literal is not None:
                return False
            if val.is_call:
                typ = self._result_type(val.shape, fr, cls, depth + 1)
                return typ is not None and typ[0] == "class"
            res = self.resolve_chain(val.shape.chain, fr, cls, depth + 1)
            return (res.kind == RESOLVED and res.callee_id is not None
                    and self.defs[res.callee_id].kind == CLASS)
        for cls in order:
            cls_def = self.defs.get(cls)
            if cls_def is None:
                continue
            fr = self.files.get(cls_def.module_id)
            if fr is None:
                continue
            annot = fr.annotations.get(cls, {}).get(attr_name)
            if annot is not None:
                annot_typ = self._resolve_type_chain(annot, fr, cls, depth + 1)
                return annot_typ is not None and annot_typ[0] == "class"
        return False

    def lookup_in_module(self, module_id: str, rest: list[str],
                         depth: int = 0) -> tuple[list[str], bool]:
        """Tìm `module_id.rest...`, đi theo re-export (import trong module đó).

        Trả về (ids, inherited_external)."""
        if not rest or depth > _MAX_DEPTH:
            return [], False
        exact = f"{module_id}.{'.'.join(rest)}"
        if exact in self.defs:
            return [exact], False
        head = f"{module_id}.{rest[0]}"
        if head in self.defs and len(rest) >= 2 and self.defs[head].kind == CLASS:
            found, external = self.class_member(head, rest[1])
            if found and len(rest) == 2:
                return [found], False
            if external:
                if len(rest) == 2:
                    return [], True
                if not self._is_repo_class_attr(head, rest[1], depth):
                    return [], True
        fr = self.files.get(module_id)
        if fr is None:
            return [], False
        if rest[0] in fr.imports:
            target = ".".join([fr.imports[rest[0]], *rest[1:]])
            ids: list[str] = []
            ext_found = False
            for m, r in self.split_module(target, module_id):
                m_ids, m_ext = self.lookup_in_module(m, r, depth + 1)
                ids.extend(m_ids)
                ext_found = ext_found or m_ext
            return ids, ext_found
        alias = fr.assignments.get(module_id, {}).get(rest[0])
        if alias is not None and not alias.is_call and alias.literal is None:
            # Bí danh cấp module: `ConflictError = ConflictException`
            res = self.resolve_chain(alias.shape.chain + tuple(rest[1:]), fr, module_id,
                                     depth + 1)
            if res.kind in (RESOLVED, AMBIGUOUS):
                return res.candidates, False
            if res.kind == EXTERNAL and res.via == "inherited_external":
                return [], True
        for star in fr.star_imports:
            for m, r in self.split_module(star, module_id):
                ids, ext = self.lookup_in_module(m, r + rest, depth + 1)
                if ids or ext:
                    return ids, ext
        return [], False

    def resolve_dotted(self, dotted: str, from_module: str, via: str,
                       depth: int = 0) -> Resolution:
        splits = self.split_module(dotted, from_module)
        if not splits:
            return Resolution(EXTERNAL, via, external_root=dotted.split(".")[0])
        ids: list[str] = []
        has_inherited_ext = False
        for m, rest in splits:
            m_ids, m_ext = self.lookup_in_module(m, rest, depth)
            ids.extend(m_ids)
            has_inherited_ext = has_inherited_ext or m_ext
        if ids:
            return _from_ids(ids, via)
        # `from app.db import session; session.query()`: biến cấp module của module khác.
        for m, rest in splits:
            fr = self.files.get(m)
            if fr is not None and len(rest) >= 2 and (
                rest[0] in fr.assignments.get(m, {}) or rest[0] in fr.annotations.get(m, {})
            ):
                found = self._member(self._name_type(rest[0], fr, m, depth + 1), rest[1:],
                                     "assigned", depth + 1)
                if found is not None:
                    return found
        # `from other import Outer; Outer.inner.run()`: thuộc tính (hoặc class lồng) của một
        # class ở module khác. Lấy tiền tố dài nhất là class rồi đi tiếp như `_member`.
        for m, rest in splits:
            for i in range(len(rest) - 1, 0, -1):
                cid = f"{m}.{'.'.join(rest[:i])}"
                d = self.defs.get(cid)
                if d is not None and d.kind == CLASS:
                    # Như `resolve_chain`: class kế thừa lớp ngoài repo (`Node.id.in_()` của
                    # SQLAlchemy) vẫn là inherited_external, trừ khi thuộc tính là object của
                    # class trong repo.
                    if has_inherited_ext and not self._is_repo_class_attr(cid, rest[i], depth):
                        break
                    found = self._member(("class", cid, via), rest[i:], via, depth + 1)
                    if found is not None:
                        return found
                    break
        if has_inherited_ext:
            return Resolution(EXTERNAL, "inherited_external")
        return Resolution(UNRESOLVED, via, reason=self._missing_reason(splits))

    def _missing_reason(self, splits: list[tuple[str, list[str]]]) -> str:
        """`unknown_attribute` nếu một tiền tố có định nghĩa (ví dụ `Article.objects.create`:
        `Article` là class trong repo nhưng `objects` là thuộc tính, không phải def)."""
        for m, rest in splits:
            for i in range(1, len(rest)):
                if f"{m}.{'.'.join(rest[:i])}" in self.defs:
                    return "unknown_attribute"
        return "no_definition"

    # ----- class -----

    def class_bases(self, class_id: str) -> tuple[list[str], bool]:
        """Trả về (id các lớp cha trong repo, có lớp cha ngoài repo hay không)."""
        d = self.defs[class_id]
        fr = self.files.get(d.module_id)
        internal: list[str] = []
        has_external = False
        for chain in d.bases:
            if fr is None:
                break
            res = self.resolve_chain(chain, fr, d.parent_id, depth=1)
            # Không nhận khớp theo tên toàn repo (`via="name"`): lớp cha không định nghĩa, không
            # import trong file thì nhiều khả năng đến từ thư viện ngoài cùng tên (`Base`,
            # `Config`, `Client`), không phải class trùng tên ở module khác.
            if (res.kind == RESOLVED and res.callee_id and res.via != "name"
                    and self.defs[res.callee_id].kind == CLASS):
                internal.append(res.callee_id)
            elif res.kind == EXTERNAL or chain[0] in BUILTIN_NAMES:
                has_external = has_external or chain[0] != "object"
            else:
                has_external = True  # không biết lớp cha: coi như có thể đến từ ngoài
        return internal, has_external

    def mro(self, class_id: str) -> tuple[list[str], bool]:
        """Thứ tự tìm kiểu DFS (gần đúng với MRO), kèm cờ có lớp cha ngoài repo."""
        if class_id in self._mro_cache:
            return self._mro_cache[class_id]
        self._mro_cache[class_id] = ([class_id], False)  # chặn vòng lặp
        order = [class_id]
        external = False
        bases, ext = self.class_bases(class_id)
        external = external or ext
        for base in bases:
            sub, sub_ext = self.mro(base)
            external = external or sub_ext
            order.extend(c for c in sub if c not in order)
        self._mro_cache[class_id] = (order, external)
        return order, external

    def class_member(self, class_id: str, name: str,
                     skip_self: bool = False) -> tuple[str | None, bool]:
        order, external = self.mro(class_id)
        for cls in order[1:] if skip_self else order:
            member = f"{cls}.{name}"
            if member in self.defs:
                return member, external
        return None, external

    # ----- phạm vi -----

    def _enclosing_scopes(self, scope_id: str, module_id: str) -> list[str]:
        """Các phạm vi nhìn thấy được từ `scope_id` (bỏ qua class bao ngoài, như Python)."""
        scopes: list[str] = []
        current = scope_id
        first = True
        while current != module_id and current in self.defs:
            d = self.defs[current]
            if d.kind != CLASS or first:
                scopes.append(current)
            first = False
            current = d.parent_id
        scopes.append(module_id)
        return scopes

    def _enclosing_method(self, scope_id: str) -> Definition | None:
        current = scope_id
        while current in self.defs:
            d = self.defs[current]
            if d.kind == METHOD:
                return d
            current = d.parent_id
        return None

    def resolve_self_attribute(self, chain: tuple[str, ...], scope_id: str) -> Resolution | None:
        """`self.m` dùng như giá trị (không gọi), nhìn từ phạm vi `scope_id`: method `m` của
        class chứa method đang xét, kể cả kế thừa trong repo. None nếu không phải đúng dạng
        `<tham số đầu>.<tên>` trong một method thường (staticmethod bị loại, như lời gọi)."""
        method = self._enclosing_method(scope_id)
        if (method is None or len(chain) != 2 or method.parent_id is None
                or method.first_param != chain[0] or "staticmethod" in method.decorators):
            return None
        member, _ = self.class_member(method.parent_id, chain[1])
        return Resolution(RESOLVED, "self", member, [member]) if member else None

    @staticmethod
    def _is_local_variable(name: str, scope_id: str, fr: FileResult) -> bool:
        """`name` là tham số hoặc biến cục bộ của đúng phạm vi `scope_id`.

        Không đi lên phạm vi cha: `resolve_chain` đã duyệt từng phạm vi từ trong ra ngoài
        và xét định nghĩa trước biến ở mỗi phạm vi. Nếu đi lên ở đây, tên một hàm lồng
        (cũng là biến cục bộ của hàm cha) bị coi là biến trước khi kịp tìm thấy định nghĩa.
        """
        return name in fr.function_locals.get(scope_id, frozenset())

    def resolve_chain(self, chain: tuple[str, ...], fr: FileResult, scope_id: str,
                      depth: int = 0) -> Resolution:
        """Resolve một tên có chấm (`a.b.c`) nhìn từ phạm vi `scope_id` của file `fr`."""
        root, rest = chain[0], list(chain[1:])
        for scope in self._enclosing_scopes(scope_id, fr.module_id):
            candidate = f"{scope}.{root}"
            if candidate in self.defs:
                if not rest:
                    return Resolution(RESOLVED, "scope", candidate, [candidate])
                if self.defs[candidate].kind == CLASS and depth < _MAX_DEPTH:
                    if len(rest) == 1:
                        member, external = self.class_member(candidate, rest[0])
                        if member:
                            return Resolution(RESOLVED, "scope", member, [member])
                        if external:
                            return Resolution(EXTERNAL, "inherited_external")
                    elif len(rest) > 1:
                        _, external = self.class_member(candidate, rest[0])
                        if external and not self._is_repo_class_attr(candidate, rest[0], depth):
                            return Resolution(EXTERNAL, "inherited_external")
                        # `Outer.inner.run()`: thuộc tính của class có kiểu biết được.
                        found = self._member(("class", candidate, "scope"), rest, "scope",
                                             depth + 1)
                        if found is not None:
                            return found
                return Resolution(UNRESOLVED, "scope", reason="unknown_attribute")
            imported = fr.scoped_imports.get(scope, {}).get(root)
            if imported is not None:
                return self.resolve_dotted(".".join([imported, *rest]), fr.module_id,
                                           "import", depth)
            if scope != fr.module_id and self._is_local_variable(root, scope, fr):
                return Resolution(UNRESOLVED, "local_variable", reason="local_variable")
        if root in fr.imports:
            return self.resolve_dotted(".".join([fr.imports[root], *rest]), fr.module_id,
                                       "import", depth)
        for star in fr.star_imports:
            for m, r in self.split_module(star, fr.module_id):
                # depth + 1: vòng `from a import *` <-> `from b import *` với `X = Y`, `Y = X`.
                ids, ext = self.lookup_in_module(m, r + list(chain), depth + 1)
                if ids:
                    return _from_ids(ids, "star_import")
                if ext:
                    return Resolution(EXTERNAL, "inherited_external")
        if root in BUILTIN_NAMES:
            return Resolution(EXTERNAL, "builtin", external_root="builtins")
        if not rest:
            return self._by_name(root, self.top_level_by_name.get(root, []))
        return Resolution(UNRESOLVED, "name", reason="unknown_receiver")

    def _by_name(self, name: str, ids: list[str], method: bool = False) -> Resolution:
        if ids:
            res = _from_ids(ids, "name")
            res.shadows_builtin = method and name in BUILTIN_METHODS
            return res
        if method and name in BUILTIN_METHODS:
            return Resolution(EXTERNAL, "builtin_method", external_root="builtins")
        return Resolution(UNRESOLVED, "name",
                          reason="unknown_receiver" if method else "no_definition")

    # ----- suy kiểu nhẹ -----

    def _resolve_type_chain(self, chain: tuple[str, ...], fr: FileResult, scope_id: str,
                            depth: int = 0) -> tuple[str, Any] | None:
        """Kiểu từ chuỗi annotation. Union: hai class trong repo trở lên -> ("union", ids);
        đúng một class trong repo -> class đó, kể cả khi union còn kiểu ngoài repo
        (`Foo | Path` coi như Foo, cạnh tạo ra có confidence medium); chỉ có kiểu ngoài ->
        external; không biết -> None."""
        if not chain or depth > _MAX_DEPTH:
            return None
        if chain[0] == "|":
            resolved_classes: list[str] = []
            has_ext = False
            ext_root = ""
            for item in chain[1:]:
                item_chain = tuple(item.split("."))
                res = self._resolve_single_type(item_chain, fr, scope_id, depth + 1)
                if res is not None:
                    if res[0] == "class":
                        if res[1] not in resolved_classes:
                            resolved_classes.append(res[1])
                    elif res[0] == "external":
                        has_ext = True
                        ext_root = res[1]
            if len(resolved_classes) >= 2:
                return "union", resolved_classes
            if len(resolved_classes) == 1:
                return "class", resolved_classes[0]
            if has_ext:
                return "external", ext_root
            return None
        return self._resolve_single_type(chain, fr, scope_id, depth)

    def _resolve_single_type(self, chain: tuple[str, ...], fr: FileResult, scope_id: str,
                             depth: int = 0) -> tuple[str, str] | None:
        if not chain or depth > _MAX_DEPTH:
            return None
        head = chain[0]
        if head in ("int", "float", "str", "bytes", "dict", "list", "set", "frozenset", "tuple",
                    "bool"):
            return "builtin", head
        imported = self._imported_name(head, fr, scope_id)
        if imported is not None:
            target = ".".join([imported, *chain[1:]])
            for m, rest in self.split_module(target, fr.module_id):
                target_fr = self.files.get(m)
                if (target_fr is not None and len(rest) == 1
                        and rest[0] in target_fr.annotations.get(m, {})):
                    alias_chain = target_fr.annotations[m][rest[0]]
                    resolved = self._resolve_type_chain(alias_chain, target_fr, m, depth + 1)
                    if resolved is not None:
                        return resolved
            res = self.resolve_dotted(target, fr.module_id, "import", depth + 1)
        else:
            if head in fr.annotations.get(fr.module_id, {}):
                alias_chain = fr.annotations[fr.module_id][head]
                resolved = self._resolve_type_chain(alias_chain, fr, fr.module_id, depth + 1)
                if resolved is not None:
                    return resolved
            res = self.resolve_chain(chain, fr, scope_id, depth + 1)
        if res.kind == RESOLVED and res.callee_id and self.defs[res.callee_id].kind == CLASS:
            return "class", res.callee_id
        # `Any`, `TypeVar`, `Protocol`... của typing không nói gì về kiểu thật; `object` là
        # builtin. Trả None (không biết) để resolver quay về cách đoán theo tên như khi không
        # có annotation, thay vì khẳng định lời gọi là thư viện ngoài.
        if (res.kind == EXTERNAL and res.via != "builtin"
                and res.external_root not in _UNINFORMATIVE_TYPE_ROOTS):
            return "external", res.external_root or res.via
        # Tên không tìm thấy (TypeVar `T`, class trong repo không resolve được...): không biết.
        return None

    def _imported_name(self, name: str, fr: FileResult, scope_id: str) -> str | None:
        """Đích import của `name` nhìn từ `scope_id`: import trong hàm bao gần nhất
        (`scoped_imports`) trước import cấp file; định nghĩa cục bộ cùng tên che import."""
        for scope in self._enclosing_scopes(scope_id, fr.module_id):
            if scope == fr.module_id:
                break
            if f"{scope}.{name}" in self.defs:
                return None
            imported = fr.scoped_imports.get(scope, {}).get(name)
            if imported is not None:
                return imported
        return fr.imports.get(name)

    def _class_field_type(self, class_id: str, field_name: str,
                          depth: int = 0) -> tuple[str, Any, str] | None:
        if depth > _MAX_DEPTH:
            return None
        order, _ = self.mro(class_id)
        for cls in order:
            cls_def = self.defs.get(cls)
            if cls_def is None:
                continue
            cls_fr = self.files.get(cls_def.module_id)
            if cls_fr is None:
                continue
            annot = cls_fr.annotations.get(cls, {}).get(field_name)
            if annot is not None:
                resolved = self._resolve_type_chain(annot, cls_fr, cls, depth + 1)
                if resolved is not None:
                    return resolved[0], resolved[1], "annotation"
            val = cls_fr.assignments.get(cls, {}).get(field_name)
            if val is not None:
                if val.literal is not None:
                    return "builtin", val.literal, "assigned"
                if val.is_call:
                    rtyp = self._result_type(val.shape, cls_fr, cls, depth + 1)
                    if rtyp is not None:
                        via = rtyp[2] if len(rtyp) >= 3 else "assigned"
                        return rtyp[0], rtyp[1], via
                else:
                    res = self.resolve_chain(val.shape.chain, cls_fr, cls, depth + 1)
                    if (res.kind == RESOLVED and res.callee_id
                            and self.defs[res.callee_id].kind == CLASS):
                        return "class", res.callee_id, "assigned"
                    if res.kind == EXTERNAL and res.via != "builtin":
                        return "external", res.external_root or res.via, "assigned"
        return None

    def _result_type(self, shape: CallShape, fr: FileResult, scope_id: str,
                     depth: int) -> tuple[str, Any, str] | None:
        """Kiểu của giá trị trả về khi gọi `shape`: ("class", id, via) nếu là constructor của
        class trong repo hoặc hàm có return_type, ("external", gốc, via) nếu gọi thư viện ngoài,
        None nếu không biết."""
        if depth > _MAX_DEPTH:
            return None
        res = self._resolve_shape(shape, fr, scope_id, depth + 1)
        if res.kind == RESOLVED and res.callee_id:
            d = self.defs.get(res.callee_id)
            if d is not None:
                if d.kind == CLASS:
                    return "class", res.callee_id, "assigned"
                if d.return_type is not None:
                    callee_fr = self.files.get(d.module_id)
                    if callee_fr is not None:
                        ret = self._resolve_type_chain(d.return_type, callee_fr, d.id, depth + 1)
                        if ret is not None:
                            return ret[0], ret[1], "annotation"
        if res.kind == EXTERNAL and res.via not in ("builtin", "builtin_method"):
            return "external", res.external_root or res.via, "assigned"
        return None

    def _name_type(self, name: str, fr: FileResult, scope_id: str,
                   depth: int) -> tuple[str, Any, str] | None:
        """Kiểu của biến `name`: ("class", id, via) với object của class trong repo,
        ("external", gốc, via) với object của thư viện ngoài, ("builtin", "dict", via) với literal,
        ("union", [ids], via) với union; None nếu không biết."""
        if depth > _MAX_DEPTH:
            return None
        for scope in self._enclosing_scopes(scope_id, fr.module_id):
            # 1. Phép gán cụ thể luôn ưu tiên hơn (Assignment Override Rule)
            value = fr.assignments.get(scope, {}).get(name)
            if value is not None:
                if value.literal is not None:
                    return "builtin", value.literal, "assigned"
                if value.is_call:
                    rtyp = self._result_type(value.shape, fr, scope, depth + 1)
                    if rtyp is not None:
                        via = rtyp[2] if len(rtyp) >= 3 else "assigned"
                        return rtyp[0], rtyp[1], via
                else:
                    res = self.resolve_chain(value.shape.chain, fr, scope, depth + 1)
                    if (res.kind == RESOLVED and res.callee_id
                            and self.defs[res.callee_id].kind == CLASS):
                        return "class", res.callee_id, "assigned"
                    if res.kind == EXTERNAL and res.via != "builtin":
                        return "external", res.external_root or res.via, "assigned"

            # 2. Type annotation, kể cả khi vế phải không suy được kiểu
            # (`repo: Repo = get_repo()` với `get_repo` không biết).
            annot = fr.annotations.get(scope, {}).get(name)
            if annot is not None:
                resolved = self._resolve_type_chain(annot, fr, scope, depth + 1)
                if resolved is not None:
                    return resolved[0], resolved[1], "annotation"
            if value is not None:
                return None  # có phép gán trong phạm vi này: không tìm ra phạm vi ngoài

            # 3. Biến cục bộ / tham số không có kiểu che tên ở ngoài
            if self._is_local_variable(name, scope, fr):
                return None
        return None

    def _external_factory_root(self, name: str, fr: FileResult, scope_id: str,
                               depth: int) -> str | None:
        """Gốc thư viện nếu `name` được gán trực tiếp từ lời gọi một hàm/class import từ
        thư viện ngoài (`SessionLocal = sessionmaker(...)`), None nếu không.

        Chỉ nhận lời gọi resolve qua import. Giá trị lấy ra từ một object ngoài (`cb =
        ctx_var.get()`) có thể là hàm của repo được cất vào đó, nên gọi nó là lời gọi động,
        không phải gọi thư viện; giữ nguyên như trước.
        """
        if depth > _MAX_DEPTH:
            return None
        for scope in self._enclosing_scopes(scope_id, fr.module_id):
            value = fr.assignments.get(scope, {}).get(name)
            if value is None:
                if self._is_local_variable(name, scope, fr):
                    return None  # tham số hay biến cục bộ cùng tên che biến ở ngoài
                continue
            if not value.is_call:
                return None
            res = self._resolve_shape(value.shape, fr, scope, depth + 1)
            return res.external_root if res.kind == EXTERNAL and res.via == "import" else None
        return None

    def _member(self, typ: tuple[str, ...] | None, attrs: list[str] | tuple[str, ...],
                via: str, depth: int = 0) -> Resolution | None:
        # `depth` đi tiếp qua `_class_field_type`: field gán từ chuỗi gọi trả về chính class
        # (`class A: b = a.b.make()`) tạo vòng `_member` -> `_resolve_shape` -> `_member`.
        if typ is None or not attrs or depth > _MAX_DEPTH:
            return None
        if len(typ) >= 3 and typ[2] == "annotation":
            via = "annotation"
        kind, ref = typ[0], typ[1]
        if kind == "union":
            # `x: A | B`: method cùng tên của từng class là ứng viên (một ứng viên thì là
            # resolved). Thuộc tính lồng của union (`x.field.m()`): không biết kiểu.
            if len(attrs) != 1:
                return None
            candidates = sorted({m for cid in ref if (m := self.class_member(cid, attrs[0])[0])})
            return _from_ids(candidates, via) if candidates else None
        if kind == "external":
            return Resolution(EXTERNAL, via, external_root=ref)
        if kind == "builtin":
            # `d = {}; d.update(...)`: method của dict/list/str, không phải method trong repo.
            # via builtin_method để `_result_type` không suy tiếp: `d.get(k)` có thể trả về
            # object của repo đã cất trong container.
            return Resolution(EXTERNAL, "builtin_method", external_root="builtins")
        if kind == "class":
            if len(attrs) == 1:
                member, external = self.class_member(ref, attrs[0])
                if member:
                    return Resolution(RESOLVED, via, member, [member])
                if external:
                    return Resolution(EXTERNAL, "inherited_external")
                return None
            # Thuộc tính lồng: len(attrs) > 1 (ví dụ scope.session.execute, pf.path.read_bytes)
            nested = f"{ref}.{attrs[0]}"
            if nested in self.defs and self.defs[nested].kind == CLASS:
                # `Outer.Inner.run()`, `self.Inner.run()`: class lồng, không phải field.
                return self._member(("class", nested), attrs[1:], via, depth + 1)
            field_typ = self._class_field_type(ref, attrs[0], depth + 1)
            if field_typ is not None:
                field_via = field_typ[2] if len(field_typ) >= 3 else via
                return self._member(field_typ, attrs[1:], field_via, depth + 1)
            member, external = self.class_member(ref, attrs[0])
            if external:
                return Resolution(EXTERNAL, "inherited_external")
            return None
        return None

    # ----- lời gọi -----

    def _methods(self, name: str) -> Resolution:
        return self._by_name(name, self.methods_by_name.get(name, []), method=True)

    def _resolve_shape(self, shape: CallShape, fr: FileResult, scope_id: str,
                       depth: int = 0) -> Resolution:
        if shape.kind == CALL_DYNAMIC or not shape.chain:
            return Resolution(UNRESOLVED, "dynamic", reason="dynamic_callee")
        chain = shape.chain
        method_name = chain[-1]

        if shape.kind == CALL_SUPER:
            method = self._enclosing_method(scope_id)
            if method is not None and len(chain) == 1:
                member, external = self.class_member(method.parent_id, method_name,
                                                     skip_self=True)
                if member:
                    return Resolution(RESOLVED, "super", member, [member])
                if external:
                    return Resolution(EXTERNAL, "inherited_external")
            return self._methods(method_name)

        if shape.kind == CALL_EXPR:
            if shape.receiver is not None:
                typ = self._result_type(shape.receiver, fr, scope_id, depth)
                found = self._member(typ, chain, "receiver", depth)
                if found is not None:
                    return found
            return self._methods(method_name)

        if shape.kind == CALL_ATTR:
            method = self._enclosing_method(scope_id)
            # @staticmethod: tham số đầu là dữ liệu bình thường, không phải self.
            if (method is not None and method.first_param == chain[0]
                    and "staticmethod" not in method.decorators):
                if len(chain) == 2:
                    member, external = self.class_member(method.parent_id, method_name)
                    if member:
                        return Resolution(RESOLVED, "self", member, [member])
                    if external:
                        return Resolution(EXTERNAL, "inherited_external")
                elif len(chain) > 2:
                    found = self._member(("class", method.parent_id, "self"), chain[1:], "self",
                                         depth)
                    if found is not None:
                        return found
                return self._methods(method_name)

        res = self.resolve_chain(chain, fr, scope_id, depth)
        if shape.kind == CALL_ATTR and res.kind == UNRESOLVED and res.reason in (
                "unknown_receiver", "local_variable"):
            found = self._member(self._name_type(chain[0], fr, scope_id, depth), chain[1:],
                                 "assigned", depth)
            if found is not None:
                return found
            # Không biết kiểu của gốc: đoán theo tên method.
            return self._methods(method_name)
        if shape.kind == CALL_NAME and res.kind == UNRESOLVED and res.reason in (
                "no_definition", "local_variable"):
            # `SessionLocal = sessionmaker(...)` rồi `SessionLocal()`: gọi object do thư viện
            # ngoài tạo ra thì kết quả cũng thuộc thư viện đó. Nhờ vậy `db = SessionLocal();
            # db.close()` là external, không bị đoán theo tên method `close` trong repo.
            root = self._external_factory_root(chain[0], fr, scope_id, depth + 1)
            if root is not None:
                return Resolution(EXTERNAL, "assigned", external_root=root)
        return res

    def resolve_call(self, call: Call, fr: FileResult) -> Resolution:
        return self._resolve_shape(CallShape(call.kind, call.chain, call.receiver), fr,
                                   call.caller_id)


def resolve_all(
        files: list[FileResult],
) -> tuple[RepoIndex, list[tuple[FileResult, Call, Resolution]]]:
    index = RepoIndex(files)
    out: list[tuple[FileResult, Call, Resolution]] = []
    for fr in files:
        for call in fr.calls:
            out.append((fr, call, index.resolve_call(call, fr)))
    return index, out
