"""Java: trích xuất, resolve lời gọi, cạnh OVERRIDES và nhận diện test.

Giá trị mong đợi suy ra từ mã nguồn mẫu bên dưới, không chép từ kết quả chạy.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from explorer.analysis import CALLS, IMPORTS, INHERITS, OVERRIDES, REFERENCES, Graph, analyze
from explorer.analysis.entry_points import entry_decorator_for, java_entry_annotation
from explorer.analysis.parsing.java import erase, extract_source, short_type
from explorer.analysis.resolve import AMBIGUOUS, EXTERNAL, RESOLVED, UNRESOLVED, confidence
from explorer.analysis.resolve.java_resolver import (
    GENERATED_MEMBER,
    UNKNOWN_RECEIVER,
    JavaIndex,
    JavaResolver,
)

BASE = "src/main/java/com/shop"

FILES = {
    f"{BASE}/model/Order.java": """
package com.shop.model;

public class Order {
    private Long id;
    public Long getId() { return id; }

    public static class Builder {
        public Order build() { return new Order(); }
    }
}
""",
    f"{BASE}/model/Line.java": """
package com.shop.model;

public record Line(String sku, int qty) {}
""",
    f"{BASE}/model/Status.java": """
package com.shop.model;

public enum Status { NEW, PAID }
""",
    f"{BASE}/repo/OrderRepository.java": """
package com.shop.repo;

import com.shop.model.Order;

public interface OrderRepository {
    void save(Order order);
    Order find(Long id);
    Order find(String code);
}
""",
    f"{BASE}/repo/JdbcOrderRepository.java": """
package com.shop.repo;

import com.shop.model.Order;

public class JdbcOrderRepository extends BaseRepository implements OrderRepository {
    @Override
    public void save(Order order) { log("save"); }
    public Order find(Long id) { return null; }
    public Order find(String code) { return null; }
}
""",
    f"{BASE}/repo/BaseRepository.java": """
package com.shop.repo;

abstract class BaseRepository {
    protected void log(String msg) {}
}
""",
    f"{BASE}/service/OrderService.java": """
package com.shop.service;

import java.util.List;
import com.shop.model.Order;
import com.shop.model.Line;
import com.shop.model.Status;
import com.shop.repo.OrderRepository;
import static com.shop.service.Util.check;

@Service
public class OrderService {
    private final OrderRepository repo;

    public OrderService(OrderRepository repo) {
        this.repo = repo;
    }

    public OrderService() {
        this(null);
    }

    @GetMapping("/orders")
    public void place(List<String> skus, int code) {
        Order order = new Order.Builder().build();
        repo.save(order);
        this.repo.find(1L);
        repo.find("A-1");
        validate(order);
        check(order);
        Util.audit();
        skus.forEach(s -> s.trim());
        skus.stream().map(String::trim);
        Line line = new Line("x", 1);
        line.sku();
        Status.values();
        order.getId().toString();
        skus.forEach(this::validate);
    }

    private void validate(Order o) {}
}
""",
    f"{BASE}/service/Util.java": """
package com.shop.service;

class Util {
    static void check(Object o) {}
    static void audit() {}
}
""",
    "src/test/java/com/shop/service/OrderServiceTest.java": """
package com.shop.service;

import org.junit.jupiter.api.Test;

class OrderServiceTest {
    @Test
    void placesOrder() {
        new OrderService().place(null, 0);
    }

    void helper() {}
}
""",
}

SVC = f"{BASE}/service/OrderService.java"
REPO = f"{BASE}/repo/OrderRepository.java"
JDBC = f"{BASE}/repo/JdbcOrderRepository.java"
PLACE = f"{SVC}::OrderService.place(List,int)"


def _write(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


@pytest.fixture(scope="module")
def graph(tmp_path_factory: pytest.TempPathFactory) -> Graph:
    return analyze(_write(tmp_path_factory.mktemp("shop"), FILES))


def _calls(graph: Graph, source: str) -> dict[str, str | None]:
    return {e.target: e.confidence for e in graph.edges
            if e.kind == CALLS and e.source == source}


# ----- trích xuất -----


def test_erase_and_short_type() -> None:
    assert erase("java.util.Map<String, List<Integer>>") == "java.util.Map"
    assert erase("@NonNull String") == "String"
    assert short_type("java.util.List<String>[]") == "List[]"


def test_qualnames_carry_signature_and_owner() -> None:
    jf = extract_source("""
