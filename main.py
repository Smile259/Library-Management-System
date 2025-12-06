# library_management.py
import sqlite3
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime, timedelta

DB_NAME = "library.db"
DATE_FORMAT = "%Y-%m-%d"

# -------------------------
# Database helper functions
# -------------------------
def init_db():
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    # books table
    cur.execute('''
    CREATE TABLE IF NOT EXISTS books (
        book_id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        author TEXT,
        category TEXT,
        total_copies INTEGER NOT NULL,
        available_copies INTEGER NOT NULL
    )
    ''')
    # members table
    cur.execute('''
    CREATE TABLE IF NOT EXISTS members (
        member_id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        department TEXT,
        contact TEXT
    )
    ''')
    # issues table
    cur.execute('''
    CREATE TABLE IF NOT EXISTS issues (
        issue_id INTEGER PRIMARY KEY AUTOINCREMENT,
        book_id TEXT,
        member_id TEXT,
        issue_date TEXT,
        due_date TEXT,
        return_date TEXT,
        fine INTEGER DEFAULT 0,
        FOREIGN KEY(book_id) REFERENCES books(book_id),
        FOREIGN KEY(member_id) REFERENCES members(member_id)
    )
    ''')
    conn.commit()
    conn.close()

def run_query(query, params=(), fetch=False):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(query, params)
    data = cur.fetchall() if fetch else None
    conn.commit()
    conn.close()
    return data

# -------------------------
# Business logic functions
# -------------------------
def add_book_to_db(book_id, title, author, category, total):
    try:
        total = int(total)
        run_query(
            "INSERT INTO books (book_id, title, author, category, total_copies, available_copies) VALUES (?, ?, ?, ?, ?, ?)",
            (book_id, title, author, category, total, total)
        )
        return True, "Book added successfully."
    except sqlite3.IntegrityError:
        return False, "Book ID already exists."
    except ValueError:
        return False, "Total copies must be an integer."

def update_book_in_db(book_id, title, author, category, total):
    try:
        total = int(total)
        # get current available: adjust relative to total change
        current = run_query("SELECT total_copies, available_copies FROM books WHERE book_id = ?", (book_id,), fetch=True)
        if not current:
            return False, "Book ID not found."
        old_total, old_available = current[0]
        # compute new available: increase/decrease by difference
        diff = total - old_total
        new_available = old_available + diff
        if new_available < 0:
            return False, "Cannot reduce total copies below number currently issued."
        run_query(
            "UPDATE books SET title=?, author=?, category=?, total_copies=?, available_copies=? WHERE book_id=?",
            (title, author, category, total, new_available, book_id)
        )
        return True, "Book updated successfully."
    except ValueError:
        return False, "Total copies must be an integer."

def delete_book_from_db(book_id):
    # only delete if no outstanding issues for that book
    issues = run_query("SELECT COUNT(*) FROM issues WHERE book_id=? AND return_date IS NULL", (book_id,), fetch=True)
    if issues and issues[0][0] > 0:
        return False, "Cannot delete book: some copies are currently issued."
    run_query("DELETE FROM books WHERE book_id=?", (book_id,))
    return True, "Book deleted (if it existed)."

def get_all_books():
    return run_query("SELECT book_id, title, author, category, total_copies, available_copies FROM books", fetch=True)

def search_books(keyword):
    key = f"%{keyword}%"
    return run_query(
        "SELECT book_id, title, author, category, total_copies, available_copies FROM books WHERE book_id LIKE ? OR title LIKE ? OR author LIKE ? OR category LIKE ?",
        (key, key, key, key),
        fetch=True
    )

def add_member_to_db(member_id, name, department, contact):
    try:
        run_query(
            "INSERT INTO members (member_id, name, department, contact) VALUES (?, ?, ?, ?)",
            (member_id, name, department, contact)
        )
        return True, "Member added successfully."
    except sqlite3.IntegrityError:
        return False, "Member ID already exists."

