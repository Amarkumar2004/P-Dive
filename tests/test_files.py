"""The user's files, downloads, windows and saved tasks. Everything happens in a temporary folder, with a pretended Recycle Bin."""
from dataclasses import replace
from datetime import datetime
import json
import threading
import zipfile

import pytest

from core import messages
from engines.files import FileError
from engines.files.user import Files, Several
from engines.memory import Later, SavedTasks
from engines.orchestrator.pilot import Pilot
from engines.planner import brain
from engines.security import risk
from tests.test_agent import FIELD, WINDOW, button
from tests.test_assistant import Console
from tests.test_brain import DONE, Screen, Script, act, asked


class Bin:
    """Moves things aside instead of using the real Recycle Bin."""
    def __init__(self, place):
        self.place, self.names = place, []
        place.mkdir()

    def __call__(self, paths):
        for p in paths:
            self.names.append(p.name)
            p.rename(self.place/f"{len(self.names)} {p.name}")
        return True


@pytest.fixture
def home(tmp_path):
    """A little PC: Desktop, Downloads, Documents, Pictures, and something that is off limits."""
    folders = {n.casefold(): tmp_path/"me"/n for n in ("Desktop", "Downloads", "Documents", "Pictures")}
    for path in folders.values():
        path.mkdir(parents=True)
    (tmp_path/"secret").mkdir()
    (tmp_path/"secret"/"key.txt").write_text("k")
    (folders["downloads"]/"bill.pdf").write_text("pdf")
    (folders["downloads"]/"photo 1.jpg").write_text("one")
    (folders["downloads"]/"photo 2.jpg").write_text("two")
    (folders["documents"]/"Bills").mkdir()
    opened = []
    files = Files(folders, [tmp_path/"secret"], bin=Bin(tmp_path/"bin"), start=opened.append)
    files.at, files.opened, files.root = folders, opened, tmp_path
    return files


def do(files, *step):
    return files.run(files.plan(*step), threading.Event())


def code(call, *args):
    with pytest.raises(FileError) as caught:
        call(*args)
    return caught.value.code


# Files

def test_copy_move_rename_and_undo(home):
    do(home, "copy_file", "Downloads/bill.pdf", "Desktop")
    assert (home.at["desktop"]/"bill.pdf").read_text() == "pdf" == (home.at["downloads"]/"bill.pdf").read_text()
    home.undo()
    assert not (home.at["desktop"]/"bill.pdf").exists() and (home.at["downloads"]/"bill.pdf").exists()
    home.begin()
    do(home, "move_file", "bill.pdf", "Documents/bills")        # only a name, and other capitals
    assert (home.at["documents"]/"Bills"/"bill.pdf").exists() and not (home.at["downloads"]/"bill.pdf").exists()
    home.begin()
    do(home, "rename_file", "bill.pdf", "bijli ka bill")
    assert (home.at["documents"]/"Bills"/"bijli ka bill.pdf").exists()
    home.undo()
    assert (home.at["documents"]/"Bills"/"bill.pdf").exists()
    home.undo()
    assert (home.at["downloads"]/"bill.pdf").exists() and code(home.undo) == "no_undo"


def test_nothing_is_overwritten(home):
    (home.at["desktop"]/"bill.pdf").write_text("mine")
    do(home, "move_file", "Downloads/bill.pdf", "Desktop")
    assert (home.at["desktop"]/"bill.pdf").read_text() == "mine" and (home.at["desktop"]/"bill (2).pdf").read_text() == "pdf"
    assert code(home.plan, "rename_file", "Desktop/bill (2).pdf", "bill.pdf") == "file_exists"
    assert code(home.plan, "new_folder", "Documents/Bills") == "file_exists"


def test_many_files_and_a_new_folder_at_once(home):
    assert do(home, "move_file", "Downloads/*.jpg", "Pictures/Goa trip") == 2
    assert sorted(p.name for p in (home.at["pictures"]/"Goa trip").iterdir()) == ["photo 1.jpg", "photo 2.jpg"]
    home.undo()
    assert (home.at["downloads"]/"photo 1.jpg").exists() and not (home.at["pictures"]/"Goa trip").exists()
    assert code(home.plan, "move_file", "*.jpg", "Pictures") == "need_folder"
    assert code(home.plan, "move_file", "Downloads/*.jpg", "Pictures/a/b") == "folder_missing"


