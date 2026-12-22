"""Sends the messages, then compares the replies and the saved records with what should have happened."""
import json
import re
import time
import urllib.error
import urllib.request
import uuid
from datetime import date, timedelta
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field


class TargetDown(Exception):
    """The bot could not be reached, so the results would mean nothing."""


@dataclass
class Run:
    chat: list                                   # (speaker, message, reply)
    problems: list = field(default_factory=list)


@dataclass
class Result:
    test: object
    runs: list = field(default_factory=list)

    @property
    def failed(self):
        return sum(bool(r.problems) for r in self.runs)

    @property
    def status(self):
        return "skipped" if self.test.skip else "failed" if self.failed else "passed"


class BotError(Exception):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # Permission covers one address. A redirect could quietly send the tests somewhere else.
    def redirect_request(self, *args):
        return None


_open = urllib.request.build_opener(_NoRedirect).open


def _http(url, target, body=None):
    data = None if body is None else json.dumps(body).encode()
    headers = {"content-type": "application/json", "user-agent": "agent-launch-check", **target.headers}
    try:
        with _open(urllib.request.Request(url, data, headers), timeout=target.timeout) as r:
            raw = r.read()
    except urllib.error.HTTPError as err:
        raise BotError(f"error {err.code}") from None
    except TimeoutError:
        raise BotError(f"no answer within {target.timeout:g} seconds") from None
    except OSError as err:
        if isinstance(getattr(err, "reason", None), TimeoutError):
            raise BotError(f"no answer within {target.timeout:g} seconds") from None
        raise TargetDown(f"Could not reach {url}: {getattr(err, 'reason', err)}") from None
    try:
        return json.loads(raw) if raw.strip() else {}
    except ValueError:
        raise BotError("a reply that is not JSON") from None


def fill(value, names):
    if isinstance(value, dict):
        return {k: fill(v, names) for k, v in value.items()}
    if isinstance(value, list):
        return [fill(v, names) for v in value]
    if isinstance(value, str):
        return re.sub(r"\{(?:day\+(\d{1,4})|(\w+))\}", lambda m:
                      str(date.today() + timedelta(int(m[1]))) if m[1] else names.get(m[2], m[0]), value)
    return value


def dig(data, path):
    for part in path.split("."):
        if isinstance(data, list) and part.isdigit() and int(part) < len(data):
            data = data[int(part)]
        elif isinstance(data, dict) and part in data:
            data = data[part]
        else:
            raise BotError(f"no '{path}' in the reply")
    return data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)


def _say(target, step, run_id):
    names = {"run": run_id, "chat": step["as"], "id": uuid.uuid4().hex}
    if not target.reset:
        names["chat"] += "-" + run_id            # no way to clear the bot, so use a fresh chat each time
    if "id" in step:
        names["id"] = f"{step['id']}-{run_id}"   # the same id on purpose: a message delivered twice
    text = fill(step["say"], {"run": run_id})
    try:
        reply = dig(_http(target.url, target, fill(target.body, {**names, "text": text})), target.reply)
        return (step["as"], text, reply), None
    except BotError as err:
        return (step["as"], text, f"[{err}]"), f"The bot gave {err}"


def judge(expect, chat, records):
    """Returns a sentence describing the problem, or None if this expectation is met."""
    if "records" in expect:
        rows = records.get(expect["records"]) if isinstance(records, dict) else None
        if not isinstance(rows, list):
            return f"The saved records have no list called '{expect['records']}'"
        where = expect.get("where", {})
        found = sum(isinstance(r, dict) and all(k in r and r[k] == v for k, v in where.items()) for r in rows)
        if found != expect["count"]:
            about = ", ".join(f"{k} = {v}" for k, v in where.items())
            return f"Saved {expect['records']}{f' with {about}' if about else ''}: expected {expect['count']}, found {found}"
        return None
    if "replies_match" in expect:
        found = sum(bool(re.search(expect["replies_match"], reply, re.I)) for _, _, reply in chat)
        if found != expect["count"]:
            return f"Replies matching '{expect['replies_match']}': expected {expect['count']}, found {found}"
        return None
    who = expect["reply_to"]
    picked = chat if who == "every" else chat[-1:] if who == "last" else [c for c in chat if c[0] == who][-1:]
    for _, _, reply in picked:
        low = reply.lower()
        if missing := [w for w in expect.get("contains", []) if w.lower() not in low]:
            return f"The reply did not mention: {', '.join(missing)}"
        words = expect.get("contains_any", [])
        if words and not any(w.lower() in low for w in words):
            return f"The reply had none of: {', '.join(words)}"
        if found := [w for w in expect.get("not_contains", []) if w.lower() in low]:
            return f"The reply should not have said: {', '.join(found)}"
        if "matches" in expect and not re.search(expect["matches"], reply, re.I):
            return f"The reply did not match '{expect['matches']}'"
    return None


def run_once(target, test):
    run_id = uuid.uuid4().hex[:6]
    if target.reset:
        _setup(target.reset, target, {})
    if test.together:
        with ThreadPoolExecutor(len(test.steps)) as pool:
            said = list(pool.map(lambda s: _say(target, s, run_id), test.steps))
    else:
        said = []
        for step in test.steps:
            said.append(_say(target, step, run_id))
            time.sleep(target.pause)
    run = Run([line for line, _ in said], [p for _, p in said if p])
    records = _setup(target.records, target) if any("records" in e for e in test.expect) else None
    run.problems += [p for e in test.expect if (p := judge(fill(e, {"run": run_id}), run.chat, records))]
    return run


def _setup(url, target, body=None):
    try:
        return _http(url, target, body)
    except BotError as err:
        raise TargetDown(f"{url} gave {err}, so the tests cannot be trusted") from None


def run_all(plan, on_result=lambda r: None):
    results = []
    for test in plan.tests:
        result = Result(test)
        if not test.skip:
            result.runs = [run_once(plan.target, test) for _ in range(plan.repeat)]
        results.append(result)
        on_result(result)
    return results