package p;
class A {
    A() {}
    A(int x) {}
    void f(java.util.List<String> xs, String... rest) {}
    static class B { void g() {} }
}
""")
    assert jf.package == "p"
    assert [t.qualname for t in jf.types] == ["A", "A.B"]
    assert [m.qualname for m in jf.methods] == [
        "A.<init>()", "A.<init>(int)", "A.f(List,String...)", "A.B.g()"]
    assert jf.methods[2].varargs


def test_lambda_and_anonymous_calls_belong_to_enclosing_method() -> None:
    jf = extract_source("""
class A {
    void run() {
        list.forEach(x -> x.go());
        Runnable r = new Runnable() { public void run() { inner(); } };
    }
}
""")
    scopes = {(c.name, c.scope) for c in jf.calls}
    assert ("go", "A.run()") in scopes
    assert ("inner", "A.run()") in scopes
    assert [t.qualname for t in jf.types] == ["A"]  # class ẩn danh không thành type


# ----- node và cạnh -----


def test_types_and_methods_become_nodes(graph: Graph) -> None:
    nodes = {n.id: n for n in graph.nodes}
    assert nodes[f"{SVC}::OrderService"].kind == "class"
    assert nodes[f"{SVC}::OrderService"].decorators == ["Service"]
    assert nodes[PLACE].parent == f"{SVC}::OrderService"
    assert nodes[f"{BASE}/model/Order.java::Order.Builder"].parent == (
        f"{BASE}/model/Order.java::Order")
    assert graph.stats["files_by_language"] == {"java": len(FILES)}


def test_calls_resolve_by_static_type(graph: Graph) -> None:
    calls = _calls(graph, PLACE)
    # Field có kiểu khai báo: medium (via=annotation, chưa nâng mức, xem plan D4).
    assert calls[f"{REPO}::OrderRepository.save(Order)"] == "medium"
    # Overload chọn theo kiểu đối số: 1L là long -> Long, "A-1" là String.
    assert calls[f"{REPO}::OrderRepository.find(Long)"] == "medium"
    assert calls[f"{REPO}::OrderRepository.find(String)"] == "medium"
    # Method của chính class, static import, gọi static qua tên class cùng package.
    assert calls[f"{SVC}::OrderService.validate(Order)"] == "high"
    assert calls[f"{BASE}/service/Util.java::Util.check(Object)"] == "high"
    assert calls[f"{BASE}/service/Util.java::Util.audit()"] == "high"
    # `new Order.Builder()`: class không khai báo constructor -> cạnh tới class.
    assert calls[f"{BASE}/model/Order.java::Order.Builder"] == "high"
    # `new Order.Builder().build()`: kiểu của biểu thức `new`.
    assert calls[f"{BASE}/model/Order.java::Order.Builder.build()"] == "medium"
    # `order.getId()` qua biến cục bộ có kiểu khai báo.
    assert calls[f"{BASE}/model/Order.java::Order.getId()"] == "medium"


def test_constructor_calls(graph: Graph) -> None:
    no_arg = f"{SVC}::OrderService.<init>()"
    assert _calls(graph, no_arg) == {f"{SVC}::OrderService.<init>(OrderRepository)": "high"}
    test = "src/test/java/com/shop/service/OrderServiceTest.java::OrderServiceTest.placesOrder()"
    assert set(_calls(graph, test)) == {no_arg, PLACE}


def test_inherited_method_and_overrides(graph: Graph) -> None:
    save = f"{JDBC}::JdbcOrderRepository.save(Order)"
    assert _calls(graph, save) == {
        f"{BASE}/repo/BaseRepository.java::BaseRepository.log(String)": "high"}
    overrides = {(e.source, e.target) for e in graph.edges if e.kind == OVERRIDES}
    assert overrides == {
        (save, f"{REPO}::OrderRepository.save(Order)"),
        (f"{JDBC}::JdbcOrderRepository.find(Long)", f"{REPO}::OrderRepository.find(Long)"),
        (f"{JDBC}::JdbcOrderRepository.find(String)",
         f"{REPO}::OrderRepository.find(String)"),
    }
    inherits = {(e.source, e.target) for e in graph.edges if e.kind == INHERITS}
    assert inherits == {
        (f"{JDBC}::JdbcOrderRepository", f"{REPO}::OrderRepository"),
        (f"{JDBC}::JdbcOrderRepository",
         f"{BASE}/repo/BaseRepository.java::BaseRepository"),
    }


def test_imports_and_references(graph: Graph) -> None:
    imports = {e.target for e in graph.edges if e.kind == IMPORTS and e.source == SVC}
    assert imports == {f"{BASE}/model/Order.java", f"{BASE}/model/Line.java",
                       f"{BASE}/model/Status.java", REPO, f"{BASE}/service/Util.java"}
    refs = {(e.source, e.target) for e in graph.edges if e.kind == REFERENCES}
    assert refs == {(PLACE, f"{SVC}::OrderService.validate(Order)")}


def test_java_tests_are_marked(graph: Graph) -> None:
    tests = {n.id for n in graph.nodes if n.is_test}
    assert tests == {
        "src/test/java/com/shop/service/OrderServiceTest.java::OrderServiceTest.placesOrder()"}


# ----- kết quả resolve từng lời gọi -----


def _resolutions(source: str) -> dict[str, tuple[str, str, str]]:
    files = [extract_source(text, rel) for rel, text in FILES.items()]
    resolver = JavaResolver(JavaIndex(files))
    jf = next(f for f in files if f.rel_path == source)
    return {f"{c.name}@{c.line}": (r.kind, r.via, r.reason or r.external_root)
            for c in jf.calls if (r := resolver.resolve(c, jf))}


def test_unknown_external_and_generated() -> None:
    res = _resolutions(SVC)
    by_name: dict[str, set[tuple[str, str, str]]] = {}
    for key, value in res.items():
        by_name.setdefault(key.split("@")[0], set()).add(value)
    # Tham số lambda không có kiểu: không đoán theo tên.
    assert by_name["trim"] == {(UNRESOLVED, "", UNKNOWN_RECEIVER)}
    # List là kiểu ngoài repo, chuỗi gọi trên nó cũng là ngoài.
    assert (EXTERNAL, "annotation", "java.util.List") in by_name["forEach"]
    # `skus.stream()` trả về Stream (java_library), nên receiver của `map` là Stream.
    assert by_name["map"] == {(EXTERNAL, "annotation", "java.util.stream.Stream")}
    # Accessor của record do compiler sinh.
    assert by_name["sku"] == {(UNRESOLVED, "annotation", GENERATED_MEMBER)}
    # values() của enum, toString() của Long: ngoài repo.
    assert by_name["values"] == {(EXTERNAL, "inherited_external", "java.lang.Enum")}
    assert by_name["toString"] == {(EXTERNAL, "annotation", "java.lang.Long")}


def test_ambiguous_when_argument_types_unknown() -> None:
    src = """