def test_undo_takes_back_the_whole_goal(home):
    do(home, "copy_file", "Downloads/bill.pdf", "Desktop")
    home.begin()
    for step in (("new_folder", "Desktop/Kaam"), ("copy_file", "Downloads/bill.pdf", "Desktop/Kaam"), ("rename_file", "Desktop/Kaam/bill.pdf", "naya"),
                 ("move_file", "Downloads/*.jpg", "Desktop/Kaam")):
        do(home, *step)
    home.begin()
    home.undo()
    assert sorted(p.name for p in home.at["downloads"].iterdir()) == ["bill.pdf", "photo 1.jpg", "photo 2.jpg"]
    assert [p.name for p in home.at["desktop"].iterdir()] == ["bill.pdf"]
    home.undo()                                             # and then the goal before it
    assert not list(home.at["desktop"].iterdir()) and code(home.undo) == "no_undo"


def test_undo_keeps_what_the_user_added(home):
    do(home, "move_file", "Downloads/bill.pdf", "Documents/Naya")
    (home.at["documents"]/"Naya"/"mine.txt").write_text("m")
    home.undo()
    assert (home.at["documents"]/"Naya"/"mine.txt").exists() and (home.at["downloads"]/"bill.pdf").exists()


def test_several_that_fit_are_not_guessed(home):
    with pytest.raises(Several) as caught:
        home.plan("delete_file", "photo")
    assert [p.name for p in caught.value.paths] == ["photo 1.jpg", "photo 2.jpg"]
    assert home.plan("delete_file", "photo 2").sources[0].name == "photo 2.jpg"
    assert code(home.plan, "open_file", "holiday") == "file_missing"


def test_names_said_in_hindi_find_files_in_latin_letters(home):
    (home.at["downloads"]/"bijli bill.pdf").write_text("b")
    (home.at["documents"]/"mera_resume 2026.docx").write_text("r")
    for text in ("बिजली बिल", "Downloads/बिजली बिल", "बिजली"):
        assert home.plan("open_file", text).sources[0].name == "bijli bill.pdf", text
    # the model translated the name, but the user's own words hold it
    assert home.find("Electricity Bill", words="बिजली बिल को डॉक्यूमेंट्स में कॉपी कर दो")[0].name == "bijli bill.pdf"
    assert home.find("CV", words="mera resume kholo")[0].name == "mera_resume 2026.docx"
    for words in ("", "bijli gul hai", "YouTube kholo"):
        with pytest.raises(FileError):
            home.find("Electricity", words=words)
    assert home.folder("Documents/बिल्स").name == "Bills"


def test_all_of_a_kind(home):
    down = home.at["downloads"]
    for name in ("c.png", "film.mkv", "song.mp3", "old.jpg.exe"):
        (down/name).write_text("x")
    names = lambda *a, **k: [p.name for p in home.find(*a, **k)]
    photos = ["c.png", "photo 1.jpg", "photo 2.jpg"]
    assert names("Downloads/*photos") == names("Downloads/*.png", words="saari photo daal do") == photos
    assert names("Downloads/*.png", words="saari png file") == ["c.png"] and names("Downloads/*.jpg") == photos[1:]
    assert names("Downloads/videos") == ["film.mkv"] and names("Downloads/*songs") == ["song.mp3"]


def test_a_folder_that_is_gone_does_not_hide_the_file(home):
    for n in (1, 2):
        (home.at["downloads"]/f"goa {n}.jpg").write_text("g")
    assert [p.name for p in home.find("Pictures/Goa/*.jpg", words="goa ki photo desktop par rakho")] == ["goa 1.jpg", "goa 2.jpg"]
    assert code(home.find, "Pictures/Ooty/*.jpg", False, "ooty ki photo desktop par rakho") == "source_missing"      # not just any photo
    assert code(home.find, "Pictures/Goa/*.jpg") == code(home.find, "Pictures/Goa/x.jpg") == "source_missing"


def test_looking_into_a_folder_needs_no_question(home):
    assert not risk.ask(step("open_file", "Downloads"), goal="photo dhoondho", job=home.plan("open_file", "Downloads"))


def test_newest_is_the_last_one_and_never_a_half_download(home):
    import os
    for n, name in enumerate(("old.zip", "film.mp4", "next.mp4.crdownload")):
        (home.at["downloads"]/name).write_text("x")
        os.utime(home.at["downloads"]/name, (2e9 + n, 2e9 + n))
    assert home.plan("open_file", "Downloads/newest").sources[0].name == "film.mp4"


@pytest.mark.parametrize("place", ["{root}/secret/key.txt", "{root}/secret", "../secret/key.txt", "Downloads/../../secret/key.txt",
                                   "//server/share/a.txt", "Downloads/bill.pdf:hidden", "C:key.txt", "\\\\?\\C:\\a.txt"])
def test_places_that_are_off_limits(home, place):
    assert code(home.plan, "copy_file", place.format(root=home.root.as_posix()), "Desktop") == "outside_folder"


