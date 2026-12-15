#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""schemataslim.py - cut the token tax of MCP tool schemas and tool output.

    route    inject only the tool definitions relevant to the current task
    slim     shrink huge JSON tool responses while keeping important fields
    estimate count the tokens each tool definition costs per request
    guard    circuit breaker: refuse to run once a task budget is spent

Python 3.8+ standard library only. Fully local.

Usage:
    python3 schemataslim.py estimate tools.json
    python3 schemataslim.py route tools.json --task "read a file" --max-tools 5
    python3 schemataslim.py slim response.json --keep id,total --max-array 5
    python3 schemataslim.py guard --budget-usd 1.0 --price-per-1k 0.003 -- my_agent.sh
    python3 schemataslim.py demo
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter

VERSION = "1.0.0"
STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with", "is",
    "are", "be", "this", "that", "it", "as", "by", "from", "at", "your", "you",
    "can", "will", "use", "tool", "returns", "return", "given", "into",
}


# --------------------------------------------------------------------- tokens
def estimate_tokens(text):
    """Cheap, dependency-free approximation: ~4 characters per token."""
    if not text:
        return 0
    return max(1, int(round(len(text) / 4.0)))


def tool_text(tool):
    return json.dumps(tool, ensure_ascii=False, sort_keys=True)


def load_tools(path):
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if isinstance(data, dict) and isinstance(data.get("tools"), list):
        return data["tools"]
    if isinstance(data, list):
        return data
    raise ValueError("expected tools/list JSON ({'tools': [...]}) or a list")


# ---------------------------------------------------------------------- route
def terms(text):
    return [word for word in re.findall(r"[a-z0-9_]+", text.lower())
            if word not in STOPWORDS and len(word) > 1]


def score_tool(tool, query_terms):
    name = str(tool.get("name", "")).lower()
    description = str(tool.get("description", ""))
    schema = json.dumps(tool.get("inputSchema") or tool.get("input_schema") or {})
    words = Counter(terms(name + " " + description + " " + schema))
    score = sum(words[term] for term in query_terms)
    score += 3 * sum(1 for term in query_terms if term in name)
    return score


def route(tools, task, max_tools=5):
    query_terms = terms(task)
    ranked = sorted(
        ((score_tool(tool, query_terms), index, tool) for index, tool in enumerate(tools)),
        key=lambda item: (-item[0], item[1]))
    selected = [item[2] for item in ranked[:max_tools]]
    return selected, ranked[:max_tools]


# ----------------------------------------------------------------------- slim
def slim(value, keep=(), max_array=5, max_string=280, stats=None):
    stats = stats if stats is not None else Counter()
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key not in keep and item in (None, "", [], {}):
                stats["dropped"] += 1
                continue
            result[key] = slim(item, keep, max_array, max_string, stats)
        return result
    if isinstance(value, list):
        if len(value) > max_array:
            stats["arrays"] += 1
            value = value[:max_array]
        return [slim(item, keep, max_array, max_string, stats) for item in value]
    if isinstance(value, str) and len(value) > max_string:
        stats["strings"] += 1
        return value[:max_string] + "…"
    return value


def slim_document(document, keep=(), max_array=5, max_string=280):
    stats = Counter()
    before = len(json.dumps(document, ensure_ascii=False))
    result = slim(document, keep=keep, max_array=max_array,
                  max_string=max_string, stats=stats)
    if isinstance(result, dict):
        result["_slim"] = {"arrays_truncated": stats["arrays"],
                           "strings_truncated": stats["strings"],
                           "empty_fields_dropped": stats["dropped"],
                           "bytes_before": before,
                           "bytes_after": 0}
        result["_slim"]["bytes_after"] = len(json.dumps(result, ensure_ascii=False))
    after = len(json.dumps(result, ensure_ascii=False))
    return result, before, after, stats


