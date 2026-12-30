import pytest

from lesson_stt.notes import Notes
from lesson_stt.store import Store
from lesson_stt.types import LessonError, Playlist, Segment, VideoInfo

V, W = "aaaaaaaaaaa", "bbbbbbbbbbb"


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "l.db")
    s.add_playlist(Playlist("PL1", "AI/과정", [VideoInfo(V, "1강", 60), VideoInfo(W, "2강", 60)]))
    s.set_captions(V, "auto", [Segment(0, 2, "안녕하세요.")])
    s.set_status(V, "ready")
    return s


@pytest.fixture
def notes(store, tmp_path):
    return Notes(store, tmp_path / "n")


@pytest.fixture
def file(tmp_path):
    return tmp_path / "n" / "AI 과정" / "1강.md"


def files(tmp_path):
    return sorted(p.relative_to(tmp_path / "n").as_posix() for p in (tmp_path / "n").rglob("*") if p.is_file())


def correct(store, text):
    store.edit(V, store.lines(V)[0].id, text)


def test_lessons_with_text_are_written_and_updated(store, notes, file, tmp_path):
    notes.update()
    assert files(tmp_path) == ["AI 과정/1강.md"] and "안녕하세요." in file.read_text(encoding="utf-8")
    correct(store, "반갑습니다.")
    notes.update()
    assert "반갑습니다." in file.read_text(encoding="utf-8") and files(tmp_path) == ["AI 과정/1강.md"]


def test_unchanged_lessons_are_not_written_again(store, notes, file):
    notes.update()
    before = file.stat().st_mtime_ns
    store.seen(W)
    notes.update()
    assert file.stat().st_mtime_ns == before


def test_a_file_changed_by_the_user_is_kept(store, notes, file):
    notes.update()
    file.write_text("내 메모", encoding="utf-8")
    correct(store, "반갑습니다.")
    notes.update()
    assert file.read_text(encoding="utf-8") == "내 메모" and notes.kept == ["1강"]
    file.rename(file.with_name("mine.md"))
    store.seen(W)
    notes.update()
    assert "반갑습니다." in file.read_text(encoding="utf-8") and notes.kept == []


def test_a_file_that_was_there_first_is_kept(notes, file):
    file.parent.mkdir(parents=True)
    file.write_text("다른 파일", encoding="utf-8")
    notes.update()
    assert file.read_text(encoding="utf-8") == "다른 파일" and notes.kept == ["1강"]


def test_a_renamed_lesson_moves_its_file(store, notes, file, tmp_path):
    notes.update()
    store._write("UPDATE lessons SET title = '첫 강의' WHERE video_id = ?", (V,))
    notes.update()
    assert files(tmp_path) == ["AI 과정/첫 강의.md"]
    (file.parent / "첫 강의.md").write_text("내 메모", encoding="utf-8")
    store._write("UPDATE lessons SET title = '1강' WHERE video_id = ?", (V,))
    notes.update()
    assert files(tmp_path) == ["AI 과정/첫 강의.md"] and notes.kept == ["1강"]


def test_lessons_with_the_same_title_have_their_own_files(store, notes, tmp_path):
    store._write("UPDATE lessons SET title = '1강'")
    store.set_captions(W, "auto", [Segment(0, 2, "둘째.")])
    notes.update()
    assert files(tmp_path) == ["AI 과정/1강 bbbbbbbbbbb.md", "AI 과정/1강.md"]


def test_a_running_lesson_is_written_when_it_ends(store, notes, tmp_path):
    store.set_status(V, "running")
    notes.update()
    assert not (tmp_path / "n").exists()
    store.set_status(V, "ready")
    notes.update()
    assert files(tmp_path) == ["AI 과정/1강.md"]


def test_choosing_another_folder_leaves_the_old_files(store, notes, file, tmp_path):
    notes.update()
    notes.choose(True, str(tmp_path / "other"))
    notes.update()
    assert file.exists() and (tmp_path / "other" / "AI 과정" / "1강.md").exists()


def test_off_and_unusable_folders(store, notes, tmp_path):
    notes.choose(False, "")
    notes.update()
    assert not (tmp_path / "n").exists()
    (tmp_path / "file").write_text("", encoding="utf-8")
    for bad in ("notes", str(tmp_path / "file")):
        with pytest.raises(LessonError):
            notes.choose(True, bad)


def test_a_failed_save_is_reported_and_tried_again(store, notes, file, tmp_path):
    (tmp_path / "n").write_text("", encoding="utf-8")
    notes.update()
    assert notes.error
    (tmp_path / "n").unlink()
    notes.update()
    assert notes.error is None and file.exists()


def test_the_last_changes_are_written_when_the_app_quits(store, notes, file):
    notes.start()
    correct(store, "반갑습니다.")
    notes.stop()
    assert "반갑습니다." in file.read_text(encoding="utf-8")


def test_files_stay_in_playlist_folders_unless_asked(store, notes, tmp_path):
    store.set_folder("PL1", store.add_folder("A", None))
    notes.update()
    assert files(tmp_path) == ["AI 과정/1강.md"] and notes.state()["in_folders"] is False
    notes.choose(True, str(tmp_path / "n"), True)
    notes.update()
    assert files(tmp_path) == ["A/AI 과정/1강.md"]


def test_files_follow_the_folders(store, notes, tmp_path):
    notes.choose(True, str(tmp_path / "n"), True)
    notes.update()
    ai = store.add_folder("AI: 2026", None)
    week = store.add_folder("1주", ai)
    store.set_folder("PL1", week)
    notes.update()
    assert files(tmp_path) == ["AI 2026/1주/AI 과정/1강.md"]
    assert [p.name for p in (tmp_path / "n").iterdir()] == ["AI 2026"]  # the empty folder is gone
    store.set_folder(V, ai)
    notes.update()
    assert files(tmp_path) == ["AI 2026/1강.md"]
    store.rename_folder(ai, "인공지능")
    notes.update()
    assert files(tmp_path) == ["인공지능/1강.md"]
    store.remove_folder(ai)  # the week inside it moves up, and the lesson goes back to its playlist
    notes.update()
    assert files(tmp_path) == ["1주/AI 과정/1강.md"]


def test_an_edited_file_and_other_files_stay_when_a_folder_moves(store, notes, file, tmp_path):
    notes.choose(True, str(tmp_path / "n"), True)
    notes.update()
    (file.parent / "mine.txt").write_text("내 것", encoding="utf-8")
    store.set_folder("PL1", store.add_folder("A", None))
    notes.update()
    assert files(tmp_path) == ["A/AI 과정/1강.md", "AI 과정/mine.txt"]
    (tmp_path / "n/A/AI 과정/1강.md").write_text("내 메모", encoding="utf-8")
    store.set_folder("PL1", None)
    notes.update()
    assert files(tmp_path) == ["A/AI 과정/1강.md", "AI 과정/mine.txt"] and notes.kept == ["1강"]
