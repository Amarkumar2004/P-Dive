"""The pets and their names. No microphone, no service: the sound is computed here."""
import time

import numpy as np
import pytest

from desktop import adopt, pets
from engines.interruption import StopSignal
from engines.voice import wake
from tests.test_brain import DONE, FakeDesktop, FakeVoice, Script, new_root

# A "word" is a row of vowels, each given by two resonances of the throat.
CHERRY = (500, 1900), (300, 2300), (480, 1800), (620, 1200), (300, 2500)
OTHER = (700, 1100), (400, 800), (650, 1000), (320, 900), (720, 1300)


def said(word, speed=1.0, pitch=120, loud=.3):
    long = int(.14*16000/speed)
    at = np.concatenate([np.linspace(a, b, long) for a, b in zip(word, (*word[1:], word[-1]))])
    turn, sound = 2*np.pi*pitch*np.arange(len(at))/16000, np.zeros(len(at))
    for n in range(1, 30):
        shape = sum(1/(1 + ((n*pitch - at[:, k])/90)**2) for k in (0, 1))
        sound += shape*np.sin(n*turn)
    return sound/np.abs(sound).max()*loud


def pcm(*parts, quiet=.9):
    still, rng = np.zeros(int(quiet*16000)), np.random.default_rng(3)
    sound = np.concatenate([still, *(x for part in parts for x in (part, still))])
    data = ((sound + rng.normal(0, .0005, len(sound)))*32767).astype("<i2").tobytes()
    return [data[n:n+3200] for n in range(0, len(data) - 3199, 3200)]


SPEEDS = 1, 1.06, .94, 1.03, .97


def sayings():
    return [wake.trimmed(b"".join(pcm(said(CHERRY, s)))) for s in SPEEDS]


def helper(chunks, closed=None):
    class Helper:
        def __init__(self, stop, mic):
            pass

        def chunks(self):
            yield from chunks

        def close(self):
            if closed is not None:
                closed.append(True)
    return Helper


def test_only_the_name_wakes_it_near_or_far_fast_or_slow():
    def wakes(*parts):
        ear = wake.Ear(sayings())
        return sum(ear(chunk) for chunk in pcm(*parts))
    assert wakes(said(CHERRY, 1.1)) == wakes(said(CHERRY, .9)) == wakes(said(CHERRY, 1, loud=.05)) == 1
    assert wakes(said(OTHER)) == wakes(said(OTHER, .8), said(OTHER[::-1])) == wakes() == 0
    assert wakes(said(CHERRY), said(OTHER), said(CHERRY, 1.05)) == 2


def test_five_equal_sayings_teach_the_name_and_an_odd_one_is_asked_again():
    seen, closed = [], []
    hooks = {k: lambda v=None, k=k: k == "level" or seen.append((k, v)) for k in ("level", "said", "again", "learned", "ended")}
    chunks = pcm(said(CHERRY), said(CHERRY, 1.05), said(OTHER), *(said(CHERRY, s) for s in (.95, 1.02, .98)))
    lesson = wake.Lesson(StopSignal(), hooks, helper=helper(chunks, closed))
    lesson.start()
    lesson.join(20)
    assert [row for row in seen if row[0] != "learned"] == [("said", 1), ("said", 2), ("again", "different"), ("said", 3), ("said", 4), ("said", 5),
                                                            ("ended", "ended")]
    learned = next(v for k, v in seen if k == "learned")
    assert len(learned) == wake.SAYINGS and closed == [True]


def test_what_is_kept_is_no_sound_and_a_broken_file_counts_for_nothing(tmp_path):
    path, known = tmp_path/"storage"/"pet-voice.npz", sayings()
    wake.save(known, path)
    back = wake.load(path)
    assert all(np.allclose(a, b) for a, b in zip(known, back)) and [p.name for p in path.parent.iterdir()] == [path.name]
    assert sum(map(np.size, back)) < 16000/2, "far too few numbers to be a recording"
    path.write_bytes(path.read_bytes()[:200])
    assert wake.load(path) is None and wake.load(tmp_path/"none.npz") is None
    wake.save(known[:3], path)
    assert wake.load(path) is None


def test_the_listener_for_the_name_stops_when_told_and_says_when_the_microphone_is_gone():
    seen = []
    hooks = {"woken": lambda: seen.append("woken"), "ended": seen.append}

    def run(made):
        listener = wake.Wake(sayings(), StopSignal(), hooks, helper=made)
        listener.start()
        listener.join(10)
    run(helper(pcm(said(OTHER), said(CHERRY))))
    assert seen == ["woken", "ended"]
    seen.clear()
    run(lambda stop, mic: 1/0)
    assert seen == ["no_mic"]


@pytest.mark.parametrize("kind", pets.PETS)
def test_every_pet_has_a_picture_for_every_state(kind):
    for state, (count, _) in pets.MOVES.items():
        image = pets.picture(kind, state, count - 1, 90, 2)
        assert image.size == (90, 90) and image.getpixel((0, 89))[3] == 0 and image.getpixel((45, 60))[3] == 255
        assert state == "held" or max(image.getpixel((x, 0))[3] for x in range(90)) < 200, "nothing is cut off at the top"


@pytest.mark.parametrize("kind", pets.PETS)
def test_no_two_designs_look_the_same(kind):
    looks = {pets.picture(kind, "idle", 8, 60, 0, coat, wear).tobytes() for coat in range(len(pets.COATS[kind])) for wear in pets.WEARS}
    assert len(pets.COATS[kind]) == 5 and len(looks) == 5*len(pets.WEARS)


def test_names_and_the_saved_pet(tmp_path):
    path = tmp_path/"storage"/"pet.json"
    assert adopt.load(path) is None
    home = adopt.Home("fox", "चेरी", True, False, 12, 3, "crown")
    assert adopt.save(home, path) and adopt.load(path) == home
    for broken in ("", "[]", '{"kind": "dragon"}', '{"kind": "fox", "x": "1"}', '{"legs": 4}', '{"coat": 5}', '{"coat": -1}', '{"wear": "boots"}'):
        path.write_text(broken, encoding="utf-8")
        assert adopt.load(path) is None
    path.write_text('{"kind": "fox", "name": "Rusty", "on": true, "wake": true, "x": 9}', encoding="utf-8")
    assert adopt.load(path) == adopt.Home("fox", "Rusty", x=9), "a pet from before the colours keeps its look"
    assert adopt.tidy("  Mr   Fox ") == "Mr Fox" and adopt.tidy(" ") == "Cherry" and len(adopt.tidy("x"*90)) == 20
    for text, rest in (("Hey Cherry, open Notepad", "open Notepad"), ("cherry YouTube kholo", "YouTube kholo"), ("Hey Cherry!", ""),
                       ("buy cherry pie", "buy cherry pie"), ("Cherrypick this", "Cherrypick this")):
        assert adopt.without_name(text, "Cherry") == rest
    assert adopt.without_name("हे चेरी, गाना चलाओ", "चेरी") == "गाना चलाओ"


class Hotkey:
    armed = True

    def __init__(self, callback, on_open=None):
        self.callback = callback

    def close(self):
        pass


def until(root, ready, seconds=6):
    limit = time.monotonic() + seconds
    while not ready() and time.monotonic() < limit:
        root.update()
        time.sleep(.01)
    assert ready()


@pytest.fixture
def made(tmp_path, monkeypatch):
    """An app with a pet that knows its name. Whatever listens for the name is kept in .ears"""
    from desktop.app import App
    ears, apps = [], []

    class Wake:
        def __init__(self, sayings, stop, hooks, mic=""):
            self.hooks, self.open = hooks, False
            ears.append(self)

        def start(self):
            self.open = True

        def close(self):
            self.open = False
    monkeypatch.setattr(wake, "Wake", Wake)
    path = tmp_path/"pet.json"

    def make(home=adopt.Home("kitten", "Mimi"), known=True):
        if home:
            adopt.save(home, path)
        if known:
            wake.save(sayings(), path.with_name("pet-voice.npz"))
        root = new_root()
        root.withdraw()
        voice = FakeVoice()
        voice.mic = ""
        app = App(root, desktop=FakeDesktop(), voice=voice, hotkey=Hotkey, agreed=tmp_path/"agreed.txt", connect=lambda: Script(DONE),
                  consent=lambda text: True, pet=path)
        app.ears, app.talks = ears, []

        def talk(on, live=None):
            app.talks.append(on)
            app.controller.live = object() if on else None
        app.controller.talk = talk
        apps.append(app)
        return app
    yield make
    for app in apps:
        app.controller.live = None
        app.close()


def test_the_pet_listens_for_its_name_and_the_name_opens_the_microphone(made):
    app = made()
    app._ears()
    assert app.pet.shown and len(app.ears) == 1 and app.ears[0].open and app.pet.state == "idle"
    app.ears[0].hooks["woken"]()
    until(app.root, lambda: app.talk.get())
    app._ears()
    assert app.talks[-1] is True and app._wake is None, "one thing at a time uses the microphone"
    app._on_live_ready(None)
    app._ears()
    assert app.pet.state == "listen"
    app._talked_at -= 61                                # nobody says anything
    app._ears()
    app._ears()
    assert app.talks[-1] is False and app.ears[-1].open and app.pet.state == "idle" and len(app.ears) == 2


def test_stop_everything_also_ends_the_listening_for_the_name(made):
    app = made()
    app._ears()
    app.hotkey.callback()
    until(app.root, lambda: app._hushed)
    app._ears()
    assert not app.ears[0].open and len(app.ears) == 1 and app.pet.state == "sleep"
    app._pet_clicked()
    app._ears()
    assert app.ears[-1].open and app.pet.state == "idle" and app.pill.shown and not app.pill.bubble


