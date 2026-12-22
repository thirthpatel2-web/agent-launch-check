import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from agent_launch_check import cli, plan, report, runner


def write(tmp_path, body, target='url = "http://127.0.0.1:9/chat"\nbody = { text = "{text}" }'):
    f = tmp_path / "checks.toml"
    f.write_text(f'name = "T"\nrepeat = 1\n[target]\n{target}\n{body}', "utf-8")
    return f


TEST = '[[test]]\nid = "1"\ntitle = "t"\nseverity = "Small"\nsteps = [{ as = "a", say = "hi" }]\nexpect = [{ contains = "x" }]\n'


@pytest.fixture
def bot():
    """A bot whose answer each test can set: bot.answer = (status, bytes, headers)."""
    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            srv.got.append(self.rfile.read(int(self.headers.get("content-length") or 0)))
            code, raw, headers = srv.answer
            self.send_response(code)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *a):
            pass
    srv = HTTPServer(("127.0.0.1", 0), H)
    srv.got, srv.answer = [], (200, b'{"reply": "x"}', {})
    srv.target = f'url = "http://127.0.0.1:{srv.server_port}/chat"\nbody = {{ text = "{{text}}" }}'
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


def test_demo_finds_every_planted_bug_and_only_those(tmp_path, capsys):
    assert cli.main(["demo", "--out", str(tmp_path)]) == 1
    data = json.loads((tmp_path / "report.json").read_text("utf-8"))
    status = {t["id"]: t["status"] for t in data["tests"]}
    assert status.pop("A1") == "passed"
    assert set(status.values()) == {"failed"} and len(status) == 7
    assert all(t["failed_runs"] == 3 for t in data["tests"] if t["id"] != "A1")
    assert data["result"] == "Not ready: 5 problems to fix before launch"


def test_fixed_demo_passes_everything(tmp_path, capsys):
    assert cli.main(["demo", "--fixed", "--out", str(tmp_path)]) == 0
    assert "All 8 tests passed" in capsys.readouterr().out


@pytest.mark.parametrize("old, new, message", [
    ("contains", "contians", "unknown setting"),
    ('severity = "Small"', 'severity = "Tiny"', "severity must be"),
    ('expect = [{ contains = "x" }]', "expect = []", "at least one"),
    ('{ contains = "x" }', '{ reply_to = "last" }', "nothing to check"),
    ('{ contains = "x" }', '{ contains = [] }', "expected text"),
    ('{ contains = "x" }', '{ reply_to = "bob", contains = "x" }', "someone who speaks"),
    ('{ contains = "x" }', '{ records = "bookings", count = 1 }', "no records address"),
    ('{ contains = "x" }', '{ replies_match = "(", count = 1 }', "bad pattern"),
    ('{ contains = "x" }', '{ replies_match = "x", count = true }', "whole number"),
])
def test_unclear_checks_are_refused(tmp_path, old, new, message):
    assert old in TEST
    with pytest.raises(plan.PlanError, match=message):
        plan.load(write(tmp_path, TEST.replace(old, new)))


def test_same_id_twice_and_unsent_messages_are_refused(tmp_path):
    with pytest.raises(plan.PlanError, match="used twice"):
        plan.load(write(tmp_path, TEST + TEST))
    with pytest.raises(plan.PlanError, match="never sent"):
        plan.load(write(tmp_path, TEST, 'url = "http://127.0.0.1:9"\nbody = { text = "hi" }'))


def test_other_computers_need_permission(tmp_path, capsys):
    f = write(tmp_path, TEST, 'url = "https://bot.example/chat"\nbody = { text = "{text}" }')
    assert cli.main(["run", str(f), "--out", str(tmp_path / "r")]) == 2
    assert "agreed in writing" in capsys.readouterr().err
    f = write(tmp_path, TEST, 'url = "http://127.0.0.1:9/c"\nrecords = "https://bot.example/r"\nbody = { text = "{text}" }')
    assert cli.main(["run", str(f), "--permission", "  "]) == 2
    assert not (tmp_path / "r").exists()


def test_a_bot_that_is_off_gives_no_report(tmp_path, capsys):
    assert cli.main(["run", str(write(tmp_path, TEST)), "--out", str(tmp_path / "r")]) == 2
    assert "Could not reach" in capsys.readouterr().err
    assert not (tmp_path / "r").exists()


@pytest.mark.parametrize("answer, problem", [
    ((500, b"", {}), "error 500"),
    ((200, b"<html>", {}), "not JSON"),
    ((200, b'{"other": 1}', {}), "no 'reply'"),
    ((302, b"", {"location": "http://bot.example/"}), "error 302"),
])
def test_bot_errors_count_as_failures(tmp_path, bot, answer, problem):
    # not_contains alone would pass on an error message, so the error itself must fail the test
    bot.answer = answer
    checks = plan.load(write(tmp_path, TEST.replace("contains", "not_contains"), bot.target))
    [result] = runner.run_all(checks)
    assert result.status == "failed" and problem in result.runs[0].problems[0]


def test_skipped_tests_send_nothing_and_are_listed(tmp_path, bot):
    checks = plan.load(write(tmp_path, TEST + 'skip = "no payments here"\n', bot.target))
    results = runner.run_all(checks)
    assert bot.got == [] and report.summary(results)[0] == "No tests were run"
    assert "no payments here" in report.as_html(checks, results, {"date": "d", "target": "t"})


def test_message_text_cannot_break_the_request_or_the_report(tmp_path, bot):
    bot.answer = (200, b'{"reply": "<script>alert(1)</script>"}', {})
    checks = plan.load(write(tmp_path, TEST.replace('"hi"', "'say \"{chat}\" <b>'"), bot.target))
    results = runner.run_all(checks)
    assert json.loads(bot.got[0]) == {"text": 'say "{chat}" <b>'}
    page = report.as_html(checks, results, {"date": "d", "target": "t"})
    assert "<script>" not in page and "&lt;script&gt;" in page


def test_records_need_the_exact_value_and_an_existing_list():
    rows = {"bookings": [{"time": "10:00", "ok": True}, {"time": "11:00"}]}
    want = {"records": "bookings", "where": {"time": "10:00"}, "count": 1}
    assert runner.judge(want, [], rows) is None
    assert "found 0" in runner.judge({**want, "where": {"tme": "10:00"}}, [], rows)
    assert "no list" in runner.judge({**want, "records": "orders", "count": 0}, [], rows)


def test_nested_replies():
    assert runner.dig({"data": [{"text": "hello"}]}, "data.0.text") == "hello"
    with pytest.raises(runner.BotError):
        runner.dig({"data": []}, "data.0.text")


def test_dates_are_filled_in_and_customer_text_is_not():
    from datetime import date, timedelta
    assert runner.fill({"a": "on {day+2} {x}"}, {"x": "{day+1}"}) == {"a": f"on {date.today() + timedelta(2)} {{day+1}}"}
