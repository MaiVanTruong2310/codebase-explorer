"""MCP: hàm đăng ký với server và lời gọi từ client theo tên, nối qua node MCP."""

from explorer.analysis.graph import DISPATCHES, MCP, MCP_CALLS, build_graph
from explorer.analysis.parsing.python import extract_source
from explorer.analysis.parsing.python.mcp import McpHandler, uri_matches
from explorer.analysis.resolve import resolve_all

SERVER = '''
@mcp.tool()
def get_weather(city):
    return city

@mcp.tool(name="forecast")
def get_forecast(city):
    pass

@server.tool("raw")
async def raw_tool():
    pass

@tool
def langchain_tool():  # LangChain: agent gọi, không qua call_tool
    pass

@mcp.tool(name=NAME)
def dynamic_name():  # tên truyền bằng biến: không biết
    pass

@mcp.resource("server://info")
def info():
    pass

@mcp.resource(uri="weather://{city}")
def city_weather(city):
    pass

@mcp.resource()
def no_uri():  # resource không có URI: không biết khóa
    pass

@mcp.prompt()
def review(code):
    pass
'''

CLIENT = '''
async def main(session, name):
    await session.call_tool("get_weather", {"city": "Hanoi"})
    await session.call_tool("get_weather", {"city": "Danang"})
    await session.call_tool("forecast", {})
    await session.call_tool("missing_tool", {})
    await session.call_tool(name, {})          # tên là biến: bỏ qua
    await session.call_tool(f"{name}_v2", {})  # chuỗi nội suy: bỏ qua
    call_tool("bare")                          # không có đối tượng: không phải ClientSession
    await session.read_resource("server://info")
    await session.read_resource("weather://Hanoi")
    await session.read_resource("other://x")
    await session.get_prompt("review", {})
'''


def test_handlers_from_decorators() -> None:
    handlers = {d.name: d.mcp_handler for d in extract_source(SERVER, "server.py").definitions}
    assert handlers == {
        "get_weather": McpHandler("tool", "get_weather"),
        "get_forecast": McpHandler("tool", "forecast"),
        "raw_tool": McpHandler("tool", "raw"),
        "langchain_tool": None, "dynamic_name": None, "no_uri": None,
        "info": McpHandler("resource", "server://info"),
        "city_weather": McpHandler("resource", "weather://{city}"),
        "review": McpHandler("prompt", "review"),
    }


def test_client_calls_first_string_arg() -> None:
    calls = [(c.line, c.chain[-1], c.first_str) for c in extract_source(CLIENT, "c.py").calls
             if c.chain[-1] in ("call_tool", "read_resource", "get_prompt")]
    assert calls == [(3, "call_tool", "get_weather"), (4, "call_tool", "get_weather"),
                     (5, "call_tool", "forecast"), (6, "call_tool", "missing_tool"),
                     (7, "call_tool", None), (8, "call_tool", None), (9, "call_tool", None),
                     (10, "read_resource", "server://info"),
                     (11, "read_resource", "weather://Hanoi"),
                     (12, "read_resource", "other://x"), (13, "get_prompt", "review")]


def test_uri_matches() -> None:
    assert uri_matches("server://info", "server://info")
    assert not uri_matches("server://info", "server://infos")
    assert uri_matches("weather://{city}", "weather://Hanoi")
    assert not uri_matches("weather://{city}", "weather://Hanoi/today")
    assert uri_matches("repo://{owner}/{name}", "repo://a/b")
    assert not uri_matches("a.b://{x}", "aXb://1")  # ký tự đặc biệt trong mẫu được escape


def test_graph_links_client_to_handlers_through_mcp_node() -> None:
    files = [extract_source(SERVER, "a/server.py"), extract_source(SERVER, "b/server.py"),
             extract_source(CLIENT, "client.py")]
    index, rows = resolve_all(files)
    g = build_graph("demo", files, index, rows)
    assert {n.id for n in g.nodes if n.kind == MCP} == {
        "mcp:tool:get_weather", "mcp:tool:forecast", "mcp:tool:raw", "mcp:tool:missing_tool",
        "mcp:resource:server://info", "mcp:resource:weather://{city}",
        "mcp:resource:other://x", "mcp:prompt:review"}
    edges = {(e.source, e.target, e.kind): e for e in g.edges if e.kind in (MCP_CALLS, DISPATCHES)}
    call = edges[("client.py::main", "mcp:tool:get_weather", MCP_CALLS)]
    assert (call.confidence, call.lines) == ("medium", [3, 4])
    # Hai server cùng tên tool: không đoán server nào, node MCP trỏ tới cả hai.
    for server in ("a", "b"):
        dispatch = edges[("mcp:tool:get_weather", f"{server}/server.py::get_weather", DISPATCHES)]
        assert dispatch.confidence == "high"
    # URI cụ thể khớp mẫu resource trong repo: cạnh tới node của mẫu.
    assert edges[("client.py::main", "mcp:resource:weather://{city}", MCP_CALLS)].lines == [11]
    assert ("mcp:resource:server://info", "a/server.py::info", DISPATCHES) in edges
    assert ("mcp:prompt:review", "b/server.py::review", DISPATCHES) in edges
    # Không có hàm xử lý trong repo (server ngoài repo): vẫn có node, không có DISPATCHES.
    for orphan in ("mcp:tool:missing_tool", "mcp:resource:other://x"):
        assert ("client.py::main", orphan, MCP_CALLS) in edges
        assert not any(s == orphan for s, _, k in edges if k == DISPATCHES)