def test_a_hidden_pet_hears_nothing(made):
    app = made()
    app._ears()
    app.pet_on.set(False)
    app.toggle_pet()
    assert not app.pet.shown and app._wake is None and not app.ears[-1].open
    assert adopt.load(app._pet_path).on is False
    app.pet_on.set(True)
    app.toggle_pet()
    assert app.pet.shown and app.ears[-1].open


def test_without_a_taught_name_no_microphone_is_opened(made):
    app = made(known=False)
    app._ears()
    assert app.pet.shown and not app.ears and app.pet.state == "sleep"


def test_a_lost_microphone_is_not_tried_again_at_once(made):
    app = made()
    app._ears()
    app.ears[0].hooks["ended"]("no_mic")
    until(app.root, lambda: app._wake is None)
    app._ears()
    assert len(app.ears) == 1 and app.pet.state == "sleep"


def test_the_pet_shows_the_work_and_says_what_happens(made):
    app = made()
    for state, move in (("thinking", "think"), ("working", "work"), ("asking", "ask"), ("paused", "wait")):
        app._on_state(state)
        app._ears()
        assert app.pet.state == move
    app._on_ask(("Delete it?", True))
    assert app.pill.shown and app.pill.bubble and [b["text"] for b in app.pill.choice.winfo_children()] == ["Yes", "No"]
    assert app.pill.choice.winfo_manager() and not app.pill.line.winfo_manager()
    app._on_ask(None)
    app._on_finished("stuck")
    assert not app.pet._glad
    app._on_finished("ok")
    assert app.pet._glad
    app._on_state("idle")
    app.pill._clear()
    assert not app.pill.shown and app.pet.shown
    app._on_open(None)
    assert app.pill.shown and app.pill.line.winfo_manager()


def test_the_name_in_front_of_an_order_is_left_out(made):
    app, sent = made(), []
    app.controller.submit = lambda text, **how: sent.append(text)
    app._on_spoken("Hey Mimi")
    app._on_spoken("Hey Mimi, open Notepad")
    assert sent == ["open Notepad"] and app.controller.called == "Mimi"


def test_the_pet_is_not_in_pictures_of_the_screen_and_lands_above_the_taskbar(made):
    app = made()
    until(app.root, lambda: app.pet.y == app.pet._ground()[2])
    assert app.pet.hidden_from_pictures
    left, _, right, bottom = pets.floor(app.pet.x, app.pet.y)
    assert left <= app.pet.x <= right - app.pet.side and app.pet.y + app.pet.side <= bottom + app.pet.side*.03


def test_the_first_page_chooses_names_and_teaches(made, monkeypatch):
    app, lessons, then = made(home=None, known=False), [], []

    class Lesson:
        def __init__(self, stop, hooks, mic=""):
            self.hooks, self.open = hooks, None
            lessons.append(self)

        def start(self):
            self.open = True

        def close(self):
            self.open = False
    monkeypatch.setattr(wake, "Lesson", Lesson)
    assert app.home is None and app.pet is None
    app.adopt(then=lambda: then.append(True))
    page = app.adopting
    page.pick("fox")
    page.paint(1)
    page.pick("panda")
    page.paint(4)
    page.put_on("glasses")
    page.name.entry.delete(0, "end")
    page.name.entry.insert(0, "Bholu")
    page.teach()
    assert not lessons, "the microphone waits for the button"
    page.listen()
    page.listen()
    assert [x.open for x in lessons] == [False, True]
    lessons[0].hooks["learned"](sayings())              # too late: that lesson was closed
    for n in range(1, 6):
        lessons[1].hooks["said"](n)
    lessons[1].hooks["learned"](sayings())
    until(app.root, lambda: then)
    assert app.home == adopt.load(app._pet_path) == adopt.Home("panda", "Bholu", coat=4, wear="glasses") and app.pet.shown
    assert (app.pet.kind, app.pet.coat, app.pet.wear) == ("panda", 4, "glasses")
    assert app._wake is app.ears[-1] and app.adopting is None and "Bholu" in app.pill.text["text"]
    app.adopt()                                         # a new name must be taught again
    app.adopting.name.entry.insert("end", "2")
    app.adopting.teach()
    app.adopting._finish(None)
    assert not app._sayings and not app.home.wake and not app._pet_path.with_name("pet-voice.npz").exists() and app._wake is None


def test_not_now_is_remembered_and_the_bar_works_as_before(made):
    app = made(home=None, known=False)
    app.adopt()
    app.adopting.close()
    assert adopt.load(app._pet_path).on is False and app.pet is None
    app.small()
    assert app.pill.shown and not app.pill.bubble and app.pill.line.winfo_manager()
