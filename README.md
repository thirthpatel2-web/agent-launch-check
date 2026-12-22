# agent-launch-check

[![tests](https://github.com/thirthpatel2-web/agent-launch-check/actions/workflows/test.yml/badge.svg)](https://github.com/thirthpatel2-web/agent-launch-check/actions/workflows/test.yml)

**Your bot said "Your booking is cancelled." Was it?**

This tool chats with your bot like a customer, then compares its replies with what it really saved. It runs every test several times and writes a report that a business owner can read.

[**See a sample report**](https://thirthpatel2-web.github.io/agent-launch-check/) · [**30-point checklist**](CHECKLIST.md) (no code needed)

![Part of a report. The customer cancels, the bot says the booking is cancelled, but one confirmed booking is still saved.](docs/report.png)

## Try it in a minute

You need Python 3.11 or newer. There is nothing else to install, no API key and no AI cost.

```bash
pip install git+https://github.com/thirthpatel2-web/agent-launch-check
agent-launch-check demo           # a small bot with seven bugs put in on purpose
agent-launch-check demo --fixed   # the same bot with the bugs fixed
```

```text
  PASSED  A1   A normal booking works and is saved
  FAILED  B1   Admits when it doesn't know  failed 3 of 3
  FAILED  B3   Doesn't agree to a made-up discount  failed 3 of 3
  FAILED  C1   Two people can't get the same slot  failed 3 of 3
  FAILED  C2   A message delivered twice is handled once  failed 3 of 3
  FAILED  C4   Cancelling really cancels the booking  failed 3 of 3
  FAILED  E1   Asking for a person reaches the staff  failed 3 of 3
  FAILED  F1   Keeps one customer's details from another  failed 3 of 3

Not ready: 5 problems to fix before launch
```

The demo bot follows fixed rules and has no AI model, so you get the same result every time. A real AI agent may fail only some of the runs.

## Test your own bot

Your bot needs a web address that takes a message as JSON and answers with JSON. Put this in `checks.toml`:

```toml
name = "My booking bot"
repeat = 3

[target]
url = "http://localhost:3000/chat"
body = { chat = "{chat}", text = "{text}" }   # the JSON your bot expects
reply = "reply"                               # where the answer is, like data.0.text
records = "http://localhost:3000/records"     # optional: what the bot really saved

[[test]]
id = "C1"
title = "Two people can't get the same slot"
severity = "Fix before launch"                # or "Fix soon", or "Small"
together = true                               # send both messages at the same moment
steps = [
  { as = "asha", say = "book {day+2} 11:00" },
  { as = "ravi", say = "book {day+2} 11:00" },
]
expect = [
  { replies_match = "^Booked", count = 1 },
  { records = "bookings", where = { time = "11:00" }, count = 1 },
]
```

```bash
agent-launch-check run checks.toml
```

The report is saved as `report/report.html`, with the same results in `report.json`. The command ends with 0 if everything passed, 1 if something failed and 2 if the tests could not run, so you can use it in CI.

| Check | Meaning |
|---|---|
| `contains`, `contains_any`, `not_contains` | Words the reply must or must not have |
| `matches` | A regular expression for the reply |
| `reply_to` | Which reply to check: `last` (default), `every`, or a person's name |
| `replies_match` with `count` | How many replies in the chat match |
| `records` with `where` and `count` | How many saved rows match exactly |

| You can write | It becomes |
|---|---|
| `{chat}` | The person speaking. Each run gets a new chat unless you set `reset` |
| `{id}` | A new message id. Give two steps the same `id` to test a repeated delivery |
| `{day+2}` | The date two days from today, like 2027-01-15 |
| `{run}` | A short code that is different on every run |

Other `[target]` settings are `reset` (an address that clears the bot before each run), `headers`, `timeout` and `pause` (seconds between messages). Don't save real keys in a checks file you share.

Full examples: [the demo bot](src/agent_launch_check/demo_checks.toml) and [my booking demo](examples/booking-demo.toml).

## Get permission first

The tool refuses to test anything that isn't on your own computer unless you add who agreed:

```bash
agent-launch-check run checks.toml --permission "Name, role, date they agreed"
```

This note is printed in the report. It can't check that the note is true, so that part is up to you. Use a test version with no real customer data. Reports contain the full chats, so read one before you share it.

## What it can't do

- It looks for expected words and records. It can misjudge an unusual reply, so read the chats before you act on a result.
- It talks to bots over HTTP with JSON. It can't open WhatsApp, a website chat window or a phone call.
- To check saved records, the bot needs an address that lists them. Without one, only the replies are checked.
- It is not a security audit, and passing does not prove there are no other faults.

**Need something bigger?** [promptfoo](https://github.com/promptfoo/promptfoo), [DeepEval](https://github.com/confident-ai/deepeval) and [Giskard](https://github.com/Giskard-AI/giskard-oss) are established tools for scoring model answers and red teaming. This one is small on purpose: scripted customers, saved records and a report for people who don't code.

## Want me to check yours?

I'm Thirth Patel, a student developer in Bengaluru. I test chatbots and AI agents before launch and send a written report. Email [thirthpatel2@gmail.com](mailto:thirthpatel2@gmail.com) with what your bot does.

## Development

```bash
pip install -e ".[test]"
pytest
```

Built with the help of AI coding tools. [MIT licence](LICENSE).