def get_member(member_id):
    return run_query("SELECT member_id, name FROM members WHERE member_id=?", (member_id,), fetch=True)

def issue_book_to_member(book_id, member_id, days=7):
    # check availability and member existence
    book = run_query("SELECT available_copies FROM books WHERE book_id=?", (book_id,), fetch=True)
    if not book:
        return False, "Book ID not found."
    avail = book[0][0]
    if avail <= 0:
        return False, "No copies available to issue."
    member = get_member(member_id)
    if not member:
        return False, "Member ID not found."
    issue_date = datetime.now().strftime(DATE_FORMAT)
    due_date = (datetime.now() + timedelta(days=days)).strftime(DATE_FORMAT)
    run_query("INSERT INTO issues (book_id, member_id, issue_date, due_date) VALUES (?, ?, ?, ?)",
              (book_id, member_id, issue_date, due_date))
    run_query("UPDATE books SET available_copies = available_copies - 1 WHERE book_id=?", (book_id,))
    return True, f"Book issued. Due date is {due_date}."

def return_book(book_id, member_id, fine_per_day=5, grace_days=7):
    # find the active issue
    row = run_query(
        "SELECT issue_id, issue_date, due_date FROM issues WHERE book_id=? AND member_id=? AND return_date IS NULL",
        (book_id, member_id), fetch=True
    )
    if not row:
        return False, "No active issue record found for this book & member."
    issue_id, issue_date_str, due_date_str = row[0]
    return_date = datetime.now()
    due_date = datetime.strptime(due_date_str, DATE_FORMAT)
    days_late = (return_date - due_date).days
    if days_late <= grace_days - 1:
        fine = 0
    else:
        # fine counts only days after grace period
        fine_days = days_late - (grace_days - 1)
        fine = fine_days * fine_per_day
    run_query("UPDATE issues SET return_date=?, fine=? WHERE issue_id=?", (return_date.strftime(DATE_FORMAT), fine, issue_id))
    run_query("UPDATE books SET available_copies = available_copies + 1 WHERE book_id=?", (book_id,))
    return True, f"Book returned. Fine = ₹{fine}."

def get_all_issued():
    return run_query("SELECT issue_id, book_id, member_id, issue_date, due_date, return_date, fine FROM issues", fetch=True)

