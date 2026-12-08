"""Kiểu trả về của vài hàm generic trong thư viện chuẩn Go, để không đứt chuỗi suy kiểu.

Hàm thư viện thường trả kiểu của thư viện, nên kết quả của chúng được coi là kiểu ngoài repo
(`external_chain`). Hàm generic thì khác: `slices.Clone(users)` trả về đúng kiểu của đối số,
`sync.OnceValue(func() *Engine {...})` trả về hàm có cùng kết quả. Bảng này chỉ giữ các hàm
mà kiểu trả về suy được từ đối số đầu tiên; danh sách do dự án này tự chọn.
"""

from __future__ import annotations

SAME_AS_ARG = "same"  # kết quả cùng kiểu với đối số đầu
ELEM_OF_ARG = "elem"  # kết quả là phần tử của slice ở đối số đầu
FUNC_OF_ARG = "func"  # kết quả là hàm có cùng kết quả với hàm ở đối số đầu

GENERIC_RESULTS: dict[tuple[str, str], str] = {
    **{("slices", n): SAME_AS_ARG for n in (
        "Clone", "Clip", "Compact", "CompactFunc", "Concat", "Delete", "DeleteFunc", "Grow",
        "Insert", "Repeat", "Replace", "Sorted", "SortedFunc")},
    **{("slices", n): ELEM_OF_ARG for n in ("Max", "MaxFunc", "Min", "MinFunc")},
    ("maps", "Clone"): SAME_AS_ARG,
    ("cmp", "Or"): SAME_AS_ARG,
    ("sync", "OnceValue"): FUNC_OF_ARG,
    ("sync", "OnceValues"): FUNC_OF_ARG,
}


def generic_result(import_path: str, name: str) -> str | None:
    """Cách suy kiểu trả về của `import_path.name`, None nếu không có trong bảng."""
    return GENERIC_RESULTS.get((import_path, name))