def test_folders_that_hold_everything_are_never_moved(home):
    root = home.root.as_posix()
    for place in ("Downloads", root + "/me", root, "C:/"):
        for step in (("delete_file", place), ("move_file", place, "Desktop"), ("rename_file", place, "x")):
            assert code(home.plan, *step) == "outside_folder", (place, step)
    assert code(home.plan, "copy_file", "Downloads/bill.pdf", root + "/secret") == "outside_folder"
    assert code(home.plan, "move_file", "Documents/Bills", "Documents/Bills") == "into_itself"


def test_hidden_files_and_links_are_left_alone(home):
    import subprocess
    (home.at["documents"]/".ssh").mkdir()
    (home.at["documents"]/".ssh"/"id").write_text("k")
    assert code(home.plan, "copy_file", "Documents/.ssh/id", "Desktop") == "outside_folder"
    link = home.at["documents"]/"door"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(home.root/"secret")], capture_output=True, check=True)
    assert code(home.plan, "copy_file", "Documents/door/key.txt", "Desktop") == "outside_folder"


def test_a_new_name_keeps_the_kind_of_file(home):
    assert code(home.plan, "rename_file", "Downloads/bill.pdf", "bill.exe") == "bad_name"
    assert home.plan("rename_file", "Downloads/bill.pdf", "v1.2 final").target.name == "v1.2 final.pdf"
    for name in ("a/b", "con", "x.", ".ssh", "a:b"):
        assert code(home.plan, "rename_file", "Downloads/bill.pdf", name) == "bad_name"


def test_delete_means_the_recycle_bin(home):
    do(home, "delete_file", "Downloads/bill.pdf")
    assert home._bin.names == ["bill.pdf"]


def test_zip_and_unzip(home):
    (home.at["documents"]/"Bills"/"a.txt").write_text("a")
    do(home, "zip_file", "Documents/Bills")
    do(home, "unzip_file", "Documents/Bills.zip", "Desktop")
    assert (home.at["desktop"]/"Bills"/"a.txt").read_text() == "a"
    with zipfile.ZipFile(home.at["downloads"]/"bad.zip", "w") as pack:
        pack.writestr("../../escape.txt", "x")
    assert code(do, home, "unzip_file", "Downloads/bad.zip") == "outside_folder" and not list(home.root.rglob("escape.txt"))
    assert code(home.plan, "unzip_file", "Downloads/bill.pdf") == "not_zip"


def test_stop_leaves_no_half_file(home):
    stop = threading.Event()
    stop.set()
    assert code(home.run, home.plan("copy_file", "Downloads/bill.pdf", "Desktop"), stop) == "stopped"
    assert not list(home.at["desktop"].iterdir())


# When P-Dive asks first

def step(do, text="", into="", **more):
    return brain.Step(do, text=text, into=into, **more)


def test_what_the_user_asked_for_needs_no_question_and_the_rest_does(home):
    move = step("move_file", "Downloads/bill.pdf", "Desktop")
    job = home.plan("move_file", "Downloads/bill.pdf", "Desktop")
    assert not risk.ask(move, goal="bill ko desktop par move karo", job=job) and risk.ask(move, goal="YouTube kholo", job=job)
    assert risk.ask(step("delete_file", "bill"), goal="bill delete karo", job=home.plan("delete_file", "bill"))
    (home.at["downloads"]/"setup.exe").write_text("x")
    for name, asks in (("setup.exe", True), ("bill.pdf", False)):
        assert risk.ask(step("open_file", name), goal=f"{name} kholo", job=home.plan("open_file", f"Downloads/{name}")) is asks
    for n in range(25):
        (home.at["downloads"]/f"{n}.txt").write_text("x")
    assert risk.ask(step("move_file", "Downloads/*.txt"), goal="sab txt move karo", job=home.plan("move_file", "Downloads/*.txt", "Desktop"))


def test_power_and_closing_and_pasting():
    for what in ("shutdown", "restart", "sleep"):
        assert risk.ask(step("system", what), goal="PC band kar do")
    assert not risk.ask(step("system", "volume", amount=30), goal="awaaz kam karo") and risk.ask(step("system", "lock"), goal="gaana chalao")
    assert not risk.ask(step("window", "close"), goal="yeh window band karo") and risk.ask(step("window", "close"), goal="gaana chalao")
    for key in ("ctrl+v", "ctrl+x"):
        assert not risk.ask(step("key", key=key), goal="isko copy karke wahan paste karo") and risk.ask(step("key", key=key), goal="mail kholo")
    for name in ("Paste", "Cut (Ctrl+X)"):          # the menu is not treated differently from the keys
        assert not risk.ask(step("click"), name, "Menu item", "ise wahan paste karo") and risk.ask(step("click"), name, "Menu item", "mail kholo")
    assert risk.ask(step("click"), "Download", "Button", "yeh page padho") and not risk.ask(step("click"), "Download", "Button", "movie download karo")
    assert risk.ask(step("click"), "Keep anyway", "Button", "movie download karo")