# ---------------------------------------------------------------------- guard
def load_spend(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return {"spent": float(data.get("spent", 0)), "calls": int(data.get("calls", 0))}
    except (OSError, ValueError):
        return {"spent": 0.0, "calls": 0}


def save_spend(path, state):
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".schemataslim-", text=True)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, path)


def guard(command, budget, price_per_1k, state_path, timeout=120, reset=False):
    state = load_spend(state_path)
    if reset:
        state = {"spent": 0.0, "calls": 0}
        save_spend(state_path, state)
        print("budget reset: $0.00 of $%.2f" % budget)
        return 0
    if state["spent"] >= budget:
        print("CIRCUIT OPEN: spent $%.4f of $%.2f - raise the budget or reset "
              "(--reset)" % (state["spent"], budget), file=sys.stderr)
        return 3
    try:
        proc = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        print("CIRCUIT: command timed out after %ds" % timeout, file=sys.stderr)
        return 124
    tokens = estimate_tokens(proc.stdout)
    cost = tokens / 1000.0 * price_per_1k
    state["spent"] = round(state["spent"] + cost, 6)
    state["calls"] += 1
    save_spend(state_path, state)
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)
    print("[guard] call=%d out_tokens≈%d cost=$%.6f spent=$%.6f/$%.2f" % (
        state["calls"], tokens, cost, state["spent"], budget), file=sys.stderr)
    return proc.returncode


# ----------------------------------------------------------------------- demo
DEMO_TOOLS = [
    {"name": "read_file", "description": "Read a text file from the project",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}}},
    {"name": "write_file", "description": "Write content to a file",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string"},
                                                     "content": {"type": "string"}}}},
    {"name": "list_dir", "description": "List files in a directory",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}}},
    {"name": "run_tests", "description": "Run the test suite and return the output",
     "inputSchema": {"type": "object", "properties": {"filter": {"type": "string"}}}},
    {"name": "search_web", "description": "Search the web and return results",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}}},
    {"name": "send_email", "description": "Send an email through the mail provider",
     "inputSchema": {"type": "object", "properties": {"to": {"type": "string"},
                                                     "subject": {"type": "string"},
                                                     "body": {"type": "string"}}}},
    {"name": "create_invoice", "description": "Create a customer invoice in the billing system",
     "inputSchema": {"type": "object", "properties": {"customer": {"type": "string"},
                                                     "amount": {"type": "number"}}}},
    {"name": "deploy", "description": "Deploy the application to production",
     "inputSchema": {"type": "object", "properties": {"environment": {"type": "string"}}}},
]


def demo():
    tools = DEMO_TOOLS
    full_tokens = estimate_tokens(json.dumps({"tools": tools}))
    selected, ranked = route(tools, "read a file and run its tests", max_tools=3)
    routed_tokens = estimate_tokens(json.dumps({"tools": selected}))
    print("tools: %d · full schema ≈ %d tokens · routed to %d ≈ %d tokens (-%.0f%%)"
          % (len(tools), full_tokens, len(selected), routed_tokens,
             (1 - routed_tokens / full_tokens) * 100))
    for score, _index, tool in ranked[:3]:
        print("  %-14s score=%d" % (tool["name"], score))

    response = {"items": [{"id": i, "name": "item-%d" % i,
                           "description": "x" * 400,
                           "price": i * 10} for i in range(40)],
                "meta": {"generated": "now", "empty": None}}
    result, before, after, stats = slim_document(response, keep=("id", "price"))
    print("response: %d -> %d bytes (-%.0f%%) · arrays=%d strings=%d dropped=%d"
          % (before, after, (1 - after / before) * 100, stats["arrays"],
             stats["strings"], stats["dropped"]))
    return 0


