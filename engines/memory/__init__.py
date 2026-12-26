"""Short-lived context for follow-ups such as "click it", in RAM only. And in storage: tasks with a name, and work for later."""
from datetime import datetime, timedelta
import json
import re
import threading
import time


class Context:
    def __init__(self, ttl=120.0):
        self.ttl = ttl
        self.clear()

    def remember(self, target, observation, now):
        self._last = (target, observation, now)

    def recall(self, now):
        """The last item discussed as (target, observation), or None once it has expired."""
        if self._last and now - self._last[2] > self.ttl:
            self.clear()
        return self._last[:2] if self._last else None

    def clear(self):
        self._last = None


class SavedTasks:
    """Name -> what to do, in the user's words. Without a path nothing is kept after closing."""
    MOST = 30

    def __init__(self, path=None):
        self._path, self.all = path, {}
        try:
            rows = json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else {}
            self.all = {str(k)[:60]: str(v)[:1000] for k, v in list(rows.items())[:self.MOST]}
        except (OSError, ValueError, AttributeError):
            pass                            # a broken file must not keep P-Dive from starting

    def _key(self, name):
        return next((k for k in self.all if k.casefold() == name.strip().casefold()), None)

    def save(self, name, work):
        name = " ".join(name.split())[:60]
        if not name or self._key(name) is None and len(self.all) >= self.MOST:
            return False
        self.all[self._key(name) or name] = " ".join(work.split())[:1000]
        return self._write()

    def forget(self, name):
        key = self._key(name)
        return key is not None and self.all.pop(key) is not None and self._write()

    def _write(self):
        try:
            if self._path:
                self._path.write_text(json.dumps(self.all, ensure_ascii=False, indent=1), encoding="utf-8")
            return True
        except OSError:
            return False

    def words(self, goal):
        """What the tasks named in a goal stand for."""
        goal = goal.casefold()
        return " ".join(work for name, work in self.all.items() if name.casefold() in goal)


WHEN = re.compile(r"(?:(daily|tomorrow|\d{4}-\d\d-\d\d) )?([01]?\d|2[0-3]):([0-5]\d)")


class Later:
    """Work and reminders for a set time. They run only while P-Dive is open; what was missed is told, never done late."""
    MOST, LATE = 30, 600                    # entries, and seconds after which it counts as missed

    def __init__(self, path=None, clock=time.time):
        self._path, self._clock, self._lock, self.all = path, clock, threading.Lock(), []
        try:
            rows = json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else []
            self.all = [{"at": float(r["at"]), "text": str(r["text"])[:1000], "remind": r["remind"] is True, "daily": r["daily"] is True}
                        for r in rows[:self.MOST]]
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def add(self, text, minutes=None, when="", remind=False):
        """The time it will happen, or None if that is impossible."""
        now, daily = datetime.fromtimestamp(self._clock()), False
        if minutes is not None:
            at = now + timedelta(minutes=minutes)
        else:
            found = WHEN.fullmatch(when.strip().casefold())
            if not found:
                return None
            day, hour, minute = found[1], int(found[2]), int(found[3])
            daily = day == "daily"
            try:
                at = datetime.strptime(day, "%Y-%m-%d") if day and day[0].isdigit() else now
            except ValueError:
                return None
            at = at.replace(hour=hour, minute=minute, second=0, microsecond=0) + timedelta(days=day == "tomorrow")
            if at <= now and (daily or not day):
                at += timedelta(days=1)
        with self._lock:
            if at <= now or len(self.all) >= self.MOST:
                return None
            self.all.append({"at": at.timestamp(), "text": " ".join(text.split())[:1000], "remind": remind, "daily": daily})
            self.all.sort(key=lambda r: r["at"])
            self._write()
        return at

    def forget(self, text):
        """Take back one, by some of its words, or all of them. Returns how many."""
        words = text.strip().casefold()
        with self._lock:
            gone = [r for r in self.all if words == "all" or words in r["text"].casefold()]
            self.all = [r for r in self.all if r not in gone]
            self._write()
        return len(gone)

    def due(self):
        """[(entry, was it missed)] whose time has come. Daily ones move on to the next day."""
        now = self._clock()
        with self._lock:
            ready = [r for r in self.all if r["at"] <= now]
            if not ready:
                return []
            self.all = [r for r in self.all if r["at"] > now]
            for r in ready:
                if r["daily"]:
                    at = datetime.fromtimestamp(r["at"])
                    while at.timestamp() <= now:
                        at += timedelta(days=1)
                    self.all.append({**r, "at": at.timestamp()})
            self.all.sort(key=lambda r: r["at"])
            self._write()
        return [(r, now - r["at"] > self.LATE) for r in ready]

    @staticmethod
    def when(at):
        at = at if isinstance(at, datetime) else datetime.fromtimestamp(at)
        return at.strftime("%H:%M" if at.date() == datetime.now().date() else "%d %b, %H:%M")

    def _write(self):
        try:
            if self._path:
                self._path.write_text(json.dumps(self.all, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass
