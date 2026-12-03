"""Kiểm toán C# lần 1 (sau 7eaca1c). Mỗi test là một ca tái hiện nhỏ; trước khi sửa, cạnh hoặc
node được kiểm tra bị thiếu, sai hoặc trùng ID."""

from pathlib import Path

from explorer.analysis import CALLS, INHERITS, OVERRIDES, analyze
from explorer.analysis.entry_points import CSHARP_MAIN, entry_decorator_for
from explorer.analysis.languages.csharp import CSharpLanguage
from explorer.analysis.parsing.csharp import extract_source, first_branch
from explorer.analysis.resolve.cs_library import CSHARP_PLATFORM
from explorer.analysis.resolve.cs_projects import ProjectMap, parse_csproj
from explorer.analysis.resolve.java_resolver import JavaIndex


def _write(root: Path, files: dict[str, str]) -> Path:
    for rel, src in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(src, encoding="utf-8")
    return root


def _edges(root: Path, kind: str) -> set[tuple[str, str]]:
    return {(e.source, e.target) for e in analyze(root).edges if e.kind == kind}


def _ids(root: Path) -> set[str]:
    return {n.id for n in analyze(root).nodes}


# --- Critical -----------------------------------------------------------------------------


def test_preprocessed_file_keeps_names(tmp_path: Path) -> None:
    root = _write(tmp_path, {"A.cs": (
        "namespace N;\nclass A {\n  void M() { F(\n#if NET\n   1,\n#else\n   2,\n#endif\n"
        "   3); }\n  void Later() { Helper(); }\n  void Helper() { }\n"
        "  void F(int a, int b) { }\n}\n")})
    ids = _ids(root)
    assert {"A.cs::A.Later()", "A.cs::A.Helper()", "A.cs::A.M()"} <= ids
    assert ("A.cs::A.Later()", "A.cs::A.Helper()") in _edges(root, CALLS)


def test_first_branch_keeps_offsets_and_ignores_strings() -> None:
    src = b'var s = @"\n#if X\n";\nF(\n#if Y\n a,\n#else\n b,\n#endif\n c);\n'
    out = first_branch(src)
    assert len(out) == len(src)
    assert b"#if X" in out  # trong chuỗi verbatim: không phải chỉ thị
    assert b" b," not in out and b" a," in out


# --- High ---------------------------------------------------------------------------------


def test_full_names_and_relative_child_namespace(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "Sub/Service.cs": "namespace MyApp.Sub;\n"
                          "public class Service { public static void Run() { } }\n",
        "X.cs": "namespace MyApp;\nclass X { void M() { Sub.Service.Run(); } }\n"})
    assert ("X.cs::X.M()", "Sub/Service.cs::Service.Run()") in _edges(root, CALLS)
    cs = extract_source("using System;\nnamespace A;\nclass C {}\n")
    unit = next(u for u in cs.units if u.types)
    index = JavaIndex([unit], CSHARP_PLATFORM)
    ref = index.resolve_type("System.IO.File", unit, None)
    assert ref is not None and ref.fqn == "System.IO.File"


def test_partial_fields_and_bases_resolve_in_declaring_file(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "Base/BaseEntity.cs": "namespace MyApp.Base;\n"
                              "public class BaseEntity { public void Save() { } }\n",
        "Base/IFoo.cs": "namespace MyApp.Base;\npublic interface IFoo { }\n",
        "Data/Repo.cs": "namespace MyApp.Data;\npublic class Repo { public void Delete() { } }\n",
        "Orders/Order.cs": ("using MyApp.Base;\nusing MyApp.Data;\nnamespace MyApp.Orders;\n"
                            "public partial class Order : IFoo {\n  Repo _repo;\n}\n"),
        "Orders/Order.Extra.cs": ("using MyApp.Base;\nnamespace MyApp.Orders;\n"
                                  "public partial class Order : BaseEntity {\n"
                                  "  void B() { _repo.Delete(); base.Save(); }\n}\n")})
    calls = _edges(root, CALLS)
    b = "Orders/Order.Extra.cs::Order.B()"
    assert (b, "Data/Repo.cs::Repo.Delete()") in calls
    assert (b, "Base/BaseEntity.cs::BaseEntity.Save()") in calls  # lớp cha đứng đầu


def test_extension_on_repo_interface_not_guessed_for_external_receiver(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "Ext.cs": ("namespace App;\npublic interface IOrder { }\npublic static class Ext {\n"
                   "  public static void Ship(this IOrder o) { }\n}\n"),
        "C.cs": "using System.Net.Http;\nnamespace App;\n"
                "class C { void M(HttpClient h) { h.Ship(); } }\n"})
    assert not any(t.endswith("Ship(IOrder)") for _, t in _edges(root, CALLS))


