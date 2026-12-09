import json
import math
import os
import queue
import random
import re
import threading
import urllib.error
import urllib.request
from collections import Counter

import tkinter as tk
from tkinter import ttk, messagebox, filedialog


# ===== Gemini settings=====
GEMINI_API_KEY = "input api key"
GEMINI_MODEL = "gemini-3.5-flash-lite"  # Other models: "gemini-3.5-flash-lite", "gemini-3.6-flash"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

BATCH_SIZE = 100               # How many processes we ask Gemini for in one request
MAX_TRIES = 3                  # How many times we try again if Gemini answer is bad
TOP_K = 3                      # How many knowledge pieces RAG puts in the prompt
KNOWLEDGE_FOLDER = "knowledge" # Put your own .txt notes here, RAG will read them too
SEPARATOR = " "                # Space between numbers in input.txt

SCENARIOS = ["Mixed workload", "Heavy load", "Light load", "Round Robin test", "Random"]


def getKey():
    # Remove spaces, quotes and new lines that came with copy-paste
    return GEMINI_API_KEY.strip().strip('"').strip("'").strip()


def keyIsSet():
    key = getKey()
    return key != "" and key != "PASTE_YOUR_GEMINI_API_KEY_HERE"


# ===================== RAG part =====================

# Knowledge the program always has
BUILT_IN_KNOWLEDGE = [
    ("File format",
     "The input file starts with one line: the number of processes. Then one line per process: "
     "process_number arrival_time cpu_time. All values are integers. No other text."),
    ("Arrival order",
     "Processes are listed in arrival order. Arrival time never goes down. Two processes can "
     "arrive at the same time. The first process arrives at time 0."),
    ("CPU time",
     "CPU time (burst) is a positive integer, at least 1. Short jobs are 1 to 10, medium jobs "
     "10 to 50, long jobs 50 to 200 time units."),
    ("Mixed workload",
     "Mostly short jobs and some long jobs. Good to test SRTN preemption, "
     "because short jobs arrive while a long job is running."),
    ("Heavy load",
     "Processes arrive faster than the CPU can finish them. Gaps between arrivals "
     "are small, 0 to 3. The ready queue grows and CPU efficiency is near 100%."),
    ("Light load",
     "Big gaps between arrivals, often bigger than the CPU time. The CPU is often "
     "idle, so CPU efficiency is lower than 100%."),
    ("Round Robin test",
     "With quantum 10, 50 and 100: use CPU times both smaller and bigger than "
     "these quantums, for example from 5 to 150."),
    ("Random",
     "Arrival gaps and CPU times are spread evenly inside the given ranges."),
]


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def loadKnowledge():
    docs = list(BUILT_IN_KNOWLEDGE)
    if os.path.isdir(KNOWLEDGE_FOLDER):
        for name in sorted(os.listdir(KNOWLEDGE_FOLDER)):
            if name.lower().endswith(".txt"):
                path = os.path.join(KNOWLEDGE_FOLDER, name)
                with open(path, encoding="utf-8", errors="ignore") as f:
                    text = f.read()
                # Every paragraph is one piece of knowledge
                for part in re.split(r"\n\s*\n", text):
                    if part.strip():
                        docs.append((name, part.strip()))
    return docs


class SimpleRAG:
    # Finds the knowledge pieces that are most similar to the question (TF-IDF)
    def __init__(self, docs):
        self.docs = docs
        self.doc_words = [Counter(words(title + " " + text)) for title, text in docs]
        count = len(docs)
        seen = Counter()
        for c in self.doc_words:
            seen.update(c.keys())
        self.idf = {w: math.log((count + 1) / (seen[w] + 1)) + 1 for w in seen}

    def vector(self, counts):
        return {w: n * self.idf.get(w, 0) for w, n in counts.items()}

    def search(self, question, k):
        q = self.vector(Counter(words(question)))
        q_len = math.sqrt(sum(v * v for v in q.values())) or 1
        scores = []
        for i, counts in enumerate(self.doc_words):
            d = self.vector(counts)
            d_len = math.sqrt(sum(v * v for v in d.values())) or 1
            dot = sum(q[w] * d.get(w, 0) for w in q)
            scores.append((dot / (q_len * d_len), i))
        scores.sort(reverse=True)
        return [self.docs[i] for score, i in scores[:k] if score > 0]


# ===================== Gemini part =====================

