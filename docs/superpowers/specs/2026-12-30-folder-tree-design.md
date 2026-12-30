# Collapsible folder tree

**Why:** arrange lessons once, in the app, and have the Markdown files that Argo Notes and Patio read follow. Approved 2026-12-30.

- The lesson list becomes a tree: folders inside folders, playlists as folders, then lessons. Bookmarks are a closed folder at the bottom.
- Folders are created, renamed, moved and deleted. Dragging and **Move to** do the same. Deleting moves the contents up a level; lessons are never deleted.
- A lesson follows its playlist unless it is moved itself. Moving it to the top level puts it back in its playlist.
- Folders and playlists are sorted by name, numbers in order. What is open is remembered; opening a lesson reveals it.
- Changed while building: files follow only when switched on in Settings (off at first). Argo Notes (`app/lessons.py`) and
  Patio (`plugins/argo.ts`) look only one folder deep, so lessons of a playlist inside a folder would disappear from them.
  Both were changed the same day to look in every folder; Patio needs a new build (after 0.6.0) before the switch is safe to use.
- When it is on: `Korean Lessons/<folders>/<playlist>/<lesson>.md`. A file changed outside the app stays, and the list says so. Empty folders are removed.
- The earlier flat categories become the first folders. Notes written in the app are not part of this.

Approaches: folders kept in the database with files following (chosen); showing the disk folder itself as the tree (rejected: lessons
without text have no file, and edits on disk would have to be merged back).