def test_distinct_ids_for_colliding_members(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "R.cs": "namespace App;\npublic class Result { }\npublic class Result<T> : Result { }\n",
        "L.cs": ("using System.Collections;\nnamespace App;\npublic class MyList : IEnumerable {\n"
                 "  public IEnumerator GetEnumerator() => null;\n"
                 "  IEnumerator IEnumerable.GetEnumerator() => null;\n}\n"),
        "U.cs": "namespace V1 { class User { } }\nnamespace V2 { class User { } }\n",
        "M.cs": ("class M {\n  T Resolve<T>() => default;\n  object Resolve() => null;\n"
                 "  public static explicit operator decimal(M m) => 0;\n"
                 "  public static explicit operator double(M m) => 0;\n"
                 "  void F(bool b) { if (b) { void G() { } G(); } else { void G() { } G(); } }\n}\n"
                 "")})
    g = analyze(root)
    ids = {n.id for n in g.nodes}
    assert {"R.cs::Result", "R.cs::Result`1", "L.cs::MyList.GetEnumerator()",
            "L.cs::MyList.IEnumerable.GetEnumerator()", "U.cs::User", "U.cs::V2.User",
            "M.cs::M.Resolve<T>()", "M.cs::M.Resolve()",
            "M.cs::M.explicit operator decimal(M)", "M.cs::M.explicit operator double(M)",
            "M.cs::M.F(bool).G()", "M.cs::M.F(bool).G()#2"} <= ids
    inherits = {(e.source, e.target) for e in g.edges if e.kind == INHERITS}
    assert ("R.cs::Result`1", "R.cs::Result") in inherits
    assert next(n for n in g.nodes if n.id == "R.cs::Result`1").name == "Result"


def test_comment_before_initializer(tmp_path: Path) -> None:
    root = _write(tmp_path, {"A.cs": (
        "class Item { public void Save() { } }\nclass Repo { public Item Find(int i) => null; }\n"
        "class S {\n  private Repo _r = /* di */ new();\n"
        "  void M() { var item /* first */ = _r.Find(1); item.Save(); }\n}\n")})
    calls = _edges(root, CALLS)
    assert ("A.cs::S.M()", "A.cs::Item.Save()") in calls
    assert ("A.cs::S", "A.cs::Repo") in calls


def test_preprocessor_in_top_level_and_usings(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "Models/U.cs": "namespace MyApp.Models;\npublic class U { public static void Make() { } }\n"
                       "",
        "S.cs": ("#region Usings\nusing MyApp.Models;\n#endregion\nnamespace MyApp.Services {\n"
                 "  class S { void M() { U.Make(); } }\n}\n"),
        "Program.cs": ("var app = Build();\n#if DEBUG\napp.Use();\n#endif\napp.Run();\n"
                       "static App Build() => new App();\n"
                       "class App { public void Use() { } public void Run() { } }\n")})
    g = analyze(root)
    calls = {(e.source, e.target) for e in g.edges if e.kind == CALLS}
    assert ("Program.cs::Program.<Main>$()", "Program.cs::App.Use()") in calls
    assert ("S.cs::S.M()", "Models/U.cs::U.Make()") in calls
    assert sum(1 for n in g.nodes if n.id.endswith("<Main>$()")) == 1


def test_null_forgiving_and_conditional_access(tmp_path: Path) -> None:
    root = _write(tmp_path, {"A.cs": (
        "class Cust { public void Notify() { } }\n"
        "class O { public Cust Customer; public void Save() { }\n"
        "  public decimal Total { get { return 0; } } }\n"
        "class S { O Find() => null;\n"
        "  void M(O o, O c) { o!.Save(); Find()!.Save(); o?.Customer?.Notify(); "
        "var t = c?.Total; }\n}\n")})
    calls = _edges(root, CALLS)
    m = "A.cs::S.M(O,O)"
    assert {(m, "A.cs::O.Save()"), (m, "A.cs::Cust.Notify()"), (m, "A.cs::O.Total")} <= calls


# --- Medium -------------------------------------------------------------------------------


def test_bcl_type_names_and_csharp_numbers(tmp_path: Path) -> None:
    root = _write(tmp_path, {"A.cs": (
        "using System;\nclass A {\n  void M(Int32 x) { }\n  void M(string s) { }\n"
        "  void Log(IComparable c) { }\n  void Log(object o) { }\n"
        "  void D(decimal d) { }\n  void D(string s) { }\n"
        "  void Run() { M(1); Log(\"hi\"); D(1.5m); }\n}\n"
        "class B { public virtual void F(int a) { } }\n"
        "class C2 : B { public override void F(Int32 a) { } }\n")})
    g = analyze(root)
    calls = {(e.source, e.target) for e in g.edges if e.kind == CALLS}
    run = "A.cs::A.Run()"
    assert (run, "A.cs::A.M(Int32)") in calls and (run, "A.cs::A.M(string)") not in calls
    assert (run, "A.cs::A.Log(IComparable)") in calls and (run, "A.cs::A.Log(object)") not in calls
    assert (run, "A.cs::A.D(decimal)") in calls and (run, "A.cs::A.D(string)") not in calls
    assert ("A.cs::C2.F(Int32)", "A.cs::B.F(int)") in {
        (e.source, e.target) for e in g.edges if e.kind == OVERRIDES}


