"""Project C# (`.csproj`): file `.cs` thuộc project nào, và `using` có hiệu lực cho cả project
(implicit usings của SDK, `<Using Include="..." />`, `global using` trong file).

Không chạy MSBuild. `Directory.Build.props` gần nhất phía trên project được đọc như MSBuild
nạp nó (thiết lập trong `.csproj` thắng), nhưng không theo `<Import>` lồng nhau; không đọc
`.targets`, điều kiện `Condition=`, và không đọc file `obj/*.GlobalUsings.g.cs` (file sinh
ra). Danh sách implicit usings theo SDK lấy từ tài liệu .NET 6+ và ghi tay ở đây.
"""

from __future__ import annotations

import posixpath
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

# Implicit usings (`<ImplicitUsings>enable</ImplicitUsings>`) theo SDK.
_BASE_USINGS = ("System", "System.Collections.Generic", "System.IO", "System.Linq",
                "System.Net.Http", "System.Threading", "System.Threading.Tasks")
_HOSTING_USINGS = ("Microsoft.Extensions.Configuration",
                   "Microsoft.Extensions.DependencyInjection", "Microsoft.Extensions.Hosting",
                   "Microsoft.Extensions.Logging")
IMPLICIT_USINGS: dict[str, tuple[str, ...]] = {
    "Microsoft.NET.Sdk": _BASE_USINGS,
    "Microsoft.NET.Sdk.Web": _BASE_USINGS + (
        "System.Net.Http.Json", "Microsoft.AspNetCore.Builder", "Microsoft.AspNetCore.Hosting",
        "Microsoft.AspNetCore.Http", "Microsoft.AspNetCore.Routing") + _HOSTING_USINGS,
    "Microsoft.NET.Sdk.Worker": _BASE_USINGS + _HOSTING_USINGS,
    "Microsoft.NET.Sdk.Razor": _BASE_USINGS,
    "Microsoft.NET.Sdk.BlazorWebAssembly": _BASE_USINGS + (
        "System.Net.Http.Json", "Microsoft.AspNetCore.Components.WebAssembly.Hosting",
        "Microsoft.Extensions.Configuration", "Microsoft.Extensions.DependencyInjection",
        "Microsoft.Extensions.Logging"),
}
# Gói test: project tham chiếu một trong các gói này là project test.
_TEST_PACKAGES = ("xunit", "nunit", "mstest.testframework", "microsoft.net.test.sdk")
_MAX_CSPROJ_BYTES = 1_000_000


@dataclass(slots=True)
class CsProject:
    path: str  # đường dẫn tương đối của file .csproj
    directory: str  # thư mục chứa ("" là gốc repo)
    sdk: str = ""
    implicit_usings: bool | None = None  # None: không khai báo trong file này
    usings: list[str] = field(default_factory=list)  # `<Using Include="X" />`
    static_usings: list[str] = field(default_factory=list)
    aliases: dict[str, str] = field(default_factory=dict)
    removed: set[str] = field(default_factory=set)  # `<Using Remove="X" />`
    is_test: bool = False

    def global_usings(self) -> list[str]:
        """Namespace `using` cho mọi file của project (chưa gồm `global using` trong file)."""
        out: list[str] = []
        if self.implicit_usings:
            out = list(IMPLICIT_USINGS.get(self.sdk, _BASE_USINGS))
        out += [u for u in self.usings if u not in out]
        return [u for u in out if u not in self.removed]


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]  # bỏ namespace XML nếu có


def parse_csproj(rel_path: str, data: bytes) -> CsProject:
    """Đọc các thông tin cần từ một `.csproj`. File hỏng hoặc quá lớn: project rỗng."""
    project = CsProject(path=rel_path, directory=posixpath.dirname(rel_path))
    if len(data) > _MAX_CSPROJ_BYTES or b"<!ENTITY" in data or b"<!DOCTYPE" in data:
        return project  # không đọc entity/DTD (tránh XML bomb)
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return project
    project.sdk = (root.get("Sdk") or "").split("/", 1)[0].strip()
    for el in root.iter():
        tag = _local(el.tag)
        if tag == "Sdk" and not project.sdk:
            project.sdk = (el.get("Name") or "").strip()
        elif tag == "ImplicitUsings":
            project.implicit_usings = (el.text or "").strip().lower() in ("enable", "true")
        elif tag == "Using":
            include, remove = el.get("Include"), el.get("Remove")
            if remove:
                project.removed.add(remove.strip())
            elif include:
                name = include.strip()
                alias = el.get("Alias")
                if alias:
                    project.aliases[alias.strip()] = name
                elif (el.get("Static") or "").strip().lower() == "true":
                    project.static_usings.append(name)
                else:
                    project.usings.append(name)
        elif tag == "PackageReference":
            pkg = (el.get("Include") or "").strip().lower()
            if pkg.startswith(_TEST_PACKAGES):
                project.is_test = True
    return project


def is_build_props(rel_path: str) -> bool:
    return rel_path.rsplit("/", 1)[-1] == "Directory.Build.props"


def _nearest(directory: str, by_dir: dict[str, CsProject]) -> CsProject | None:
    d = directory
    while True:
        found = by_dir.get(d)
        if found is not None:
            return found
        if not d:
            return None
        d = posixpath.dirname(d)


def _inherit(project: CsProject, props: CsProject) -> None:
    """Áp `Directory.Build.props` vào project: giá trị project tự khai báo được giữ."""
    if project.implicit_usings is None:
        project.implicit_usings = props.implicit_usings
    project.usings = props.usings + [u for u in project.usings if u not in props.usings]
    project.static_usings = props.static_usings + [
        u for u in project.static_usings if u not in props.static_usings]
    project.aliases = {**props.aliases, **project.aliases}
    project.removed = props.removed | project.removed
    project.is_test = project.is_test or props.is_test


class ProjectMap:
    """File `.cs` -> project gần nhất (thư mục cha gần nhất có `.csproj`). `configs` có thể
    gồm cả `Directory.Build.props`."""

    def __init__(self, configs: list[CsProject]) -> None:
        props = {p.directory: p for p in configs if is_build_props(p.path)}
        projects = [p for p in configs if not is_build_props(p.path)]
        self.by_dir: dict[str, CsProject] = {}
        for p in sorted(projects, key=lambda p: p.path):
            if p.directory in self.by_dir:
                continue  # nhiều .csproj cùng thư mục: lấy đầu
            nearest = _nearest(p.directory, props)
            if nearest is not None:
                _inherit(p, nearest)
            self.by_dir[p.directory] = p

    def project_of(self, rel_path: str) -> CsProject | None:
        d = posixpath.dirname(rel_path)
        while True:
            p = self.by_dir.get(d)
            if p is not None:
                return p
            if not d:
                return None
            d = posixpath.dirname(d)


__all__ = ["IMPLICIT_USINGS", "CsProject", "ProjectMap", "is_build_props", "parse_csproj"]