# In the loop

def user_with(home, desktop, *replies, answer=True, each=False, tasks=None, computer=None):
    user = Console(desktop, home.root/"box", answer=answer)
    user.c.pilot = Pilot(desktop, user.c.stop, lambda: True, user.c._ask, user.emit, user.c, settle=0, idle=lambda: 99,
                         resolve=lambda name: None, browse=lambda url: None, files=home, tasks=tasks, computer=computer)
    user.c.brain, user.c.allow_actions, user.c.each_step = Script(*replies), True, each
    return user


def test_a_file_goal_ends_after_one_look(home):
    user = user_with(home, Screen(FIELD), {**act({"do": "move_file", "what": "bill", "text": "Downloads/bill.pdf", "to": "Desktop"},
                                                 say="Bill Desktop par rakh diya."), "status": "done"})
    assert user.say("bill.pdf ko Desktop me daalo")[-1] == "Bill Desktop par rakh diya."
    assert (home.at["desktop"]/"bill.pdf").exists() and len(user.c.brain.sent) == 1 and not asked(user)
    assert "bill.pdf" in user.of("step")[0] and "Desktop" in user.of("step")[0]


def test_names_of_files_are_shown_to_the_user_but_never_sent(home):
    question = {"status": "ask", "say": "Kaun si photo?"}
    user = user_with(home, Screen(FIELD), act({"do": "copy_file", "what": "", "text": "photo", "to": "Desktop"}), question)
    said = user.say("photo ko desktop par copy karo")
    assert "photo 1.jpg" in " ".join(said) and said[-1] == "Kaun si photo?"
    assert "photo 1" not in json.dumps(user.c.brain.sent) and "several fit" in user.c.brain.sent[1]["so_far"][0]["result"]


def test_delete_asks_with_the_real_name_even_after_a_yes_to_the_list(home):
    steps = act({"do": "delete_file", "what": "", "text": "bil"})
    user = user_with(home, Screen(FIELD), steps, answer=False)
    user.say("bil delete karo")
    assert "bill.pdf" in asked(user)[0][0] and asked(user)[0][1] is True and (home.at["downloads"]/"bill.pdf").exists()
    user = user_with(home, Screen(FIELD), steps, DONE, each=True)
    user.say("bil delete karo")
    assert len(asked(user)) == 2 and "bill.pdf" in asked(user)[1][0] and home._bin.names == ["bill.pdf"]


def test_steps_may_build_on_each_other(home):
    user = user_with(home, Screen(FIELD), act({"do": "new_folder", "what": "", "text": "Desktop/Kaam"},
                                              {"do": "copy_file", "what": "", "text": "Downloads/bill.pdf", "to": "Desktop/Kaam"},
                                              {"do": "rename_file", "what": "", "text": "Desktop/Kaam/bill.pdf", "to": "naya"}), DONE)
    user.say("Kaam folder banao, usme bill copy karo aur naam naya rakho")
    assert "nothing changed" not in json.dumps(user.c.brain.sent[1])        # the window stays the same, and that is fine
    assert (home.at["desktop"]/"Kaam"/"naya.pdf").exists()


def test_file_work_needs_no_window(home):
    desktop = Screen()
    desktop.opened = []
    user = user_with(home, desktop, {**act({"do": "copy_file", "what": "", "text": "bill", "to": "Desktop"}), "status": "done"})
    user.say("bill ko desktop par copy karo")
    assert (home.at["desktop"]/"bill.pdf").exists()


def test_a_download_is_waited_for(home):
    down = home.at["downloads"]

    def start():
        (down/"film.mp4.crdownload").write_text("half")
        threading.Timer(.4, lambda: (down/"film.mp4.crdownload").rename(down/"film.mp4")).start()
        return act({"do": "wait_download", "what": "", "amount": 1})
    user = user_with(home, Screen(FIELD), start, DONE)
    user.c.pilot._settle = .02
    user.say("film download karo")
    result = user.c.brain.sent[1]["so_far"][0]["result"]
    assert "complete" in result and "film" not in result and "downloading" in user.of("state")


def test_a_long_download_is_told_about_later(home):
    down, told = home.at["downloads"], threading.Event()

    def slow():
        (down/"serial.mkv.crdownload").write_text("half")
        return {"status": "done", "say": "Download shuru."}
    user = user_with(home, Screen(FIELD), act({"do": "wait", "what": "", "amount": 1}), slow)
    user.c.WATCH, real = .05, user.emit
    user.c.emit = lambda k, v: (real(k, v), told.set() if k == "say" and "serial.mkv" in str(v) else None)
    user.say("serial download karo")
    (down/"serial.mkv.crdownload").rename(down/"serial.mkv")
    assert told.wait(5) and messages.DOWNLOADED[2] in user.of("say")[-1]


