"""Phần nền tảng .NET của resolver dùng chung (`java_resolver.Platform`) cho C#.

Kiểu từ khoá đã được extractor chuẩn hoá (`string` -> `String`, `object` -> `Object`,
`bool` -> `boolean`), nên `String`/`Object` là kiểu dùng không cần `using`. Mọi kiểu khác của BCL
đi qua `using System...` (implicit usings hoặc viết trong file) và là external.

`returns` (kiểu trả về của method BCL hay gặp, để chuỗi gọi đi tiếp được) để trống ở giai đoạn 1;
giai đoạn 2 bổ sung khi có số đo trên tập tinh chỉnh.
"""

from __future__ import annotations

from .java_resolver import Platform

CSHARP_PRIMITIVES = frozenset({
    "int", "long", "short", "byte", "char", "boolean", "float", "double", "void", "decimal",
    "uint", "ulong", "ushort", "sbyte", "nint", "nuint",
})
# Method của System.Object: mọi type đều có.
CSHARP_OBJECT_METHODS = frozenset({"ToString", "Equals", "GetHashCode", "GetType",
                                   "MemberwiseClone", "ReferenceEquals", "Finalize"})
# Method của System.Enum mà mọi enum đều có.
CSHARP_ENUM_METHODS = frozenset({"HasFlag", "CompareTo", "GetTypeCode", "ToString", "Equals",
                                 "GetHashCode"})

CSHARP_PLATFORM = Platform(
    implicit_types=frozenset({"String", "Object"}), implicit_prefix="System",
    primitives=CSHARP_PRIMITIVES, lowercase_packages=False, object_fqn="System.Object",
    object_methods=CSHARP_OBJECT_METHODS, enum_fqn="System.Enum",
    enum_methods=CSHARP_ENUM_METHODS, record_fqn=None, returns={},
    returns_first_arg=frozenset(), spring_data=False, lombok=False,
    nested_namespaces=True, namespace_roots=frozenset({"System", "Microsoft", "Windows"}))

__all__ = ["CSHARP_PLATFORM"]