def askGemini(prompt):
    url = GEMINI_URL.format(model=GEMINI_MODEL)
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.7},
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": getKey()},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(explainError(e.code, e.read().decode("utf-8", "ignore")))
    except urllib.error.URLError as e:
        reason = str(e.reason)
        if "CERTIFICATE" in reason.upper():
            raise RuntimeError("SSL certificate problem.\n"
                               "On Mac: open the Python folder in Applications and run "
                               "'Install Certificates.command', then try again.\n\n" + reason)
        raise RuntimeError("No connection to Gemini. Check the internet.\n\n" + reason)
    except TimeoutError:
        raise RuntimeError("Gemini did not answer in time. Try again, or make 'BATCH_SIZE' smaller.")

    # Gemini can block the question
    if "promptFeedback" in data and data["promptFeedback"].get("blockReason"):
        raise RuntimeError("Gemini blocked the question: " + data["promptFeedback"]["blockReason"])

    # Take the text from all parts (skip the "thinking" parts)
    text = ""
    candidates = data.get("candidates", [])
    if candidates:
        for part in candidates[0].get("content", {}).get("parts", []):
            if "text" in part and not part.get("thought"):
                text += part["text"]
    if text.strip() == "":
        reason = candidates[0].get("finishReason", "unknown") if candidates else "no candidates"
        raise RuntimeError("Gemini gave an empty answer (reason: " + reason + ")")
    return text


def explainError(code, body):
    # Get Google's message from the JSON answer
    message = body
    try:
        message = json.loads(body)["error"]["message"]
    except (ValueError, KeyError, TypeError):
        pass

    if code == 400 and "API key" in message:
        tip = "The API key is wrong. Copy it again from Google AI Studio."
    elif code == 400:
        tip = "Gemini did not accept the request."
    elif code == 401:
        tip = ("Google did not accept this key. Make a NEW key in Google AI Studio, "
               "do not rename it, and paste it again.")
    elif code == 403:
        tip = "This key is not allowed to use Gemini. Check the key or make a new one in Google AI Studio."
    elif code == 404:
        tip = "Model '" + GEMINI_MODEL + "' was not found. Change GEMINI_MODEL at the top of the file."
    elif code == 429:
        tip = "Too many requests or no free quota left. Wait a minute and try again."
    elif code >= 500:
        tip = "Google server problem. Try again later."
    else:
        tip = "Unknown problem."
    return "Gemini error " + str(code) + ": " + tip + "\n\nGoogle says: " + message


def testGemini():
    # Small question to check the key and the model
    answer = askGemini("Answer with one word: OK")
    return answer.strip()[:100]


def makePrompt(knowledge, count, first_number, start_arrival, s):
    lines = ["You make test data for a CPU scheduling simulator.", "", "Use this knowledge:"]
    for i, (title, text) in enumerate(knowledge, 1):
        lines.append("[" + str(i) + "] " + title + ": " + text)
    lines += [
        "",
        "Task: make " + str(count) + " processes, numbers " + str(first_number)
        + " to " + str(first_number + count - 1) + ".",
        "Arrival times start at " + str(start_arrival) + " or later and never go down.",
        "Gap between two arrivals: 0 to " + str(s["max_gap"]) + ".",
        "CPU time: " + str(s["cpu_min"]) + " to " + str(s["cpu_max"]) + ".",
        "Scenario: " + s["scenario"] + ".",
    ]
    if s["notes"]:
        lines.append("User notes: " + s["notes"])
    lines += [
        "",
        "Answer ONLY with " + str(count) + " lines. Each line: process_number arrival_time cpu_time",
        "No title, no explanation, no code block.",
    ]
    return "\n".join(lines)


def readGeminiLines(text):
    # Take only lines with 3 numbers, skip everything else
    rows = []
    for line in text.splitlines():
        m = re.match(r"^\s*(\d+)[\s,]+(\d+)[\s,]+(\d+)\s*$", line)
        if m:
            rows.append((int(m.group(2)), int(m.group(3))))  # (arrival, cpu)
    return rows


def randomBatch(count, start_arrival, s):
    # Test mode only: random numbers instead of Gemini
    rows = []
    t = start_arrival
    for i in range(count):
        if i > 0 or start_arrival > 0:
            t += random.randint(0, s["max_gap"])
        rows.append((t, random.randint(s["cpu_min"], s["cpu_max"])))
    return rows


