import argparse
import sys
import threading
from datetime import datetime
from importlib.resources import files
from pathlib import Path
from urllib.parse import urlsplit

from . import __version__, demo, plan, report, runner

LOCAL = {"localhost", "127.0.0.1", "::1"}


def _run(args):
    checks = plan.load(args.checks)
    t = checks.target
    hosts = {urlsplit(u).hostname for u in (t.url, t.reset, t.records) if u}
    if not hosts <= LOCAL and not (args.permission or "").strip():
        raise plan.PlanError(
            f"{', '.join(sorted(h for h in hosts - LOCAL if h))} is not on this computer. Test it only if its owner agreed in writing, then add\n"
            '  --permission "Name, role, date they agreed"\nThis goes in the report. Use a test version with no real customer data.')
    return _report(checks, args.out, args.permission)


def _report(checks, out, permission=None):
    print(f"{checks.name}: {len(checks.tests)} tests, {checks.repeat} runs each\n")

    def show(r):
        note = f"  failed {r.failed} of {len(r.runs)}" if r.failed else f"  {r.test.skip}" if r.test.skip else ""
        print(f"  {r.status.upper():8}{r.test.id:5}{r.test.title}{note}")

    results = runner.run_all(checks, show)
    info = {"date": datetime.now().astimezone().strftime("%d %B %Y, %H:%M %z"),
            "target": urlsplit(checks.target.url).netloc.rsplit("@", 1)[-1], "permission": permission}
    folder = Path(out)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "report.html").write_text(report.as_html(checks, results, info), "utf-8")
    (folder / "report.json").write_text(report.as_json(checks, results, info), "utf-8")
    print(f"\n{report.summary(results)[0]}\nReport: {folder / 'report.html'}")
    return 1 if any(r.failed for r in results) else 0


def _demo(args):
    checks = plan.load(files(__package__) / "demo_checks.toml")
    server = demo.serve(0, args.fixed)
    port = str(server.server_port)
    t = checks.target
    t.url, t.reset, t.records = (u.replace("8765", port) for u in (t.url, t.reset, t.records))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        return _report(checks, args.out)
    finally:
        server.shutdown()
        server.server_close()


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace") if hasattr(stream, "reconfigure") else None
    p = argparse.ArgumentParser(prog="agent-launch-check", description="Test a chatbot or AI agent before launch.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(required=True)
    r = sub.add_parser("run", help="run a checks file against your bot")
    r.add_argument("checks")
    r.add_argument("--permission", help="who allowed this test, and when (needed for anything not on this computer)")
    r.set_defaults(go=_run)
    d = sub.add_parser("demo", help="try it on a small bot with bugs put in on purpose")
    d.add_argument("--fixed", action="store_true", help="use the version with the bugs fixed")
    d.set_defaults(go=_demo)
    for s in (r, d):
        s.add_argument("--out", default="report", help="folder for the report (default: report)")
    args = p.parse_args(argv)
    try:
        return args.go(args)
    except (plan.PlanError, runner.TargetDown) as err:
        print(err, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