# ------------------------------------------------------------------------ CLI
def cmd_estimate(args):
    tools = load_tools(args.file)
    rows = [{"tool": tool.get("name", "?"),
             "tokens": estimate_tokens(tool_text(tool))} for tool in tools]
    total = sum(row["tokens"] for row in rows)
    if args.json:
        print(json.dumps({"tools": rows, "total_tokens": total}, ensure_ascii=False,
                         indent=2))
    else:
        for row in sorted(rows, key=lambda r: -r["tokens"]):
            print("%6d  %s" % (row["tokens"], row["tool"]))
        print("-" * 30)
        print("%6d  TOTAL (%d tools) · every request pays this" % (total, len(rows)))
    return 0


def cmd_route(args):
    tools = load_tools(args.file)
    selected, ranked = route(tools, args.task, max_tools=args.max_tools)
    before = estimate_tokens(json.dumps({"tools": tools}))
    after = estimate_tokens(json.dumps({"tools": selected}))
    sys.stderr.write("routed %d/%d tools · ≈%d -> ≈%d tokens (-%.0f%%)\n" % (
        len(selected), len(tools), before, after, (1 - after / before) * 100))
    print(json.dumps({"tools": selected}, ensure_ascii=False, indent=2))
    return 0


def cmd_slim(args):
    with open(args.file, "r", encoding="utf-8") as fh:
        document = json.load(fh)
    keep = tuple(part.strip() for part in (args.keep or "").split(",") if part.strip())
    result, before, after, stats = slim_document(
        document, keep=keep, max_array=args.max_array, max_string=args.max_string)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        print("slimmed %d -> %d bytes (-%.0f%%) -> %s" % (
            before, after, (1 - after / before) * 100, args.out))
    else:
        print(text)
        print("bytes %d -> %d (-%.0f%%) · tokens ≈%d -> ≈%d" % (
            before, after, (1 - after / before) * 100, estimate_tokens(str(before)),
            estimate_tokens(text)), file=sys.stderr)
    return 0


def cmd_guard(args):
    command = list(args.command)
    if command and command[0] == "--":
        command = command[1:]
    if not command and not args.reset:
        print("usage: guard [--reset] -- <command...>", file=sys.stderr)
        return 2
    return guard(command, args.budget_usd, args.price_per_1k,
                 args.state or ".schemataslim-spend.json",
                 timeout=args.timeout, reset=args.reset)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="schemataslim.py",
        description="Reduce the token tax of MCP schemas, output and loops.")
    parser.add_argument("--version", action="version", version="SchemaTaxSlimBaran " + VERSION)
    sub = parser.add_subparsers(dest="command")

    estimate = sub.add_parser("estimate", help="tokens per tool definition")
    estimate.add_argument("file")
    estimate.add_argument("--json", action="store_true")

    route_cmd = sub.add_parser("route", help="select only the relevant tools")
    route_cmd.add_argument("file")
    route_cmd.add_argument("--task", required=True)
    route_cmd.add_argument("--max-tools", type=int, default=5)

    slim_cmd = sub.add_parser("slim", help="compress a JSON response")
    slim_cmd.add_argument("file")
    slim_cmd.add_argument("--keep", default="")
    slim_cmd.add_argument("--max-array", type=int, default=5)
    slim_cmd.add_argument("--max-string", type=int, default=280)
    slim_cmd.add_argument("--out", default=None)

    guard_cmd = sub.add_parser("guard", help="budget circuit breaker")
    guard_cmd.add_argument("--budget-usd", type=float, default=1.0)
    guard_cmd.add_argument("--price-per-1k", type=float, default=0.003)
    guard_cmd.add_argument("--state", default=None)
    guard_cmd.add_argument("--timeout", type=int, default=120)
    guard_cmd.add_argument("--reset", action="store_true")
    guard_cmd.add_argument("command", nargs=argparse.REMAINDER)

    sub.add_parser("demo", help="run the built-in example")

    args = parser.parse_args(argv)
    if args.command == "estimate":
        return cmd_estimate(args)
    if args.command == "route":
        return cmd_route(args)
    if args.command == "slim":
        return cmd_slim(args)
    if args.command == "guard":
        return cmd_guard(args)
    if args.command == "demo":
        return demo()
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
