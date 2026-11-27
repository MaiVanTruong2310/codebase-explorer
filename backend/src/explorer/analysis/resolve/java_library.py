"""Kiểu trả về của một số method thư viện Java hay gặp, theo tham số generic của receiver.

Dùng khi receiver là kiểu ngoài repo nhưng kết quả có thể là kiểu trong repo:
`List<Pet> pets; pets.get(0).getName()` -> `get` trả về `Pet`, nên `getName` nối được tới
`Pet.getName()`. Không có bảng này thì lời gọi thứ hai bị tính là external.

Bảng chỉ gồm method có kiểu trả về chắc chắn theo tham số generic (JDK, Spring Data, Mockito);
không cố mô tả toàn bộ thư viện. Method không có trong bảng: kết quả không biết kiểu, lời gọi
tiếp theo trên nó được tính external với `via="external_chain"` (ước lượng, không chắc).
Tra theo tên ngắn của kiểu (`List`, `Optional`), nên một kiểu khác package mà trùng tên có thể
bị hiểu nhầm.
"""

from __future__ import annotations

# Cách lấy kiểu trả về:
#   ("arg", i): tham số generic thứ i của receiver;
#   ("wrap", fqn, i): kiểu `fqn<arg i>`;
#   ("self",): cùng kiểu và cùng tham số generic với receiver.
Spec = tuple[str | int, ...]

OPTIONAL = "java.util.Optional"
ITERATOR = "java.util.Iterator"
STREAM = "java.util.stream.Stream"
LIST = "java.util.List"
SET = "java.util.Set"
COLLECTION = "java.util.Collection"

_COLLECTIONS = ("List", "ArrayList", "LinkedList", "Collection", "Set", "HashSet",
                "LinkedHashSet", "TreeSet", "SortedSet", "NavigableSet", "Queue", "Deque",
                "ArrayDeque", "PriorityQueue", "Iterable", "Vector", "Stack",
                "CopyOnWriteArrayList", "SequencedCollection", "SequencedSet")
_MAPS = ("Map", "HashMap", "LinkedHashMap", "TreeMap", "SortedMap", "NavigableMap",
         "ConcurrentHashMap", "ConcurrentMap", "EnumMap", "SequencedMap")

RETURNS: dict[tuple[str, str], Spec] = {}


def _add(types: tuple[str, ...], methods: tuple[str, ...], spec: Spec) -> None:
    for t in types:
        for m in methods:
            RETURNS[(t, m)] = spec


_add(("Optional",), ("get", "orElse", "orElseThrow", "orElseGet"), ("arg", 0))
_add(("Optional",), ("filter", "or"), ("self",))
_add(_COLLECTIONS, ("get", "getFirst", "getLast", "poll", "peek", "pop", "element", "first",
                    "last", "pollFirst", "pollLast", "removeFirst", "removeLast", "peekFirst",
                    "peekLast"), ("arg", 0))
_add(_COLLECTIONS, ("iterator", "listIterator"), ("wrap", ITERATOR, 0))
_add(_COLLECTIONS, ("stream", "parallelStream"), ("wrap", STREAM, 0))
_add(_COLLECTIONS, ("subList", "reversed"), ("self",))
_add(("Iterator", "ListIterator"), ("next", "previous"), ("arg", 0))
_add(_MAPS, ("get", "getOrDefault", "put", "remove", "putIfAbsent", "computeIfAbsent",
             "computeIfPresent", "compute", "merge", "replace"), ("arg", 1))
_add(_MAPS, ("keySet", "navigableKeySet"), ("wrap", SET, 0))
_add(_MAPS, ("values",), ("wrap", COLLECTION, 1))
_add(("Entry", "Map.Entry"), ("getKey",), ("arg", 0))
_add(("Entry", "Map.Entry"), ("getValue", "setValue"), ("arg", 1))
_add(("Stream",), ("filter", "sorted", "distinct", "limit", "skip", "peek", "parallel",
                   "sequential", "unordered", "onClose", "takeWhile", "dropWhile"), ("self",))
_add(("Stream",), ("findFirst", "findAny", "min", "max"), ("wrap", OPTIONAL, 0))
_add(("Stream",), ("toList",), ("wrap", LIST, 0))
# Spring Data: org.springframework.data.domain.Page/Slice
_add(("Page", "Slice"), ("getContent",), ("wrap", LIST, 0))
_add(("Page", "Slice"), ("iterator",), ("wrap", ITERATOR, 0))
_add(("Page", "Slice"), ("stream",), ("wrap", STREAM, 0))

# Method static trả về đúng kiểu của đối số đầu: (tên ngắn của class, method).
RETURNS_FIRST_ARG = frozenset({
    ("Mockito", "verify"), ("Mockito", "spy"), ("BDDMockito", "spy"),
    ("Objects", "requireNonNull"), ("Objects", "requireNonNullElse"),
})

# Interface repository của Spring Data: `interface OwnerRepository extends
# JpaRepository<Owner, Integer>` có `findById` trả về `Optional<Owner>`...
SPRING_DATA_REPOSITORIES = frozenset({
    "Repository", "CrudRepository", "ListCrudRepository", "PagingAndSortingRepository",
    "ListPagingAndSortingRepository", "JpaRepository", "MongoRepository",
})
SPRING_DATA_RETURNS: dict[str, Spec] = {
    "findById": ("wrap", OPTIONAL, 0),
    "getById": ("arg", 0), "getReferenceById": ("arg", 0), "getOne": ("arg", 0),
    "save": ("arg", 0), "saveAndFlush": ("arg", 0),
    "findAll": ("wrap", LIST, 0), "findAllById": ("wrap", LIST, 0),
    "saveAll": ("wrap", LIST, 0), "saveAllAndFlush": ("wrap", LIST, 0),
}