def makeAllProcesses(s, rag, send):
    # Runs in a second thread, sends messages to the window with send()
    question = s["scenario"] + " " + s["notes"] + " cpu time arrival processes"
    knowledge = rag.search(question, TOP_K)
    send("log", "RAG picked: " + ", ".join(title for title, text in knowledge))

    total = s["count"]
    processes = []  # (arrival, cpu)
    last_arrival = 0
    while len(processes) < total:
        count = min(BATCH_SIZE, total - len(processes))
        first_number = len(processes) + 1

        if s["test_mode"]:
            batch = randomBatch(count, last_arrival, s)
        else:
            batch = []
            for attempt in range(1, MAX_TRIES + 1):
                send("log", "Asking Gemini for processes " + str(first_number) + " to "
                     + str(first_number + count - 1) + " (try " + str(attempt) + ")")
                prompt = makePrompt(knowledge, count, first_number, last_arrival, s)
                batch = readGeminiLines(askGemini(prompt))[:count]
                if batch:
                    break
            if not batch:
                raise RuntimeError("Gemini did not give any usable lines")

        # Make the data correct: sorted, arrival never goes down, cpu at least 1
        batch.sort(key=lambda row: row[0])
        for arrival, cpu in batch:
            arrival = max(arrival, last_arrival)
            if not processes:
                arrival = 0
            processes.append((arrival, max(1, cpu)))
            last_arrival = arrival

        send("progress", len(processes) * 100 / total)

    return processes


def saveInputFile(path, processes):
    with open(path, "w", encoding="utf-8") as f:
        f.write(str(len(processes)) + "\n")
        for number, (arrival, cpu) in enumerate(processes, 1):
            f.write(SEPARATOR.join([str(number), str(arrival), str(cpu)]) + "\n")