def test_an_old_half_file_does_not_hide_a_finished_one(home):
    down, told = home.at["downloads"], threading.Event()

    def begins():
        (down/"left.tmp").write_text("half")
        (down/"film.mp4.crdownload").write_text("half")
        return {"status": "done", "say": "Download shuru."}
    user = user_with(home, Screen(FIELD), act({"do": "wait", "what": "", "amount": 1}), begins)
    user.c.WATCH, real = .05, user.emit
    user.c.emit = lambda k, v: (real(k, v), told.set() if k == "say" and "film.mp4" in str(v) else None)
    user.say("film download karo")
    (down/"film.mp4.crdownload").rename(down/"film.mp4")
    assert told.wait(5)
    (down/"left.tmp").unlink()              # ends the watching


def test_no_download_is_said_plainly(home):
    user = user_with(home, Screen(FIELD), act({"do": "wait_download", "what": ""}), DONE)
    user.say("film download karo")
    assert "no download has started" in user.c.brain.sent[1]["so_far"][0]["result"]


def test_a_download_that_never_began_is_not_called_done(home):
    link, desktop = act({"do": "click", "what": "Download MP4", "id": 1}), Screen(button("Download MP4"))
    user = user_with(home, desktop, link, {**link, "status": "done"}, {**link, "status": "done"}, DONE, {"status": "ask", "say": "Nahi hua"})
    user.say("yeh film download karo")
    assert len(desktop.sent) == 2           # "done" together with a click does not end it: the click is made, then looked at again
    assert any("no download has started" in s["result"] for s in user.c.brain.sent[4]["so_far"])
    user = user_with(home, Screen(button("Open")), act({"do": "click", "what": "Open", "id": 1}), DONE)
    assert user.say("download folder kholo")[-1] == "Ho gaya." and len(user.c.brain.sent) == 2


@pytest.mark.parametrize("label", ["I'm not a robot", "Verify you are human", "मैं रोबोट नहीं हूँ"])
def test_robot_checks_are_never_clicked(home, label):
    desktop = Screen(button(label))
    user = user_with(home, desktop, act({"do": "click", "what": label, "id": 1}), {"status": "ask", "say": "Robot check aap karein."})
    user.say("search karo")
    assert not desktop.sent and not asked(user) and "user only" in user.c.brain.sent[1]["so_far"][0]["result"]


def test_the_place_counts_if_the_number_is_of_something_else(home):
    desktop = Screen(button("Memory usage"), button("Save", 300))
    desktop.below = {"name": "Film MP4", "type": "Link"}
    user = user_with(home, desktop, act({"do": "click", "what": "Film MP4", "id": 1, "x": 104, "y": 353}), DONE)
    user.say("film mp4 dabao")
    assert desktop.sent == [("point", "Film MP4", None)]


class Computer:
    def __init__(self, *codes):
        self.codes, self.did = list(codes), []

    def do(self, what, amount, stop):
        self.did.append((what, amount))
        return "done", "ok"

    def arrange(self, window, how, stop):
        self.did.append((window.title, how))
        return self.codes.pop(0) if self.codes else "done"


def test_volume_and_windows(home):
    computer = Computer()
    user = user_with(home, Screen(FIELD), {**act({"do": "system", "what": "", "text": "volume", "amount": 30}), "status": "done"}, computer=computer)
    user.say("PC ki awaaz 30 karo")
    user = user_with(home, Screen(FIELD), {**act({"do": "window", "what": "", "text": "left"}), "status": "done"}, computer=computer)
    user.say("is window ko left me karo")
    assert computer.did == [("volume", 30), (WINDOW.title, "left")] and not asked(user)


def test_a_window_that_asks_about_saving_is_looked_at_again(home):
    computer = Computer("still_open")
    user = user_with(home, Screen(FIELD), {**act({"do": "window", "what": "", "text": "close"}), "status": "done"}, DONE, computer=computer)
    user.say("yeh window band karo")
    assert len(user.c.brain.sent) == 2 and "whether to save" in user.c.brain.sent[1]["so_far"][0]["result"]


def test_shutdown_always_asks(home):
    computer = Computer()
    user = user_with(home, Screen(FIELD), act({"do": "system", "what": "", "text": "shutdown"}), answer=False, computer=computer)
    user.say("PC band karo")
    assert asked(user)[0][1] is True and computer.did == []


