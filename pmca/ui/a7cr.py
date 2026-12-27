"""Modal A7CR workflow. Only the Tk thread ever touches widgets."""

import threading
from importlib.util import find_spec
from tkinter import StringVar, Toplevel
from tkinter.filedialog import askdirectory
from tkinter.simpledialog import askstring
from tkinter.ttk import Button, Frame, Label, Radiobutton

from . import ScrollingText
from ..commands import a7cr

CHOICES = (
    ("local", "1   核對原廠參考檔", "離線執行，無須相機。"),
    ("scan", "2   確認缺檔", "Font Care 唯讀檢查，需本機控制器。"),
    ("repair", "3   補齊缺檔並重開複查", "Font Care 會先重查，另行確認才寫入。"),
    ("check", "4   檢查中文選項與字型", "PMCA 唯讀檢查。若無法讀取，保留原語言。"),
    ("enable", "5   開啟中文選項", "實驗功能。已看得到中文就略過，不會切換選單。"),
)


class ChineseMenu(Toplevel):
    def __init__(self, root, folder=""):
        super().__init__(root)
        self.title("A7CR 中文選單  ·  ILCE-7CR 2.01")
        self.transient(root)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.busy = False
        self.original_close = root.protocol("WM_DELETE_WINDOW")
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.cancel = threading.Event()
        self.folder = folder
        self.action = StringVar(self, "local")
        self.summary = StringVar(self, "請選擇 firmware.tar_unpacked 或上一層資料夾")
        if self.folder:
            self.summary.set(self.folder if len(self.folder) < 55 else "…" + self.folder[-52:])
        self.status = StringVar(self, "先核對本機檔案。每次只執行所選項目。")
        body = Frame(self, padding=16)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)
        Label(body, text="日規 A7CR  ·  中文選單", font="TkHeadingFont").grid(
            row=0, columnspan=2, sticky="w"
        )
        Label(body, text="僅適用 CX89800_J1  /  2.01     選單已正常使用時，請維持現況。").grid(
            row=1, columnspan=2, sticky="w", pady=(4, 14)
        )
        self.browse = Button(body, text="選擇 2.01 資料夾…", command=self.choose)
        self.browse.grid(row=2, column=0, sticky="w", pady=(0, 10))
        Label(body, textvariable=self.summary, wraplength=370).grid(
            row=2, column=1, sticky="w", pady=(0, 10)
        )
        self.controls = [self.browse]
        linked = find_spec("a7cr_fontcare") is not None
        for row, (key, title, detail) in enumerate(CHOICES, 3):
            radio = Radiobutton(
                body, text=title, variable=self.action, value=key, command=self.refresh
            )
            radio.grid(row=row, column=0, sticky="w", padx=(0, 12), pady=4)
            if key in ("scan", "repair") and not linked:
                radio.configure(state="disabled")
                detail = "尚未連結 Font Care 1.2.0，請見 docs/A7CR-Fonts.md"
            else:
                self.controls.append(radio)
            Label(body, text=detail, wraplength=370).grid(row=row, column=1, sticky="w")
        self.start = Button(body, command=self.begin, state="disabled")
        self.start.grid(row=8, column=0, sticky="ew", padx=(0, 12), pady=12)
        Label(body, textvariable=self.status, wraplength=370).grid(row=8, column=1, sticky="w")
        body.rowconfigure(9, weight=1)
        area = ScrollingText(body)
        area.grid(row=9, columnspan=2, sticky="nsew")
        self.output = area.text
        self.output.configure(width=76, height=12, state="disabled", padx=8, pady=8)
        self.refresh()
        self.grab_set()

    def choose(self):
        folder = askdirectory(parent=self, mustexist=True)
        if folder:
            self.folder = folder
            self.summary.set(folder if len(folder) < 55 else "…" + folder[-52:])
            self.action.set("local")
            self.refresh()

    def refresh(self):
        titles = {
            "local": "離線核對",
            "check": "唯讀檢查",
            "scan": "唯讀檢查",
            "repair": "檢查並列出缺檔",
            "enable": "檢查中文選項",
        }
        self.start.configure(
            text=titles[self.action.get()],
            state="normal" if self.folder and not self.busy else "disabled",
        )

    def append(self, text):
        self.output.configure(state="normal")
        self.output.insert("end", text + "\n")
        self.output.see("end")
        self.output.configure(state="disabled")

    def prompt(self, message):
        answers = []
        done = threading.Event()

        def show():
            try:
                answers.append(askstring("A7CR  ·  操作確認", message, parent=self))
            finally:
                done.set()

        self.master.run(show)
        done.wait()
        return answers[0] if answers else None

    def begin(self):
        if self.busy or not self.folder:
            return
        self.busy = True
        self.cancel.clear()
        action, folder = self.action.get(), self.folder
        for widget in self.controls + [self.start]:
            widget.configure(state="disabled")
        self.status.set("執行中，請留意下方訊息。")
        self.append("\n" + a7cr.ACTIONS[action])

        def log(text):
            self.master.run(lambda: self.append(text))

        def work():
            code = a7cr.run(folder, action, self.prompt, log, self.cancel)
            self.master.run(lambda: self.finish(code))

        threading.Thread(target=work).start()

    def finish(self, code):
        self.busy = False
        for widget in self.controls:
            widget.configure(state="normal")
        self.action.set("local")
        self.refresh()
        self.status.set(
            (
                "已完成，請查看下方結果。",
                "有待處理的項目，請查看下方結果。",
                "已停止，請先核對下方訊息。",
            )[code]
        )

    def close(self):
        if self.busy:
            self.cancel.set()
            self.status.set("已要求停止後續操作。請等候進行中的步驟結束。")
        else:
            self.master.protocol("WM_DELETE_WINDOW", self.original_close)
            self.destroy()
