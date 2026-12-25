"""دیتابیس موقت داخل حافظه (وقتی MONGO_URI نیست) و برای تست. با ری‌استارت پاک می‌شود."""
import copy, threading, functools
import db as store


def match(d, q):
    for k, v in q.items():
        x = d.get(k)
        if isinstance(v, dict) and any(i.startswith("$") for i in v):
            for op, y in v.items():
                if x is None or not {"$lt": lambda: x < y, "$lte": lambda: x <= y}[op]():
                    return False
        elif x != v:
            return False
    return True


class Cursor(list):
    def sort(self, key, direction=1):
        return Cursor(sorted(self, key=lambda d: d.get(key, 0), reverse=direction < 0))

    def limit(self, n):
        return Cursor(self[:n])


def locked(fn):
    @functools.wraps(fn)
    def wrap(*a, **k):
        with _lock:
            return fn(*a, **k)
    return wrap


_lock = threading.RLock()


class Coll:
    def __init__(self):
        self.docs, self.unique = [], []

    def create_index(self, keys, unique=False, **kw):
        if unique:
            self.unique.append([keys] if isinstance(keys, str) else [k for k, _ in keys])

    @locked
    def insert_one(self, d):
        for keys in [["_id"]] + self.unique:
            if any(all(x.get(k) == d.get(k) for k in keys) for x in self.docs):
                raise store.DuplicateKeyError("dup")
        self.docs.append(copy.deepcopy(d))

    @locked
    def find(self, q=None):
        return Cursor(copy.deepcopy(d) for d in self.docs if match(d, q or {}))

    def find_one(self, q):
        r = self.find(q)
        return r[0] if r else None

    def count_documents(self, q):
        return len(self.find(q))

    def _apply(self, d, u):
        d.update(copy.deepcopy(u.get("$set", {})))
        for k, v in u.get("$inc", {}).items():
            d[k] = d.get(k, 0) + v

    @locked
    def update_one(self, q, u, upsert=False):
        for d in self.docs:
            if match(d, q):
                return self._apply(d, u)
        if upsert:
            d = dict(q)
            self._apply(d, u)
            self.docs.append(d)

    @locked
    def find_one_and_update(self, q, u, sort=None, return_document=False):
        found = self.find(q)
        if sort:
            found = found.sort(*sort[0])
        if not found:
            return None
        self.update_one({"_id": found[0]["_id"]}, u)
        return self.find_one({"_id": found[0]["_id"]})

    @locked
    def delete_many(self, q):
        self.docs = [d for d in self.docs if not match(d, q)]

    @locked
    def delete_one(self, q):
        for d in self.docs:
            if match(d, q):
                self.docs.remove(d)
                return


class Database:
    def __init__(self):
        self._c = {}

    def __getattr__(self, name):
        return self._c.setdefault(name, Coll())