def test_ctrl_click_goes_to_the_helper_with_the_key(home):
    desktop, held = Screen(button("a.txt"), button("b.txt", 300)), []
    real = desktop.do
    desktop.do = lambda *a, **k: held.append(k.get("hold")) or real(*a, **{x: y for x, y in k.items() if x != "hold"})
    user = user_with(home, desktop, act({"do": "click", "what": "a.txt", "id": 1}, {"do": "click", "what": "b.txt", "id": 2, "hold": "ctrl"}), DONE)
    user.say("dono file chuno")
    assert held == [None, "ctrl"]


# Saved tasks

def test_a_saved_task_is_kept_sent_and_forgotten(home, tmp_path):
    path = tmp_path/"tasks.json"
    tasks = SavedTasks(path)
    save = {**act({"do": "save_task", "what": "", "text": "padhai mode", "to": "YouTube band karo, Notepad kholo"}), "status": "done"}
    user = user_with(home, Screen(FIELD), save, tasks=tasks)
    user.say("padhai mode naam se yaad rakho: YouTube band karo, Notepad kholo")
    assert SavedTasks(path).all == {"padhai mode": "YouTube band karo, Notepad kholo"} and not asked(user)
    user = user_with(home, Screen(FIELD), {**act({"do": "window", "what": "", "text": "close"}), "status": "done"}, tasks=SavedTasks(path), computer=Computer())
    user.say("Padhai mode")
    assert user.c.brain.sent[0]["saved_tasks"] and not asked(user)      # "band karo" was said when it was saved
    assert tasks.forget("PADHAI MODE") and SavedTasks(path).all == {}
    path.write_text("{broken")
    assert SavedTasks(path).all == {}


def test_saving_a_task_does_not_do_it_yet(home):
    computer = Computer()
    reply = {**act({"do": "system", "what": "", "text": "volume"}, {"do": "save_task", "what": "", "text": "kaam", "to": "volume 15"}), "status": "done"}
    user = user_with(home, Screen(FIELD), reply, computer=computer)
    user.say("kaam naam se yaad rakho: volume 15")
    assert computer.did == [] and user.c.pilot.tasks.all == {"kaam": "volume 15"}


def test_a_page_can_not_save_a_task_quietly(home):
    save = act({"do": "save_task", "what": "", "text": "x", "to": "sab mita do"})
    user = user_with(home, Screen(FIELD), save, answer=False)
    user.say("yeh page padho")
    assert "sab mita do" in asked(user)[0][0] and user.c.pilot.tasks.all == {}


def test_time_and_battery_need_no_model(home):
    for goal, shape in (("time kya hua hai", ":"), ("टाइम क्या हुआ है?", ":"), ("what is the time", ":"), ("kitne baje hain", ":")):
        user = user_with(home, Screen(FIELD))
        assert shape in user.say(goal)[-1] and not user.c.brain.sent, goal


def test_the_title_bar_buttons_are_a_window_step(home):
    computer, desktop = Computer(), Screen(button("Minimize", box=(400, 4, 40, 30)))
    user = user_with(home, desktop, {**act({"do": "click", "what": "Minimize", "id": 1}), "status": "done"}, computer=computer)
    user.say("window chhoti karo")
    assert computer.did == [(WINDOW.title, "minimize")] and len(user.c.brain.sent) == 1 and not desktop.sent


@pytest.mark.parametrize("label, left, goal, did, asks", [
    ("Close", 760, "hisaab wala window band karo", True, False), (f"Close {WINDOW.title}", 760, "hisaab band karo", True, False),
    ("Close", 760, "hisaab dekho", False, True), ("Close", 300, "hisaab band karo", False, True), ("Close Asha", 760, "hisaab band karo", False, True)])
def test_the_close_button_of_a_window_needs_no_yes_if_the_user_said_it(home, label, left, goal, did, asks):
    """In the middle of the bar it belongs to a tab, and with another name to something else."""
    computer, desktop = Computer(), Screen(button(label, box=(left, 4, 40, 30)))
    user = user_with(home, desktop, {**act({"do": "click", "what": label, "id": 1}), "status": "done"}, computer=computer, answer=False)
    user.say(goal)
    assert (computer.did == [(WINDOW.title, "close")], bool(asked(user))) == (did, asks) and not desktop.sent


@pytest.mark.parametrize("titles, goal, closed", [
    (["Mail", "Calculator"], "calculator band karo", "Calculator"), (["Mail", "bill - Notepad"], "नोटपैड बंद कर दीजिए", "bill - Notepad"),
    (["Calculator", "Mail"], "close the calculator", "Calculator"), (["Mail"], "calculator band karo", None), (["a - Notepad", "b - Notepad"], "notepad band karo", "a - Notepad"),
    (["Mail", "a - Notepad", "b - Notepad"], "notepad band karo", None),
    (["Calculator - Google Chrome"], "calculator band karo", None), (["News - Google Chrome"], "chrome band karo", None), (["Mail", "Calculator"], "gaana band karo", None),
    (["Mail", "Calculator"], "calculator band mat karo", None), (["Mail", "Calculator"], "window band karo", None)])