package p;
class A {
    void f(String s) {}
    void f(Integer i) {}
    void g(java.util.List<Object> xs) { xs.forEach(x -> f(x)); }
}
"""
    jf = extract_source(src, "p/A.java")
    resolver = JavaResolver(JavaIndex([jf]))
    res = [resolver.resolve(c, jf) for c in jf.calls if c.name == "f"]
    assert [r.kind for r in res] == [AMBIGUOUS]
    assert confidence(res[0]) == "low"
    assert res[0].candidates == ["p/A.java::A.f(Integer)", "p/A.java::A.f(String)"]


GENERIC_SRC = """
package p;

import java.util.List;
import java.util.Map;
import java.util.Optional;
import static org.mockito.Mockito.verify;

class Pet { String getName() { return ""; } }
class Owner { List<Pet> getPets() { return null; } }
interface OwnerRepository
    extends org.springframework.data.jpa.repository.JpaRepository<Owner, Integer> {}

class Use {
    private List<Pet> pets;
    private Map<String, Owner> byName;
    private OwnerRepository owners;

    void run(Optional<Pet> maybe) {
        pets.get(0).getName();
        byName.get("a").getPets();
        maybe.orElseThrow().getName();
        owners.findById(1).orElseThrow().getPets();
        for (Map.Entry<String, Owner> e : byName.entrySet()) { e.getValue().getPets(); }
        pets.stream().filter(x -> true).findFirst().get().getName();
        owners.getPets();
        pets.stream().map(x -> x).count();
    }
}
"""


def test_type_arguments() -> None:
    from explorer.analysis.parsing.java.extractor import type_arguments

    assert type_arguments("Map<String, List<Pet>>") == ("String", "List")
    assert type_arguments("List<? extends Pet>") == ("Pet",)
    assert type_arguments("Class<?>") == ("",)
    assert type_arguments("String") == ()


def test_generic_return_types_reach_repo_methods() -> None:
    jf = extract_source(GENERIC_SRC, "p/Use.java")
    resolver = JavaResolver(JavaIndex([jf]))
    res = [(c.line, c.name, r) for c in jf.calls if (r := resolver.resolve(c, jf))]
    by_line = {(line, name): r for line, name, r in res}
    base = 20  # dòng của `pets.get(0).getName();`
    pet_name = "p/Use.java::Pet.getName()"
    owner_pets = "p/Use.java::Owner.getPets()"
    assert by_line[(base, "getName")].callee_id == pet_name          # List<Pet>.get
    assert by_line[(base + 1, "getPets")].callee_id == owner_pets    # Map<_, Owner>.get
    assert by_line[(base + 2, "getName")].callee_id == pet_name      # Optional<Pet>
    assert by_line[(base + 3, "getPets")].callee_id == owner_pets    # Spring Data findById
    assert by_line[(base + 4, "getPets")].callee_id == owner_pets    # Map.Entry.getValue
    assert by_line[(base + 5, "getName")].callee_id == pet_name      # Stream.findFirst
    # `owners.getPets()`: OwnerRepository không có getPets, lớp cha ngoài repo.
    assert by_line[(base + 6, "getPets")].kind == EXTERNAL
    # Stream.map đổi kiểu, không có trong bảng: external nhưng đánh dấu không chắc.
    count = by_line[(base + 7, "count")]
    assert (count.kind, count.via) == (EXTERNAL, "external_chain")
    # Receiver ngoài repo: external_root là kiểu của receiver, không phải gốc của chuỗi.
    assert by_line[(base + 5, "findFirst")].external_root == "java.util.stream.Stream"


def test_composed_test_annotation(tmp_path: Path) -> None:
    """`@interface MultiLocaleTest` gắn `@ParameterizedTest`: method dùng nó là bài test
    (composed annotation của JUnit 5), kể cả qua hai lớp annotation."""
    root = _write(tmp_path, {
        "src/test/java/t/MultiLocaleTest.java":
            "package t;\n@ParameterizedTest\npublic @interface MultiLocaleTest {}\n",
        "src/test/java/t/Slow.java": "package t;\n@MultiLocaleTest\npublic @interface Slow {}\n",
        "src/test/java/t/ATest.java": """