# ===================== Window =====================

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Input File Maker")
        self.geometry("600x500")
        self.resizable(False, False)

        self.rag = SimpleRAG(loadKnowledge())
        self.messages = queue.Queue()
        self.current = None
        self.flipping = False

        self.step_label = ttk.Label(self, font=("Segoe UI", 9))
        self.step_label.pack(anchor="e", padx=12, pady=(8, 0))
        self.stage = tk.Frame(self)
        self.stage.pack(fill="both", expand=True, padx=12, pady=8)

        self.pages = {
            "welcome": self.makeWelcomePage(),
            "settings": self.makeSettingsPage(),
            "working": self.makeWorkingPage(),
            "done": self.makeDonePage(),
        }
        self.flipTo("welcome")
        self.after(100, self.checkMessages)

    # ----- Flip animation: old page gets thin, new page gets wide -----
    def flipTo(self, name):
        if self.flipping:
            # Still flipping, try again a bit later
            self.after(50, self.flipTo, name)
            return
        self.flipping = True
        steps = 8
        old = self.current
        new = self.pages[name]
        self.step_label.config(text="Step " + str(list(self.pages).index(name) + 1) + " of 4")

        def close(i):
            if old is not None and i <= steps:
                old.place(relx=0.5, rely=0, anchor="n", relwidth=max(0.01, 1 - i / steps), relheight=1)
                self.after(15, close, i + 1)
            else:
                if old is not None:
                    old.place_forget()
                open_(1)

        def open_(i):
            new.place(relx=0.5, rely=0, anchor="n", relwidth=i / steps, relheight=1)
            new.lift()
            if i < steps:
                self.after(15, open_, i + 1)
            else:
                self.current = new
                self.flipping = False

        close(1)

    # ----- Page 1 -----
    def makeWelcomePage(self):
        page = ttk.Frame(self.stage, padding=20)
        ttk.Label(page, text="Input File Maker", font=("Segoe UI", 18, "bold")).pack(pady=(10, 5))
        ttk.Label(page, text="Makes input.txt for the CPU scheduling program.\n"
                             "Gemini makes the numbers, RAG gives it the rules.",
                  justify="center").pack(pady=10)
        # Key box: filled from the file, or the user pastes the key here
        key_row = ttk.Frame(page)
        key_row.pack(pady=(10, 0))
        ttk.Label(key_row, text="Gemini key:").pack(side="left")
        self.key_var = tk.StringVar(value=getKey() if keyIsSet() else "")
        ttk.Entry(key_row, textvariable=self.key_var, width=40, show="*").pack(side="left", padx=5)
        ttk.Label(page, text="(paste the key here, or put it in GEMINI_API_KEY at the top of the file)",
                  foreground="gray").pack()

        ttk.Label(page, text="Knowledge pieces loaded: " + str(len(self.rag.docs)),
                  foreground="gray").pack(pady=(8, 0))
        self.test_button = ttk.Button(page, text="Test Gemini", command=self.startTest)
        self.test_button.pack(pady=(12, 5))
        self.test_label = ttk.Label(page, text="", foreground="gray", wraplength=480, justify="center")
        self.test_label.pack()
        ttk.Button(page, text="Start  >", command=self.goToSettings).pack(pady=10)
        ttk.Label(page, text="Running: " + os.path.abspath(__file__), foreground="gray",
                  font=("Segoe UI", 7), wraplength=520).pack(side="bottom")
        return page

    def useKeyFromBox(self):
        # Take the key from the box and use it for Gemini
        global GEMINI_API_KEY
        if self.key_var.get().strip():
            GEMINI_API_KEY = self.key_var.get()
        return keyIsSet()

    def goToSettings(self):
        if self.useKeyFromBox():
            self.test_var.set(False)
        self.flipTo("settings")

    def startTest(self):
        if not self.useKeyFromBox():
            self.test_label.config(text="No key. Paste your key in the box above.", foreground="red")
            return
        self.test_button.config(state="disabled")
        self.test_label.config(text="Asking Gemini (" + GEMINI_MODEL + ")...", foreground="gray")

        def work():
            try:
                answer = testGemini()
                self.messages.put(("test_ok", answer))
            except Exception as e:
                self.messages.put(("test_error", str(e)))
        threading.Thread(target=work, daemon=True).start()

    # ----- Page 2 -----
    def makeSettingsPage(self):
        page = ttk.Frame(self.stage, padding=15)
        ttk.Label(page, text="Settings", font=("Segoe UI", 14, "bold")).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 10))

        self.count_var = tk.StringVar(value="20")
        self.scenario_var = tk.StringVar(value=SCENARIOS[0])
        self.gap_var = tk.StringVar(value="5")
        self.cpu_min_var = tk.StringVar(value="1")
        self.cpu_max_var = tk.StringVar(value="50")
        self.notes_var = tk.StringVar()
        self.test_var = tk.BooleanVar(value=not keyIsSet())
        self.file_var = tk.StringVar(value=os.path.abspath("input.txt"))

        fields = [
            ("Number of processes:", ttk.Spinbox(page, from_=1, to=1000000, textvariable=self.count_var, width=12)),
            ("Scenario:", ttk.Combobox(page, values=SCENARIOS, textvariable=self.scenario_var, state="readonly", width=20)),
            ("Max gap between arrivals:", ttk.Entry(page, textvariable=self.gap_var, width=12)),
            ("CPU time from:", ttk.Entry(page, textvariable=self.cpu_min_var, width=12)),
            ("CPU time to:", ttk.Entry(page, textvariable=self.cpu_max_var, width=12)),
            ("Notes for Gemini:", ttk.Entry(page, textvariable=self.notes_var, width=30)),
        ]
        for row, (text, widget) in enumerate(fields, 1):
            ttk.Label(page, text=text).grid(row=row, column=0, sticky="w", pady=4)
            widget.grid(row=row, column=1, columnspan=2, sticky="w", pady=4)

        ttk.Label(page, text="Save to:").grid(row=7, column=0, sticky="w", pady=4)
        ttk.Entry(page, textvariable=self.file_var, width=30).grid(row=7, column=1, sticky="w")
        ttk.Button(page, text="...", width=3, command=self.pickFile).grid(row=7, column=2, sticky="w", padx=4)

        ttk.Checkbutton(page, text="Test mode (random numbers, no Gemini)",
                        variable=self.test_var).grid(row=8, column=0, columnspan=3, sticky="w", pady=10)

        buttons = ttk.Frame(page)
        buttons.grid(row=9, column=0, columnspan=3, sticky="ew", pady=15)
        ttk.Button(buttons, text="<  Back", command=lambda: self.flipTo("welcome")).pack(side="left")
        ttk.Button(buttons, text="Make file  >", command=self.startWork).pack(side="right")
        return page

    def pickFile(self):
        path = filedialog.asksaveasfilename(defaultextension=".txt", initialfile="input.txt",
                                            filetypes=[("Text file", "*.txt")])
        if path:
            self.file_var.set(path)

    # ----- Page 3 -----
    def makeWorkingPage(self):
        page = ttk.Frame(self.stage, padding=15)
        ttk.Label(page, text="Working...", font=("Segoe UI", 14, "bold")).pack(anchor="w")
        self.progress = ttk.Progressbar(page, maximum=100)
        self.progress.pack(fill="x", pady=10)
        self.log = tk.Text(page, height=16, state="disabled", font=("Consolas", 9))
        self.log.pack(fill="both", expand=True)
        return page

    def writeLog(self, text):
        self.log.config(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    # ----- Page 4 -----
    def makeDonePage(self):
        page = ttk.Frame(self.stage, padding=15)
        ttk.Label(page, text="Done!", font=("Segoe UI", 14, "bold")).pack(anchor="w")
        self.done_label = ttk.Label(page, text="")
        self.done_label.pack(anchor="w", pady=5)
        self.preview = tk.Text(page, height=14, state="disabled", font=("Consolas", 9))
        self.preview.pack(fill="both", expand=True)
        buttons = ttk.Frame(page)
        buttons.pack(fill="x", pady=10)
        ttk.Button(buttons, text="<  Make another", command=lambda: self.flipTo("settings")).pack(side="left")
        ttk.Button(buttons, text="Exit", command=self.destroy).pack(side="right")
        return page

    # ----- Work -----
    def readSettings(self):
        try:
            s = {
                "count": int(self.count_var.get()),
                "max_gap": int(self.gap_var.get()),
                "cpu_min": int(self.cpu_min_var.get()),
                "cpu_max": int(self.cpu_max_var.get()),
            }
        except ValueError:
            messagebox.showerror("Error", "Please type whole numbers only.")
            return None
        if s["count"] < 1:
            messagebox.showerror("Error", "Number of processes has to be 1 or more.")
            return None
        if s["max_gap"] < 0 or s["cpu_min"] < 1 or s["cpu_max"] < s["cpu_min"]:
            messagebox.showerror("Error", "Gap has to be 0 or more, CPU time from 1, and 'to' not smaller than 'from'.")
            return None
        s["scenario"] = self.scenario_var.get()
        s["notes"] = self.notes_var.get().strip()
        s["test_mode"] = self.test_var.get()
        s["file"] = self.file_var.get().strip()
        if not s["test_mode"] and not self.useKeyFromBox():
            messagebox.showerror("Error", "No Gemini key. Paste it on the first page (Back),\n"
                                          "or turn on test mode.")
            return None
        return s

    def startWork(self):
        s = self.readSettings()
        if s is None:
            return
        self.progress["value"] = 0
        self.log.config(state="normal")
        self.log.delete("1.0", "end")
        self.log.config(state="disabled")
        self.flipTo("working")
        threading.Thread(target=self.work, args=(s,), daemon=True).start()

    def work(self, s):
        def send(kind, value):
            self.messages.put((kind, value))
        try:
            processes = makeAllProcesses(s, self.rag, send)
            saveInputFile(s["file"], processes)
            send("done", s["file"])
        except Exception as e:
            send("error", str(e))

    def checkMessages(self):
        # The window reads messages from the work thread here
        while not self.messages.empty():
            kind, value = self.messages.get()
            if kind == "log":
                self.writeLog(value)
            elif kind == "progress":
                self.progress["value"] = value
            elif kind == "done":
                self.showDone(value)
            elif kind == "error":
                print("ERROR:", value)  # Also in the console, so you can copy it
                self.writeLog("ERROR: " + value)
                messagebox.showerror("Error", value)
                self.flipTo("settings")
            elif kind == "test_ok":
                self.test_button.config(state="normal")
                self.test_label.config(text="Gemini works! Answer: " + value, foreground="green")
            elif kind == "test_error":
                print("ERROR:", value)
                self.test_button.config(state="normal")
                self.test_label.config(text="Gemini does not work. See the message.", foreground="red")
                messagebox.showerror("Gemini test", value)
        self.after(100, self.checkMessages)

    def showDone(self, path):
        with open(path, encoding="utf-8") as f:
            lines = f.readlines()
        self.done_label.config(text="Saved " + str(len(lines) - 1) + " processes to:\n" + path)
        self.preview.config(state="normal")
        self.preview.delete("1.0", "end")
        self.preview.insert("end", "".join(lines[:30]))
        if len(lines) > 30:
            self.preview.insert("end", "...\n")
        self.preview.config(state="disabled")
        self.flipTo("done")


if __name__ == "__main__":
    App().mainloop()