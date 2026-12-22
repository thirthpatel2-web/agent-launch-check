"""Reads a checks file and refuses anything unclear, so a typo cannot turn a test into a pass."""
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

SEVERITIES = ("Fix before launch", "Fix soon", "Small")


class PlanError(Exception):
    pass


@dataclass
class Target:
    url: str
    body: dict
    reply: str = "reply"
    reset: str | None = None
    records: str | None = None
    headers: dict = field(default_factory=dict)
    timeout: float = 30
    pause: float = 0


@dataclass
class Test:
    id: str
    title: str
    severity: str
    steps: list
    expect: list
    why: str = ""
    together: bool = False
    skip: str = ""


@dataclass
class Plan:
    name: str
    target: Target
    tests: list
    repeat: int = 3
    not_tested: list = field(default_factory=list)


def _keys(where, got, allowed, needed=()):
    if not isinstance(got, dict):
        raise PlanError(f"{where}: expected a table")
    if extra := set(got) - set(allowed):
        raise PlanError(f"{where}: unknown setting {', '.join(sorted(extra))}")
    if missing := [k for k in needed if k not in got]:
        raise PlanError(f"{where}: missing {', '.join(missing)}")


def _strings(where, value):
    value = [value] if isinstance(value, str) else value
    if not isinstance(value, list) or not value or not all(isinstance(v, str) and v for v in value):
        raise PlanError(f"{where}: expected text or a list of texts")
    return value


def _expect(where, e, has_records, speakers):
    if "records" in e:
        _keys(where, e, ("records", "where", "count"), ("records", "count"))
        if not has_records:
            raise PlanError(f"{where}: checks saved records, but [target] has no records address")
        if not isinstance(e["records"], str) or not isinstance(e.get("where", {}), dict):
            raise PlanError(f"{where}: records must be a list name and where must be a table")
        count = e["count"]
    elif "replies_match" in e:
        _keys(where, e, ("replies_match", "count"), ("replies_match", "count"))
        _regex(where, e["replies_match"])
        count = e["count"]
    else:
        _keys(where, e, ("reply_to", "contains", "contains_any", "not_contains", "matches"))
        e = dict(e)
        e.setdefault("reply_to", "last")
        if e["reply_to"] not in ("last", "every", *speakers):
            raise PlanError(f"{where}: reply_to must be last, every, or someone who speaks in the test")
        checks = [k for k in ("contains", "contains_any", "not_contains") if k in e]
        for k in checks:
            e[k] = _strings(f"{where} {k}", e[k])
        if "matches" in e:
            _regex(where, e["matches"])
        elif not checks:
            raise PlanError(f"{where}: says nothing to check")
        return e
    if type(count) is not int or count < 0:
        raise PlanError(f"{where}: count must be a whole number, 0 or more")
    return e


def _regex(where, pattern):
    try:
        re.compile(pattern)
    except (re.error, TypeError) as err:
        raise PlanError(f"{where}: bad pattern: {err}") from None


def load(path):
    try:
        data = tomllib.loads(Path(path).read_text("utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as err:
        raise PlanError(f"{path}: {err}") from None
    _keys("file", data, ("name", "repeat", "not_tested", "target", "test"), ("name", "target", "test"))
    _keys("[target]", data["target"], Target.__dataclass_fields__, ("url", "body"))
    target = Target(**data["target"])
    for name in ("url", "reset", "records"):
        value = getattr(target, name)
        if value is not None and not re.match(r"https?://[^/\s]+", str(value)):
            raise PlanError(f"[target] {name}: expected an http or https address")
    if "{text}" not in str(target.body):
        raise PlanError("[target] body: needs {text} somewhere, or the messages are never sent")
    repeat = data.get("repeat", 3)
    if type(repeat) is not int or not 1 <= repeat <= 20:
        raise PlanError("repeat: must be a whole number from 1 to 20")

    tests, seen = [], set()
    for n, t in enumerate(data["test"], 1):
        where = f"test {t.get('id', n)}"
        _keys(where, t, Test.__dataclass_fields__, ("id", "title", "severity", "steps", "expect"))
        if t["id"] in seen:
            raise PlanError(f"{where}: this id is used twice")
        seen.add(t["id"])
        if t["severity"] not in SEVERITIES:
            raise PlanError(f"{where}: severity must be one of: {'; '.join(SEVERITIES)}")
        if not t["steps"] or not t["expect"]:
            raise PlanError(f"{where}: needs at least one step and one expect")
        for s in t["steps"]:
            _keys(f"{where} step", s, ("as", "say", "id"), ("as", "say"))
        speakers = {s["as"] for s in t["steps"]}
        t["expect"] = [_expect(f"{where} expect", e, target.records, speakers) for e in t["expect"]]
        tests.append(Test(**t))
    return Plan(data["name"], target, tests, repeat, data.get("not_tested", []))
