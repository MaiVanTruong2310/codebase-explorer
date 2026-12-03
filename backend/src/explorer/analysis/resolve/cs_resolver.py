"""Resolver C#: resolver dùng chung với Java (`JavaResolver` với `CSHARP_PLATFORM`) cộng
extension method (quyết định C8).

Extension method `static R M(this T x, ...)` trong một static class được gọi như method của T:
`x.M(...)`. Khi lời gọi `x.M()` không tìm ra method của kiểu receiver (kiểu ngoài repo, kiểu
trong repo không có M, hoặc không biết kiểu), tìm extension method tên M:
- chỉ lấy extension mà namespace của nó nhìn thấy được từ file gọi (cùng namespace, namespace
  cha, hoặc có `using`), và đủ số đối số (cộng tham số `this`);
- biết kiểu receiver: kiểu của tham số `this` phải khớp (cùng tên, là tổ tiên trong repo, hoặc
  là type parameter). `via = "extension"`, mức medium;
- không biết kiểu receiver, hoặc receiver ngoài repo mà tham số `this` là interface ngoài repo
  (không kiểm được kiểu đó có cài interface không): chỉ là đoán theo tên, cạnh mức low
  (`shadows_builtin`), như lời gọi đoán theo tên trùng method builtin của Python.
Extension của BCL và NuGet (LINQ, `AddScoped`...) không có trong repo nên vẫn là external.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..parsing.java.model import CALL, NAME, TYPED, Expr, JavaFile, JavaMethod
from .call_resolver import AMBIGUOUS, RESOLVED, Resolution
from .java_resolver import (
    JavaIndex,
    JavaResolver,
    MethodInfo,
    TypeInfo,
    TypeRef,
    _arity_ok,
    _compatible,
)

EXTENSION = "extension"
_INTERFACE_NAME = re.compile(r"^I[A-Z]")


@dataclass(frozen=True, slots=True)
class ExtensionMethod:
    method: MethodInfo
    this_type: str  # kiểu tham số `this` đã bỏ generic (`IServiceCollection`, `T`)
    namespace: str  # namespace của static class chứa nó


def extension_index(units: list[JavaFile], extensions: dict[tuple[str, str], str],
                    method_by_id: dict[str, MethodInfo]) -> dict[str, list[ExtensionMethod]]:
    """Tên method -> các extension method cùng tên. `extensions`: (file, qualname) -> kiểu
    tham số `this`."""
    out: dict[str, list[ExtensionMethod]] = {}
    for unit in units:
        for m in unit.methods:
            this_type = extensions.get((unit.rel_path, m.qualname))
            if this_type is None:
                continue
            mi = method_by_id.get(f"{unit.rel_path}::{m.qualname}")
            if mi is not None:
                out.setdefault(m.name, []).append(ExtensionMethod(mi, this_type, unit.package))
    return out


def _visible(namespace: str, file: JavaFile) -> bool:
    if not namespace or namespace == file.package or namespace in file.star_imports:
        return True
    return file.package.startswith(namespace + ".")


class CsResolver(JavaResolver):
    def __init__(self, index: JavaIndex, units: list[JavaFile],
                 extensions: dict[tuple[str, str], str]) -> None:
        super().__init__(index)
        self.extensions = extension_index(units, extensions, self.method_by_id)
        # file -> qualname của property có thân (đặt bởi `languages/csharp.py`).
        self.properties: dict[str, set[str]] = {}

    def _method_call(self, name: str, receiver: Expr | None, argc: int, file: JavaFile,
                     owner: TypeInfo, method: JavaMethod | None) -> Resolution:
        res = super()._method_call(name, receiver, argc, file, owner, method)
        if receiver is None or res.kind in (RESOLVED, AMBIGUOUS) or name not in self.extensions:
            return res
        found = self._extension(name, receiver, argc, file, owner, method)
        return found if found is not None else res

    def _extension(self, name: str, receiver: Expr, argc: int, file: JavaFile,
                   owner: TypeInfo, method: JavaMethod | None) -> Resolution | None:
        fit = [e for e in self.extensions[name]
               if _visible(e.namespace, file) and _arity_ok(e.method.method, argc + 1)]
        if fit:
            # Đối số đã biết kiểu phải khớp tham số sau `this`: `builder.MapPut(pattern, h)`
            # với `string pattern` không phải extension `MapPut(this B, Delegate, string)`.
            arg_types = self._arg_types() or []
            fit = [e for e in fit if all(
                _compatible(e.method.method.params[min(i + 1, len(e.method.method.params) - 1)],
                            a, e.method.method.type_params,
                            {t.type.name for t in self.index.ancestors(a.info)}
                            if a is not None and a.info is not None else set())
                for i, a in enumerate(arg_types))]
        if not fit:
            return None
        saved, self._args = self._args, None  # type_of bên dưới không dùng đối số của lời gọi
        try:
            rtype = self.type_of(receiver, file, owner, method)
            primitive = self._primitive_receiver(receiver, owner, method)
        finally:
            self._args = saved
        guess = True
        if primitive is not None:
            # Tham số `this` chỉ nhận chuyển đổi đồng nhất, tham chiếu hoặc boxing, không nhận
            # chuyển đổi số ngầm: `5.Bytes()` chỉ là `Bytes(this int)`.
            fit = [e for e in fit if e.this_type == primitive or e.this_type == "Object"
                   or e.this_type in e.method.method.type_params]
            guess = False
        elif isinstance(rtype, TypeRef):
            sure = [e for e in fit if self._matches(e, rtype)]
            if sure:
                fit, guess = sure, False
                # `Dump(this Order)` cụ thể hơn `Dump<T>(this T)`.
                exact = [e for e in fit if e.this_type not in e.method.method.type_params]
                if exact and len(exact) < len(fit):
                    fit = exact
            else:
                # Receiver đã biết kiểu: chỉ còn đoán được khi tham số `this` là interface ngoài
                # repo (kiểu receiver có thể cài nó).
                fit = [e for e in fit if self._maybe(e, rtype)]
        if len(fit) > 1:
            # Overload có kiểu tham số (sau `this`) trùng khít kiểu đối số là cụ thể nhất.
            arg_types = self._arg_types() or []
            exact = [e for e in fit if len(e.method.method.params) == len(arg_types) + 1
                     and all(a is not None and a.simple == p.removesuffix("...")
                             for p, a in zip(e.method.method.params[1:], arg_types,
                                             strict=True))]
            fit = exact if len(exact) == 1 else fit
        if not fit:
            return None
        ids = sorted({e.method.node_id for e in fit})
        if len(ids) == 1:
            return Resolution(RESOLVED, EXTENSION, ids[0], ids, shadows_builtin=guess)
        return Resolution(AMBIGUOUS, EXTENSION, None, ids)

    def type_of(self, expr: Expr, file: JavaFile, owner: TypeInfo,
                method: JavaMethod | None) -> TypeRef | Resolution | None:
        """Như resolver chung, cộng: `x.ToString()` (method của System.Object, kể cả trên kiểu
        nguyên thủy) luôn trả về string."""
        if expr.kind == CALL and expr.name == "ToString" and expr.target is not None:
            return TypeRef("System.String", False, "annotation")
        return super().type_of(expr, file, owner, method)

    def _primitive_receiver(self, receiver: Expr, owner: TypeInfo,
                            method: JavaMethod | None) -> str | None:
        """Kiểu nguyên thủy của receiver (`5`, `int n`, field `long size`), vì resolver coi kiểu
        nguyên thủy là "không có method" và trả None."""
        primitives = self.index.platform.primitives
        if receiver.kind == TYPED:
            return receiver.name if receiver.name in primitives else None
        if receiver.kind != NAME:
            return None
        local = self._locals(owner, method).get(receiver.name)
        if local is not None:
            return local.type if local.type in primitives else None
        for a in self.index.ancestors(owner):
            if receiver.name in a.type.fields:
                ftype = a.type.fields[receiver.name]
                return ftype if ftype in primitives else None
        return None

    def _matches(self, e: ExtensionMethod, rtype: TypeRef) -> bool:
        p = e.this_type
        if p in e.method.method.type_params or p == "Object":
            return True
        simple = rtype.fqn.rsplit(".", 1)[-1]
        if p == simple or p == rtype.fqn:
            return True
        info = self.index.types.get(rtype.fqn) if rtype.in_repo else None
        if info is not None and info.type.kind == "enum" and p == "Enum":
            return True
        return info is not None and any(a.type.name == p for a in self.index.ancestors(info))

    def _maybe(self, e: ExtensionMethod, rtype: TypeRef) -> bool:
        """Tham số `this` là interface ngoài repo: receiver (ngoài repo, hoặc trong repo có tổ
        tiên ngoài repo) có thể cài nó."""
        p = e.this_type
        if not _INTERFACE_NAME.match(p):
            return False
        # `p` là tên như viết trong file khai báo extension: resolve theo file đó (index khoá
        # theo tên đầy đủ). Interface trong repo thì kiểm được, không phải đoán.
        owner = e.method.owner
        with self.index.near(owner.file):
            ref = self.index.resolve_type(p, owner.file, owner)
        if ref is not None and ref.in_repo:
            return False
        if not rtype.in_repo:
            return True
        info = self.index.types.get(rtype.fqn)
        return info is not None and self.index.external_ancestor(info) is not None


__all__ = ["EXTENSION", "CsResolver", "ExtensionMethod"]
