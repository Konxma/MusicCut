"""Preview and order audio files before importing a ZIP."""
import preferences as prefs
from preferences import tr
import tkinter as tk
from tkinter import ttk, messagebox
from archive_import import numeric_order
import ui


class ZipOrderDialog(tk.Toplevel):
    def __init__(self,app,tracks,warnings,on_confirm,on_cancel):
        super().__init__(app);ui.dark_title(self);self.title(tr('Import ZIP — track order','Імпорт ZIP — порядок треків'));self.configure(bg=ui.SURFACE);self.transient(app);self.minsize(660,460);self.geometry('820x600');self.on_confirm=on_confirm;self.on_cancel=on_cancel
        self.original=list(tracks);self.items=numeric_order(tracks);self.warnings=list(warnings);self.pos=tk.StringVar(value='1');self.order_text=tk.StringVar(value=tr('Number: ascending','За номером: від меншого до більшого'));self.closed=False
        self.protocol('WM_DELETE_WINDOW',self.cancel);self.bind('<Escape>',lambda _:self.cancel());self.build();self.reload(0);self.update_idletasks();self.geometry(f'+{app.winfo_rootx()+max(0,(app.winfo_width()-self.winfo_width())//2)}+{app.winfo_rooty()+max(0,(app.winfo_height()-self.winfo_height())//2)}');self.grab_set();self.tree.focus_set()

    def build(self):
        outer=ttk.Frame(self,padding=24);outer.pack(fill='both',expand=True)
        ttk.Label(outer,text=tr('ZIP track order','Порядок треків із ZIP'),font=('Segoe UI Semibold',16)).pack(anchor='w')
        count=len(self.items);archives=len({i.path for i in self.items if i.entry_index is not None})
        ttk.Label(outer,text=tr(f'Tracks: {count}  ·  ZIP: {archives}  ·  Set the order before adding tracks to the timeline',f'Треків: {count}  ·  ZIP: {archives}  ·  Встановіть порядок перед додаванням на доріжку'),style='Meta.TLabel').pack(anchor='w',pady=(4,16))
        sort=ttk.Frame(outer);sort.pack(fill='x',pady=(0,8));ttk.Button(sort,text=tr('Number: 1 → 9','Номер: 1 → 9'),command=lambda:self.sort_by(False)).pack(side='left');ttk.Button(sort,text=tr('Number: 9 → 1','Номер: 9 → 1'),command=lambda:self.sort_by(True)).pack(side='left',padx=8);ttk.Button(sort,text=tr('Archive order','Як в архіві'),command=self.archive_order).pack(side='left');ttk.Label(outer,textvariable=self.order_text,style='Meta.TLabel').pack(anchor='w',pady=(0,8))
        table=ttk.Frame(outer);self.tree=ttk.Treeview(table,columns=('position','number','name','source'),show='headings',selectmode='browse',height=6)
        for col,title,width,stretch,anchor in [('position','№',48,False,'center'),('number',tr('Number','Номер'),72,False,'center'),('name',tr('Track title','Назва треку'),350,True,'w'),('source',tr('Source','Джерело'),140,True,'w')]:
            self.tree.heading(col,text=title,anchor=anchor);self.tree.column(col,width=width,minwidth=min(width,100),stretch=stretch,anchor=anchor)
        scroll=ttk.Scrollbar(table,orient='vertical',command=self.tree.yview);scroll.pack(side='right',fill='y');self.tree.configure(yscrollcommand=scroll.set);self.tree.pack(side='left',fill='both',expand=True);self.tree.bind('<<TreeviewSelect>>',self.select_changed)
        controls=ttk.Frame(outer);self.up=ttk.Button(controls,text=tr('Move up','Раніше'),command=lambda:self.move(-1));self.up.pack(side='left');self.down=ttk.Button(controls,text=tr('Move down','Пізніше'),command=lambda:self.move(1));self.down.pack(side='left',padx=8);ttk.Label(controls,text=tr('Position','Позиція'),style='Meta.TLabel').pack(side='left',padx=(12,6));self.position=ttk.Spinbox(controls,from_=1,to=len(self.items),textvariable=self.pos,width=6);self.position.pack(side='left');self.position.bind('<Return>',lambda e:self.move_to());ttk.Button(controls,text=tr('Move','Перемістити'),command=self.move_to).pack(side='left',padx=8)
        # Reserve the confirmation controls before the flexible table, even at minimum size.
        bottom=ttk.Frame(outer);bottom.pack(side='bottom',fill='x',pady=(14,0));self.confirm_button=ttk.Button(bottom,text=tr(f'Add tracks ({len(self.items)})',f'Додати треки ({len(self.items)})'),style='Primary.TButton',command=self.confirm);self.confirm_button.pack(side='right');self.cancel_button=ttk.Button(bottom,text=tr('Cancel','Скасувати'),command=self.cancel);self.cancel_button.pack(side='right',padx=8);ttk.Label(bottom,text=tr('Original audio preserved','Без зміни якості аудіо'),style='Meta.TLabel').pack(side='left');ui.line(outer,side='bottom')
        if self.warnings:ttk.Label(outer,text=tr(f'Skipped or unavailable: {len(self.warnings)}. Details after import.',f'Пропущено або недоступно: {len(self.warnings)}. Деталі після імпорту.'),foreground=('#F8B974' if prefs.theme=='dark' else '#965F35'),wraplength=620).pack(side='bottom',anchor='w',pady=(8,0))
        controls.pack(side='bottom',fill='x',pady=(10,8));table.pack(fill='both',expand=True)

    def index(self):
        sel=self.tree.selection();return int(sel[0]) if sel else -1

    def reload(self,selected=0):
        self.tree.delete(*self.tree.get_children())
        for i,item in enumerate(self.items):self.tree.insert('','end',iid=str(i),values=(i+1,item.number if item.number is not None else '—',item.name,item.source))
        if self.items:
            i=max(0,min(len(self.items)-1,selected));self.tree.selection_set(str(i));self.tree.focus(str(i));self.tree.see(str(i));self.pos.set(str(i+1))
        self.select_changed()

    def select_changed(self,e=None):
        i=self.index()
        if i>=0:self.pos.set(str(i+1))
        self.up.configure(state='normal' if i>0 else 'disabled');self.down.configure(state='normal' if 0<=i<len(self.items)-1 else 'disabled')

    def sort_by(self,descending):
        self.items=numeric_order(self.items,descending);self.order_text.set(tr('Number: descending','За номером: від більшого до меншого') if descending else tr('Number: ascending','За номером: від меншого до більшого'));self.reload()

    def archive_order(self):
        self.items=list(self.original);self.order_text.set(tr('Original file order','Початковий порядок файлів'));self.reload()

    def move(self,delta):
        i=self.index();j=i+delta
        if i<0 or not 0<=j<len(self.items):return
        item=self.items.pop(i);self.items.insert(j,item);self.order_text.set(tr('Custom order','Ручний порядок'));self.reload(j)

    def move_to(self):
        i=self.index()
        try:j=int(self.pos.get())-1
        except ValueError:messagebox.showerror(tr('Position','Позиція'),tr('Enter a whole number.','Введіть цілий номер позиції.'),parent=self);return
        if i<0 or not 0<=j<len(self.items):messagebox.showerror(tr('Position','Позиція'),tr(f'Valid positions: 1–{len(self.items)}.',f'Допустимі позиції: 1–{len(self.items)}.'),parent=self);return
        item=self.items.pop(i);self.items.insert(j,item);self.order_text.set(tr('Custom order','Ручний порядок'));self.reload(j)

    def confirm(self):
        if self.closed:return
        self.closed=True;items=list(self.items);self.destroy();self.on_confirm(items,self.warnings)

    def cancel(self):
        if self.closed:return
        self.closed=True;self.destroy();self.on_cancel()