def test_new_method_does_not_implement_base_interface(tmp_path: Path) -> None:
    root = _write(tmp_path, {"A.cs": (
        "interface IWorker { void Reset(); }\nclass Base : IWorker { public void Reset() { } }\n"
        "class Derived : Base { public new void Reset() { } }\n"
        "class Again : Base, IWorker { public new void Reset() { } }\n")})
    overrides = _edges(root, OVERRIDES)
    assert ("A.cs::Derived.Reset()", "A.cs::IWorker.Reset()") not in overrides
    assert ("A.cs::Again.Reset()", "A.cs::IWorker.Reset()") in overrides
    assert ("A.cs::Base.Reset()", "A.cs::IWorker.Reset()") in overrides


def test_specific_extension_and_relative_usings(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "X.cs": ("namespace App;\npublic class Order { }\npublic static class X {\n"
                 "  public static void Dump(this Order o) { }\n"
                 "  public static void Dump<T>(this T x) { }\n}\n"
                 "class U { void M(Order o) { o.Dump(); } }\n"),
        "Helpers.cs": "namespace MyApp;\n"
                      "public static class Helpers { public static void Go() { } }\n",
        "Sub/Service.cs": "namespace MyApp.Sub;\npublic class Service { public void Run() { } }\n",
        "V.cs": ("namespace MyApp {\n  using static Helpers;\n  using Svc = Sub.Service;\n"
                 "  class V { void M(Svc s) { Go(); s.Run(); } }\n}\n")})
    calls = _edges(root, CALLS)
    assert ("X.cs::U.M(Order)", "X.cs::X.Dump(Order)") in calls
    assert ("X.cs::U.M(Order)", "X.cs::X.Dump<T>(T)") not in calls
    assert ("V.cs::V.M(Svc)", "Helpers.cs::Helpers.Go()") in calls
    assert ("V.cs::V.M(Svc)", "Sub/Service.cs::Service.Run()") in calls


def test_csproj_lists_child_metadata_and_multi_sdk() -> None:
    props = parse_csproj("Directory.Build.props", b"<Project><ItemGroup>"
                         b"<Using Remove=\"Shop.Core\" /></ItemGroup></Project>")
    web = parse_csproj("src/Web/Web.csproj", (
        b"<Project Sdk=\"Microsoft.NET.Sdk.Web;Aspire.AppHost.Sdk/9.0\">"
        b"<PropertyGroup><ImplicitUsings>enable</ImplicitUsings></PropertyGroup><ItemGroup>"
        b"<Using Include=\"A.B;C.D\" /><Using Include=\"Shop.Core\" />"
        b"<Using Include=\"E.F\"><Static>true</Static></Using></ItemGroup></Project>"))
    project = ProjectMap([props, web]).project_of("src/Web/X.cs")
    assert project is not None and project.sdk == "Microsoft.NET.Sdk.Web"
    usings = project.global_usings()
    assert {"A.B", "C.D", "Shop.Core", "Microsoft.AspNetCore.Builder"} <= set(usings)
    assert project.static_usings == ["E.F"]


def test_primary_constructor(tmp_path: Path) -> None:
    root = _write(tmp_path, {"A.cs": (
        "class Base(int x) { }\nclass Derived(int x) : Base(x) {\n"
        "  public Derived() : this(0) { }\n}\n"
        "class U { void M() { new Derived(1); } }\n")})
    calls = _edges(root, CALLS)
    assert ("A.cs::U.M()", "A.cs::Derived.<init>(int)") in calls
    assert ("A.cs::Derived.<init>()", "A.cs::Derived.<init>(int)") in calls
    assert ("A.cs::Derived.<init>(int)", "A.cs::Base.<init>(int)") in calls


def test_names_containing_delegate(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "D.cs": "namespace MyApp.delegates;\n"
                "public class custom_delegate { public static void Go() { } }\n",
        "U.cs": "using MyApp.delegates;\nnamespace X;\n"
                "class U { void M() { custom_delegate.Go(); } }\n"})
    assert ("U.cs::U.M()", "D.cs::custom_delegate.Go()") in _edges(root, CALLS)


def test_main_entry_only_for_static_methods_and_fixtures_skipped(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "tests/fixtures/F.cs": "using Xunit;\nclass FT { [Fact] public void T() { } }\n",
        "A.cs": ("class A { public int Main => 1; void Main(int x) { } "
                 "static void Main(string[] args) { } }\n")})
    g = analyze(root)
    nodes = {n.id: n for n in g.nodes}
    assert not nodes["tests/fixtures/F.cs::FT.T()"].is_test
    assert entry_decorator_for("A.cs", nodes["A.cs::A.Main(int)"].decorators, "Main") is None
    assert entry_decorator_for("A.cs", nodes["A.cs::A.Main"].decorators, "Main") is None
    assert entry_decorator_for("A.cs", nodes["A.cs::A.Main(string[])"].decorators,
                               "Main") == CSHARP_MAIN
    assert CSharpLanguage().is_config("Directory.Build.props")