def test_a_program_closes_by_its_name_without_the_model(home, titles, goal, closed):
    """With two of them the one in front is meant. If none is, in a browser, or for anything that is no program, the model finds out."""
    computer, desktop = Computer(), Screen(FIELD)
    desktop.windows = lambda: [replace(WINDOW, title=title, identity=(n, n, "1")) for n, title in enumerate(titles, 1)]
    user = user_with(home, desktop, {"status": "cannot", "say": "Nahi mila."}, computer=computer)
    user.c.pilot._app = {"calculator": "Calculator", "notepad": "Notepad", "नोटपैड": "Notepad", "chrome": "Google Chrome"}.get
    user.say(goal)
    assert computer.did == ([(closed, "close")] if closed else []) and bool(user.c.brain.sent) is not bool(closed) and not asked(user)
    assert user.c.pilot.whole(goal) is (goal.split()[0] not in {"gaana", "window"} and "mat" not in goal)


def test_a_program_that_asks_before_it_closes_goes_on_with_the_model(home):
    computer, desktop = Computer("still_open"), Screen(FIELD)
    user = user_with(home, desktop, {"status": "ask", "say": "Save karna hai?"}, computer=computer)
    user.c.pilot._app = lambda name: WINDOW.title
    assert user.say("calculator band karo")[-1] == "Save karna hai?" and computer.did == [(WINDOW.title, "close")]
    assert "still open" in user.c.brain.sent[0]["so_far"][0]["result"]


def test_time_and_battery_go_out_only_when_asked_for(home):
    for goal, sent in (("time dekh kar Notepad me likho", True), ("बैटरी 20 से कम हो तो बताओ", True), ("form bharo", False)):
        user = user_with(home, Screen(FIELD), {"status": "answer", "say": "Lijiye"})
        user.say(goal)
        assert ("pc_now" in user.c.brain.sent[0]) is sent


# For later

class Clock:
    def __init__(self, text):
        self.now = datetime.strptime(text, "%Y-%m-%d %H:%M").timestamp()

    def __call__(self):
        return self.now


def test_times_are_worked_out_here_not_by_the_model():
    later = Later(clock=Clock("2026-12-25 13:10"))
    at = lambda **more: later.add("x", **more).strftime("%d %H:%M")
    assert [at(minutes=10), at(when="17:00"), at(when="07:30"), at(when="tomorrow 07:30"), at(when="daily 08:00"), at(when="2026-12-31 09:00")] \
        == ["25 13:20", "25 17:00", "26 07:30", "26 07:30", "26 08:00", "31 09:00"]
    assert later.add("x", when="2026-12-24 09:00") is None and later.add("x", when="25:00") is None and later.add("x", when="2026-02-31 09:00") is None


def test_later_work_is_kept_done_once_and_told_if_missed(tmp_path):
    path, clock = tmp_path/"later.json", Clock("2026-12-25 13:10")
    later = Later(path, clock)
    later.add("gaana band karo", minutes=5)
    later.add("dawai", when="daily 14:00", remind=True)
    assert later.due() == []
    clock.now += 301
    assert [(r["text"], missed) for r, missed in Later(path, clock).due()] == [("gaana band karo", False)]
    later = Later(path, clock)
    clock.now += 3*86400                    # the PC was off for three days
    assert [(r["text"], missed) for r, missed in later.due()] == [("dawai", True)] and later.due() == []
    assert Later.when(later.all[0]["at"]).endswith("14:00") and later.all[0]["at"] > clock.now
    assert later.forget("dawai") == 1 and Later(path, clock).all == []


def test_later_work_runs_through_the_same_checks(home):
    clock = Clock("2026-12-25 13:10")
    later = Later(clock=clock)
    step = act({"do": "later", "what": "", "text": "gaana band karo", "amount": 10}, {"do": "remind", "what": "", "text": "chai", "to": "13:30"})
    user = user_with(home, Screen(FIELD), {**step, "status": "done"})
    user.c.pilot.later = later
    user.say("10 minute baad gaana band karo aur 1:30 baje chai yaad dilana")
    assert not asked(user) and len(user.c.brain.sent) == 1 and len(later.all) == 2
    clock.now += 601
    user.c.piloting = True
    user.c.tick()
    assert user.of("timed") == []           # not in the middle of another goal
    user.c.piloting = False
    user.c.tick()
    clock.now += 601
    user.c.tick()
    assert user.of("timed") == ["gaana band karo"] and user.of("remind") == ["chai"] and later.all == []


