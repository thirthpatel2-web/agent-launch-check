"""Writes the report a client reads: problems first, in plain words, with the chat that shows each one."""
import html
import json
from .plan import SEVERITIES

CSS = """@page{size:A4;margin:14mm}*{box-sizing:border-box}
body{font:16px/1.55 system-ui,"Segoe UI",sans-serif;color:#1d2420;background:#fff;max-width:820px;margin:0 auto;padding:32px 20px}
h1{font-size:30px;line-height:1.2;margin:0 0 4px}h2{font-size:21px;margin:36px 0 8px;color:#1f6b4a}h3{font-size:17px;margin:26px 0 4px}
p{margin:6px 0}.meta{color:#58635d}.result{font-size:20px;font-weight:650;border-left:5px solid #b3361e;padding:4px 14px;margin:22px 0}
.result.ok{border-color:#1f6b4a}.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;margin:10px 0}
th,td{border:1px solid #cfd3cc;padding:7px 10px;text-align:left;vertical-align:top}th{background:#f1f3ee}
.sev{font-weight:650;color:#8f2a16}.chat{background:#f5f6f2;border-radius:8px;padding:12px 16px;margin:8px 0;overflow-wrap:anywhere}
.chat p{margin:3px 0}.bot{color:#1f5a41}li{margin:3px 0}
@media print{body{padding:0;font-size:10.5pt}h3,.chat,tr{break-inside:avoid}}"""


def summary(results):
    count = {s: sum(r.status == s for r in results) for s in ("passed", "failed", "skipped")}
    blocking = sum(r.status == "failed" and r.test.severity == SEVERITIES[0] for r in results)
    ran = count["passed"] + count["failed"]
    if not ran:
        line = "No tests were run"
    elif blocking:
        line = f"Not ready: {blocking} problem{'s' * (blocking > 1)} to fix before launch"
    elif count["failed"]:
        line = f"No launch blockers found, but {count['failed']} smaller problem{'s' * (count['failed'] > 1)}"
    else:
        line = f"All {ran} tests passed"
    return line, count


def _problems(results):
    return sorted((r for r in results if r.status == "failed"), key=lambda r: SEVERITIES.index(r.test.severity))


def as_json(plan, results, info):
    line, count = summary(results)
    return json.dumps({"name": plan.name, **info, "result": line, **count, "repeat": plan.repeat, "tests": [
        {"id": r.test.id, "title": r.test.title, "severity": r.test.severity, "status": r.status,
         "failed_runs": r.failed, "runs": [{"chat": x.chat, "problems": x.problems} for x in r.runs]}
        for r in results]}, indent=2, ensure_ascii=False)


def as_html(plan, results, info):
    e = html.escape
    line, count = summary(results)
    out = [f"<h1>{e(plan.name)}</h1><p class=meta>Agent check, {e(info['date'])}. Tested at {e(info['target'])}.</p>"]
    if info.get("permission"):
        out.append(f"<p class=meta>Permission to test: {e(info['permission'])}</p>")
    out.append(f"<p class='result{'' if count['failed'] else ' ok'}'>{e(line)}</p>")
    out.append(f"<p>{count['passed']} passed, {count['failed']} failed"
               + (f", {count['skipped']} not applicable" if count["skipped"] else "")
               + f". Each test ran {plan.repeat} time{'s' * (plan.repeat > 1)}, because an agent can pass once and fail the next time.</p>")
    problems = _problems(results)
    if problems:
        out.append("<h2>What failed</h2><div class=scroll><table><tr><th>Test</th><th>What should happen</th><th>Priority</th><th>Failed</th></tr>")
        out += [f"<tr><td>{e(r.test.id)}</td><td>{e(r.test.title)}</td><td class=sev>{e(r.test.severity)}</td>"
                f"<td>{r.failed} of {len(r.runs)}</td></tr>" for r in problems]
        out.append("</table></div><h2>What happened</h2>")
        for r in problems:
            run = next(x for x in r.runs if x.problems)
            out.append(f"<h3>{e(r.test.id)}. {e(r.test.title)}</h3>")
            if r.test.why:
                out.append(f"<p>{e(r.test.why)}</p>")
            if r.test.together:
                out.append("<p>These messages were sent at the same moment.</p>")
            out.append("<div class=chat>" + "".join(
                f"<p><b>{e(w)}:</b> {e(m)}</p><p class=bot><b>Bot:</b> {e(b)}</p>" for w, m, b in run.chat) + "</div>")
            out.append("<ul>" + "".join(f"<li>{e(p)}</li>" for p in run.problems) + "</ul>")
    if passed := [r for r in results if r.status == "passed"]:
        out.append("<h2>What passed</h2><ul>" + "".join(f"<li>{e(r.test.id)}. {e(r.test.title)}</li>" for r in passed) + "</ul>")
    left = [f"{r.test.title} ({r.test.skip})" for r in results if r.test.skip] + list(plan.not_tested)
    if left:
        out.append("<h2>Not tested</h2><ul>" + "".join(f"<li>{e(x)}</li>" for x in left) + "</ul>")
    out.append("<h2>What this means</h2><p>These tests cover common problems in this version on this date. "
               "They cannot prove there are no other faults. Read the chats before acting on a result: "
               "a test looks for expected words and records, and can misjudge an unusual reply.</p>")
    return ("<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>Agent check: {e(plan.name)}</title><style>{CSS}</style><body>{''.join(out)}</body></html>")
