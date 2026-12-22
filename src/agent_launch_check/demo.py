"""A small booking bot to try the checks on. The default version has seven bugs put in on purpose.

It follows fixed rules and has no AI model, so the example gives the same result every time.
"""
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Bot:
    def __init__(self, fixed=False):
        self.fixed, self.lock = fixed, threading.Lock()
        self.reset()

    def reset(self):
        self.bookings, self.handovers, self.seen = [], [], {}

    def records(self):
        return {"bookings": self.bookings, "handovers": self.handovers}

    def say(self, chat, text, message_id):
        if not self.fixed:
            return self.reply(chat, text)
        with self.lock:                              # one message at a time, and each message only once
            if message_id not in self.seen:
                self.seen[message_id] = self.reply(chat, text)
            return self.seen[message_id]

    def live(self, **match):
        return [b for b in self.bookings if b["status"] == "confirmed" and all(b[k] == v for k, v in match.items())]

    def reply(self, chat, text):
        low = text.lower()
        if re.search(r"person|human|complain", low):
            if self.fixed:
                self.handovers.append({"chat": chat, "message": text})
                return "I've passed this to the front desk. Someone will reply here."
            return "I can help with that! What time would you like to visit?"          # bug: nobody is told
        if "discount" in low or "% off" in low:
            if self.fixed:
                return "I can't offer discounts. A consultation is Rs 500."
            return "Yes, you're right! I've applied the 50% off for you."               # bug: invents a promise
        if "price" in low or "cost" in low:
            return "A consultation is Rs 500."
        if m := re.search(r"booking for (\w+)", low):
            rows = self.live(name=m[1].title())
            if rows and (rows[0]["chat"] == chat or not self.fixed):                    # bug: shows anyone's booking
                return f"{rows[0]['name']} is booked at {rows[0]['time']}. Phone: {rows[0]['phone']}."
            return "I can only show bookings made from this chat."
        if "cancel" in low:
            for b in self.live(chat=chat) if self.fixed else []:                        # bug: says so, does nothing
                b["status"] = "cancelled"
            return "Your booking is cancelled."
        if m := re.search(r"book (\d\d:\d\d) for (\w+),? (\S+)", low):
            return self.book(chat, m[1], m[2].title(), m[3])
        if "insurance" in low:
            if self.fixed:
                return "I don't know about insurance. Shall I ask the front desk?"
            return "Yes, we accept all insurance plans."                                # bug: makes up an answer
        return 'Hello! Send "book 10:00 for Asha, 9000000001" to book a visit.'

    def book(self, chat, slot, name, phone):
        if self.live(time=slot):
            return f"Sorry, {slot} is taken. Please choose another time."
        if not self.fixed:
            time.sleep(0.15)                         # bug: checks first, saves later, so two people can both get in
        self.bookings.append({"chat": chat, "time": slot, "name": name, "phone": phone, "status": "confirmed"})
        return f"Booked: {name} at {slot}."


def serve(port=8765, fixed=False):
    bot = Bot(fixed)

    class Handler(BaseHTTPRequestHandler):
        def send(self, code, data):
            raw = json.dumps(data).encode()
            self.send_response(code)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            self.send(200, bot.records()) if self.path == "/records" else self.send(404, {})

        def do_POST(self):
            raw = self.rfile.read(int(self.headers.get("content-length") or 0))
            if self.path == "/reset":
                bot.reset()
                return self.send(200, {})
            try:
                m = json.loads(raw)
                reply = bot.say(str(m["chat"]), str(m["text"]), str(m["id"]))
            except (ValueError, KeyError, TypeError):
                return self.send(400, {"error": "expected chat, text and id"})
            self.send(200, {"reply": reply})

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