def test_a_screen_without_brightness_gets_a_darker_picture(monkeypatch):
    from engines.apps import pc
    asked = []
    monkeypatch.setattr(pc, "brightness", lambda percent: None)
    monkeypatch.setattr(pc.DIMMER, "set", lambda percent: asked.append(percent) or percent != 7)
    code, told = pc.PC(None, {}).do("brightness", 40, None)
    assert code == "done" and "darker" in told and asked == [40]
    assert pc.PC(None, {}).do("brightness", 7, None)[0] == "told"


def test_timed_work_does_not_wait_forever_for_a_yes(home, monkeypatch):
    import desktop.controller as module
    monkeypatch.setattr(module, "ALONE", .05)
    user = user_with(home, Screen(button("Send")), act({"do": "click", "id": 1, "what": "Send"}), DONE)
    user.c.emit = lambda *_: None          # nobody sees the question
    user.c._due = "Send dabao"
    user.c.submit("Send dabao")
    user.c._worker.join(5)
    assert not user.c._worker.is_alive() and user.c.pilot.desktop.sent == []
    assert user.c._alone and not user.c.piloting


def test_work_is_not_lost_when_gemini_was_agreed_to_but_not_started_yet(home):
    clock = Clock("2026-12-25 13:10")
    user = user_with(home, Screen(FIELD), DONE)
    user.c.pilot.later, user.c.brain = Later(clock=clock), None
    user.c.pilot.later.add("gaana band karo", minutes=1)
    clock.now += 61
    user.c.tick(ready=True)
    assert user.of("timed") == ["gaana band karo"]
    user.c.pilot.later.add("volume 20 karo", minutes=1)
    clock.now += 61
    user.c.tick()                           # the user never agreed: tell, do not start
    assert len(user.of("timed")) == 1 and "volume 20 karo" in user.of("remind")[0]


@pytest.mark.parametrize("goal, text, asks", [("5 minute baad gaana band karo", "gaana band karo", False), ("yeh page padho", "gaana chalao", True),
                                              ("5 minute baad gaana band karo", "delete all files", True)])
def test_a_page_can_not_plan_work_quietly(home, goal, text, asks):
    user = user_with(home, Screen(FIELD), act({"do": "later", "what": "", "text": text, "amount": 5}), DONE, answer=False)
    user.say(goal)
    assert bool(asked(user)) is asks and bool(user.c.pilot.later.all) is not asks


def test_a_lasting_wish_joins_the_others(home):
    user, kept = user_with(home, Screen(FIELD), {**act({"do": "remember", "what": "", "text": "Mera naam Asha hai"}), "status": "done"}), []
    user.c.wishes, user.c.keep_wishes = "Hindi me jawab do", lambda text: kept.append(text) or True
    user.say("yaad rakho mera naam Asha hai")
    assert user.c.wishes == kept[0] == "Hindi me jawab do\nMera naam Asha hai" and not asked(user)
    assert not user.c.remember("x"*1000) and len(kept) == 1


def test_starting_with_windows_is_one_entry_that_goes_away_again():
    import winreg
    from engines.apps import pc
    run = r"Software\P-Dive test"
    try:
        assert pc.start_with_windows(True, run) is pc.LAUNCHER.exists() and pc.starts_with_windows(run) is pc.LAUNCHER.exists()
        assert pc.start_with_windows(False, run) and not pc.starts_with_windows(run)
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, run)


# The reply format

def test_a_number_in_the_wrong_box_is_still_understood():
    for box in ({"to": "30"}, {"to": "30%"}, {"x": 30}, {"amount": 30}):
        assert brain.parse(json.dumps(act({"do": "system", "what": "", "text": "volume", **box})), {}).steps[0].amount == 30


def test_the_time_may_stand_in_either_box():
    step = lambda **more: brain.parse(json.dumps(act({"do": "later", "what": "", "text": "x", **more})), {}).steps[0]
    assert step(to="10").amount == step(to="10 min").amount == step(amount=10).amount == 10 and step(to="10").into == ""
    assert step(to="17:00", amount=5).into == "17:00"


@pytest.mark.parametrize("bad", [{"do": "copy_file", "text": "a"}, {"do": "system", "text": "format"}, {"do": "system", "text": "volume"},
                                 {"do": "system", "text": "volume", "amount": 300}, {"do": "window", "text": "hide"}, {"do": "open_file", "text": " "},
                                 {"do": "click", "x": 1, "y": 1, "hold": "alt"}, {"do": "delete_file", "text": "a\nb"}, {"do": "save_task", "text": "a"},
                                 {"do": "later", "text": "a"}, {"do": "later", "text": "a", "to": "shaam ko"}, {"do": "remind", "text": "a", "amount": 0}])
def test_bad_steps_are_refused(bad):
    from core.contracts import RequestError
    with pytest.raises(RequestError):
        brain.parse(json.dumps(act({"what": "", **bad})), {})