package t;
class ATest {
    @MultiLocaleTest void a() {}
    @Slow void b() {}
    @Override void c() {}
}
""",
    })
    tests = {n.qualname for n in analyze(root).nodes if n.is_test}
    assert tests == {"ATest.a()", "ATest.b()"}


def test_constructor_reference() -> None:
    src = """
package p;
class Item { Item(String s) {} }
class A { void f(java.util.List<String> xs) { xs.stream().map(Item::new); } }
"""
    jf = extract_source(src, "p/A.java")
    resolver = JavaResolver(JavaIndex([jf]))
    (ref,) = jf.refs
    assert resolver.resolve_reference(ref.receiver, ref.name, jf, ref.scope) == (
        "p/A.java::Item.<init>(String)")


def test_resolved_calls_never_cross_languages(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "py/store.py": "def save():\n    pass\n\ndef run():\n    save()\n",
        "java/Store.java": "class Store { void save() {} void run() { save(); } }\n",
    })
    graph = analyze(root)
    calls = {(e.source, e.target) for e in graph.edges if e.kind == CALLS}
    assert calls == {("py/store.py::run", "py/store.py::save"),
                     ("java/Store.java::Store.run()", "java/Store.java::Store.save()")}
    assert graph.stats["files_by_language"] == {"java": 1, "python": 1}


def test_build_dirs_are_skipped_only_for_java(tmp_path: Path) -> None:
    root = _write(tmp_path, {
        "target/Gen.java": "class Gen {}\n",
        "target/tool.py": "def f():\n    pass\n",
        "src/A.java": "class A {}\n",
    })
    files = {n.id for n in analyze(root).nodes if n.kind == "file"}
    assert files == {"src/A.java", "target/tool.py"}


# ----- điểm vào -----


def test_java_entry_annotations() -> None:
    assert java_entry_annotation(["Override", "GetMapping"]) == "GetMapping"
    assert java_entry_annotation(["Override", "Transactional"]) is None
    assert java_entry_annotation(["org.junit.jupiter.api.Test"]) is None
    assert entry_decorator_for("A.java", ["Scheduled"]) == "Scheduled"
    assert entry_decorator_for("a.py", ["app.get"]) == "app.get"
    assert entry_decorator_for("a.py", ["staticmethod"]) is None


def test_resolution_kinds_are_counted(graph: Graph) -> None:
    calls = graph.stats["calls"]
    assert calls[RESOLVED] > 0 and calls[EXTERNAL] > 0
    assert graph.stats["calls_by_reason"].get(UNKNOWN_RECEIVER, 0) >= 1