# -------------------------
# GUI windows / actions
# -------------------------
class LibraryApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Library Management System")
        self.root.geometry("900x600")
        self.create_widgets()

    def create_widgets(self):
        # top label
        lbl = tk.Label(self.root, text="Library Management System", font=("Arial", 18, "bold"))
        lbl.pack(pady=10)

        # Buttons frame
        btn_frame = tk.Frame(self.root)
        btn_frame.pack(pady=10)

        buttons = [
            ("Add Book", self.open_add_book_window),
            ("View Books", self.open_view_books_window),
            ("Search Book", self.open_search_book_window),
            ("Add Member", self.open_add_member_window),
            ("Issue Book", self.open_issue_book_window),
            ("Return Book", self.open_return_book_window),
            ("View Issued", self.open_view_issued_window),
            ("Exit", self.root.quit)
        ]

        for (text, cmd) in buttons:
            b = tk.Button(btn_frame, text=text, width=12, command=cmd)
            b.pack(side=tk.LEFT, padx=6)

        # Quick stats
        self.stats_frame = tk.Frame(self.root)
        self.stats_frame.pack(pady=10, fill=tk.X)
        self.update_stats()

    def update_stats(self):
        # clear frame
        for widget in self.stats_frame.winfo_children():
            widget.destroy()
        books = run_query("SELECT COUNT(*) FROM books", fetch=True)[0][0]
        members = run_query("SELECT COUNT(*) FROM members", fetch=True)[0][0]
        issued_active = run_query("SELECT COUNT(*) FROM issues WHERE return_date IS NULL", fetch=True)[0][0]
        tk.Label(self.stats_frame, text=f"Total Books: {books}", font=("Arial", 12)).pack(side=tk.LEFT, padx=20)
        tk.Label(self.stats_frame, text=f"Members: {members}", font=("Arial", 12)).pack(side=tk.LEFT, padx=20)
        tk.Label(self.stats_frame, text=f"Currently Issued: {issued_active}", font=("Arial", 12)).pack(side=tk.LEFT, padx=20)

    # -----------------------
    # Add Book
    # -----------------------
    def open_add_book_window(self):
        w = tk.Toplevel(self.root)
        w.title("Add / Update / Delete Book")
        w.geometry("520x350")

        # Form
        tk.Label(w, text="Book ID *").grid(row=0, column=0, sticky="e", padx=5, pady=5)
        tk.Label(w, text="Title *").grid(row=1, column=0, sticky="e", padx=5, pady=5)
        tk.Label(w, text="Author").grid(row=2, column=0, sticky="e", padx=5, pady=5)
        tk.Label(w, text="Category").grid(row=3, column=0, sticky="e", padx=5, pady=5)
        tk.Label(w, text="Total Copies *").grid(row=4, column=0, sticky="e", padx=5, pady=5)

        book_id_e = tk.Entry(w)
        title_e = tk.Entry(w)
        author_e = tk.Entry(w)
        category_e = tk.Entry(w)
        total_e = tk.Entry(w)

        book_id_e.grid(row=0, column=1, padx=5, pady=5)
        title_e.grid(row=1, column=1, padx=5, pady=5)
        author_e.grid(row=2, column=1, padx=5, pady=5)
        category_e.grid(row=3, column=1, padx=5, pady=5)
        total_e.grid(row=4, column=1, padx=5, pady=5)

        def add_book_action():
            bid = book_id_e.get().strip()
            title = title_e.get().strip()
            author = author_e.get().strip()
            category = category_e.get().strip()
            total = total_e.get().strip()
            if not bid or not title or not total:
                messagebox.showerror("Error", "Book ID, Title and Total Copies are required.")
                return
            ok, msg = add_book_to_db(bid, title, author, category, total)
            if ok:
                messagebox.showinfo("Success", msg)
                book_id_e.delete(0, tk.END)
                title_e.delete(0, tk.END)
                author_e.delete(0, tk.END)
                category_e.delete(0, tk.END)
                total_e.delete(0, tk.END)
                self.update_stats()
            else:
                messagebox.showerror("Error", msg)

        def update_book_action():
            bid = book_id_e.get().strip()
            title = title_e.get().strip()
            author = author_e.get().strip()
            category = category_e.get().strip()
            total = total_e.get().strip()
            if not bid or not title or not total:
                messagebox.showerror("Error", "Book ID, Title and Total Copies are required.")
                return
            ok, msg = update_book_in_db(bid, title, author, category, total)
            if ok:
                messagebox.showinfo("Success", msg)
                self.update_stats()
            else:
                messagebox.showerror("Error", msg)

        def delete_book_action():
            bid = book_id_e.get().strip()
            if not bid:
                messagebox.showerror("Error", "Book ID required to delete.")
                return
            ok, msg = delete_book_from_db(bid)
            if ok:
                messagebox.showinfo("Success", msg)
                self.update_stats()
            else:
                messagebox.showerror("Error", msg)

        tk.Button(w, text="Add Book", command=add_book_action, width=12).grid(row=6, column=0, pady=15)
        tk.Button(w, text="Update Book", command=update_book_action, width=12).grid(row=6, column=1)
        tk.Button(w, text="Delete Book", command=delete_book_action, width=12).grid(row=6, column=2, padx=5)

    # -----------------------
    # View Books
    # -----------------------
    def open_view_books_window(self):
        w = tk.Toplevel(self.root)
        w.title("View All Books")
        w.geometry("800x450")

        cols = ("Book ID", "Title", "Author", "Category", "Total", "Available")
        tree = ttk.Treeview(w, columns=cols, show="headings")
        for c in cols:
            tree.heading(c, text=c)
            tree.column(c, anchor="w", width=120 if c != "Title" else 240)
        tree.pack(fill=tk.BOTH, expand=True)

        # load data
        for row in get_all_books():
            tree.insert("", tk.END, values=row)

        def refresh():
            for i in tree.get_children():
                tree.delete(i)
            for row in get_all_books():
                tree.insert("", tk.END, values=row)

        tk.Button(w, text="Refresh", command=refresh).pack(pady=6)

    # -----------------------
    # Search Book
    # -----------------------
    def open_search_book_window(self):
        w = tk.Toplevel(self.root)
        w.title("Search Book")
        w.geometry("720x420")

        tk.Label(w, text="Search by ID/Title/Author/Category").pack(pady=6)
        search_e = tk.Entry(w, width=50)
        search_e.pack(pady=6)

        cols = ("Book ID", "Title", "Author", "Category", "Total", "Available")
        tree = ttk.Treeview(w, columns=cols, show="headings")
        for c in cols:
            tree.heading(c, text=c)
            tree.column(c, anchor="w", width=120 if c != "Title" else 240)
        tree.pack(fill=tk.BOTH, expand=True, pady=6)

        def do_search():
            key = search_e.get().strip()
            if not key:
                messagebox.showerror("Error", "Enter a search keyword.")
                return
            rows = search_books(key)
            for i in tree.get_children():
                tree.delete(i)
            for r in rows:
                tree.insert("", tk.END, values=r)

        tk.Button(w, text="Search", command=do_search).pack(pady=6)

    # -----------------------
    # Add Member
    # -----------------------
    def open_add_member_window(self):
        w = tk.Toplevel(self.root)
        w.title("Add Member")
        w.geometry("420x260")

        tk.Label(w, text="Member ID *").grid(row=0, column=0, padx=6, pady=6, sticky="e")
        tk.Label(w, text="Name *").grid(row=1, column=0, padx=6, pady=6, sticky="e")
        tk.Label(w, text="Department").grid(row=2, column=0, padx=6, pady=6, sticky="e")
        tk.Label(w, text="Contact").grid(row=3, column=0, padx=6, pady=6, sticky="e")

        mid_e = tk.Entry(w)
        name_e = tk.Entry(w)
        dept_e = tk.Entry(w)
        contact_e = tk.Entry(w)

        mid_e.grid(row=0, column=1, padx=6, pady=6)
        name_e.grid(row=1, column=1, padx=6, pady=6)
        dept_e.grid(row=2, column=1, padx=6, pady=6)
        contact_e.grid(row=3, column=1, padx=6, pady=6)

        def add_member_action():
            mid = mid_e.get().strip()
            name = name_e.get().strip()
            dept = dept_e.get().strip()
            contact = contact_e.get().strip()
            if not mid or not name:
                messagebox.showerror("Error", "Member ID and Name are required.")
                return
            ok, msg = add_member_to_db(mid, name, dept, contact)
            if ok:
                messagebox.showinfo("Success", msg)
                mid_e.delete(0, tk.END)
                name_e.delete(0, tk.END)
                dept_e.delete(0, tk.END)
                contact_e.delete(0, tk.END)
                self.update_stats()
            else:
                messagebox.showerror("Error", msg)

        tk.Button(w, text="Add Member", command=add_member_action).grid(row=5, column=0, columnspan=2, pady=12)

    # -----------------------
    # Issue Book
    # -----------------------
    def open_issue_book_window(self):
        w = tk.Toplevel(self.root)
        w.title("Issue Book")
        w.geometry("420x260")

        tk.Label(w, text="Book ID *").grid(row=0, column=0, padx=6, pady=6, sticky="e")
        tk.Label(w, text="Member ID *").grid(row=1, column=0, padx=6, pady=6, sticky="e")
        tk.Label(w, text="Days (loan period)").grid(row=2, column=0, padx=6, pady=6, sticky="e")

        bid_e = tk.Entry(w)
        mid_e = tk.Entry(w)
        days_e = tk.Entry(w)
        days_e.insert(0, "7")  # default 7 days

        bid_e.grid(row=0, column=1, padx=6, pady=6)
        mid_e.grid(row=1, column=1, padx=6, pady=6)
        days_e.grid(row=2, column=1, padx=6, pady=6)

        def issue_action():
            bid = bid_e.get().strip()
            mid = mid_e.get().strip()
            days = days_e.get().strip()
            if not bid or not mid:
                messagebox.showerror("Error", "Book ID and Member ID are required.")
                return
            try:
                days_n = int(days)
            except ValueError:
                messagebox.showerror("Error", "Days must be an integer.")
                return
            ok, msg = issue_book_to_member(bid, mid, days=days_n)
            if ok:
                messagebox.showinfo("Success", msg)
                bid_e.delete(0, tk.END)
                mid_e.delete(0, tk.END)
                self.update_stats()
            else:
                messagebox.showerror("Error", msg)

        tk.Button(w, text="Issue Book", command=issue_action).grid(row=4, column=0, columnspan=2, pady=12)

    # -----------------------
    # Return Book
    # -----------------------
    def open_return_book_window(self):
        w = tk.Toplevel(self.root)
        w.title("Return Book")
        w.geometry("420x220")

        tk.Label(w, text="Book ID *").grid(row=0, column=0, padx=6, pady=6, sticky="e")
        tk.Label(w, text="Member ID *").grid(row=1, column=0, padx=6, pady=6, sticky="e")
        tk.Label(w, text="Fine per day (after grace)").grid(row=2, column=0, padx=6, pady=6, sticky="e")
        tk.Label(w, text="Grace days (default 7)").grid(row=3, column=0, padx=6, pady=6, sticky="e")

        bid_e = tk.Entry(w)
        mid_e = tk.Entry(w)
        fine_e = tk.Entry(w)
        fine_e.insert(0, "5")
        grace_e = tk.Entry(w)
        grace_e.insert(0, "7")

        bid_e.grid(row=0, column=1, padx=6, pady=6)
        mid_e.grid(row=1, column=1, padx=6, pady=6)
        fine_e.grid(row=2, column=1, padx=6, pady=6)
        grace_e.grid(row=3, column=1, padx=6, pady=6)

        def return_action():
            bid = bid_e.get().strip()
            mid = mid_e.get().strip()
            try:
                fine_per_day = int(fine_e.get().strip())
                grace_days = int(grace_e.get().strip())
            except ValueError:
                messagebox.showerror("Error", "Fine and grace must be integers.")
                return
            if not bid or not mid:
                messagebox.showerror("Error", "Book ID and Member ID are required.")
                return
            ok, msg = return_book(bid, mid, fine_per_day=fine_per_day, grace_days=grace_days)
            if ok:
                messagebox.showinfo("Success", msg)
                bid_e.delete(0, tk.END)
                mid_e.delete(0, tk.END)
                self.update_stats()
            else:
                messagebox.showerror("Error", msg)

        tk.Button(w, text="Return Book", command=return_action).grid(row=5, column=0, columnspan=2, pady=10)

    # -----------------------
    # View Issued
    # -----------------------
    def open_view_issued_window(self):
        w = tk.Toplevel(self.root)
        w.title("Issued Records")
        w.geometry("900x450")

        cols = ("Issue ID", "Book ID", "Member ID", "Issue Date", "Due Date", "Return Date", "Fine")
        tree = ttk.Treeview(w, columns=cols, show="headings")
        for c in cols:
            tree.heading(c, text=c)
            tree.column(c, anchor="w", width=120)
        tree.pack(fill=tk.BOTH, expand=True)

        def load_issued():
            for i in tree.get_children():
                tree.delete(i)
            for r in get_all_issued():
                tree.insert("", tk.END, values=r)

        load_issued()
        tk.Button(w, text="Refresh", command=load_issued).pack(pady=6)

# -------------------------
# Main
# -------------------------
if __name__ == "__main__":
    init_db()
    root = tk.Tk()
    app = LibraryApp(root)
    root.mainloop()
