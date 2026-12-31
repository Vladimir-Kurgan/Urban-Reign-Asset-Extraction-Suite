"""uraes.py - Urban Reign Asset Extraction Suite, GUI applet.

Two paths (disc image, unpack folder), five checkboxes (Characters, Loose
Props, Stages, Animations, Sounds), a progress bar and a log of the file
being written. Extraction runs on a worker thread.

Run: python uraes.py   (needs numpy for the model/sound readers)
"""
import sys, threading, queue
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, scrolledtext

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import uraes_core as core

CATS = [('Characters (.vmd)', 'characters', core.extract_characters),
        ('Loose Props (.vmd)', 'props', core.extract_props),
        ('Stages (.vmd)', 'stages', core.extract_stages),
        ('Animations (.gyu)', 'anims', core.extract_anims),
        ('Sounds (.p3d -> .wav)', 'sounds', core.extract_sounds)]


class App:
    def __init__(self, root):
        self.root = root
        root.title('Urban Reign Asset Extraction Suite')
        self.q = queue.Queue()
        frm = ttk.Frame(root, padding=10)
        frm.grid(sticky='nsew')
        ttk.Label(frm, text='Disc image (ISO):').grid(row=0, column=0, sticky='w')
        self.iso = tk.StringVar()
        ttk.Entry(frm, textvariable=self.iso, width=70).grid(row=1, column=0, sticky='ew')
        ttk.Button(frm, text='Browse…', command=self.browse_iso).grid(row=1, column=1)
        ttk.Label(frm, text='Unpack to:').grid(row=2, column=0, sticky='w')
        self.out = tk.StringVar()
        ttk.Entry(frm, textvariable=self.out, width=70).grid(row=3, column=0, sticky='ew')
        ttk.Button(frm, text='Browse…', command=self.browse_out).grid(row=3, column=1)
        self.vars = {}
        for i, (label, key, fn) in enumerate(CATS):
            v = tk.BooleanVar(value=True)
            self.vars[key] = v
            ttk.Checkbutton(frm, text=label, variable=v).grid(row=4 + i, column=0, sticky='w')
        self.bar = ttk.Progressbar(frm, length=600)
        self.bar.grid(row=9, column=0, columnspan=2, sticky='ew', pady=(10, 4))
        self.log = scrolledtext.ScrolledText(frm, height=18, width=90, state='disabled')
        self.log.grid(row=10, column=0, columnspan=2, sticky='nsew')
        self.btn = ttk.Button(frm, text='Extract', command=self.start)
        self.btn.grid(row=11, column=0, sticky='w', pady=(6, 0))
        frm.columnconfigure(0, weight=1)
        frm.rowconfigure(10, weight=1)
        self.poll()

    def browse_iso(self):
        p = filedialog.askopenfilename(filetypes=[('Disc image', '*.iso *.ISO *.bin *.cue'), ('All', '*.*')])
        if p: self.iso.set(p)

    def browse_out(self):
        p = filedialog.askdirectory()
        if p: self.out.set(p)

    def say(self, s):
        self.log.configure(state='normal')
        self.log.insert('end', s + '\n')
        self.log.see('end')
        self.log.configure(state='disabled')

    def start(self):
        iso, out = self.iso.get(), self.out.get()
        if not iso or not out:
            self.say('set both paths first'); return
        cats = [(k, fn) for (label, k, fn) in CATS if self.vars[k].get()]
        if not cats:
            self.say('nothing selected'); return
        self.btn.configure(state='disabled')
        self.bar.configure(value=0, maximum=1)
        threading.Thread(target=self.work, args=(iso, Path(out), cats), daemon=True).start()

    def work(self, iso, out, cats):
        try:
            isoobj = core.Iso(iso)
            for k, fn in cats:
                self.q.put(('say', '--- %s ---' % k))
                fn(isoobj, out, lambda label, i, n: (self.q.put(('say', label)), self.q.put(('prog', i / n))))
            self.q.put(('done',))
        except Exception as e:
            self.q.put(('say', 'ERROR: %r' % (e,)))
            self.q.put(('done',))

    def poll(self):
        while True:
            try:
                kind, val = self.q.get_nowait()
            except queue.Empty:
                break
            if kind == 'say':
                if val: self.say(val)
            elif kind == 'prog':
                self.bar.configure(value=val)
            elif kind == 'done':
                self.btn.configure(state='normal')
                self.say('finished')
        self.root.after(100, self.poll)


if __name__ == '__main__':
    App(tk.Tk()).root.mainloop()
