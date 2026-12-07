# Browser local Coding Agent

The Web Coding Agent has two distinct work environments:

1. **Local folder:** Chrome or Edge grants a user-selected folder through the File System Access API. Reads and writes happen in the browser. The server never receives project bytes from this mode.
2. **Cloud project:** The existing account-scoped Agent service stores project files on the server and can use configured model profiles and approved tools. Cloud project edits do not change files on the user's computer.

Desktop uses its local Runtime workspace and retains the model-driven task loop, command tools, approvals, Diff and rollback.

## Local-folder operation

- The user chooses a directory with `showDirectoryPicker({mode: 'readwrite'})`.
- The browser workbench lists files under that handle and rejects traversal, sensitive filenames, hidden build directories and files larger than 1 MB for text editing.
- A request such as `请在左面创建名为111.txt的文件，内容为“成功了！”` becomes a pending edit. The UI shows the path and before/after content before writing.
- Confirming the pending edit calls `createWritable`, writes the bytes, reads the file again and refreshes the left file tree.
- Undo checks that the current file still matches the applied edit before restoring its prior text or removing a newly created file.
- Manual editing and deletion use the same preview and confirmation path.

The browser cannot read arbitrary paths or run a local terminal. Other browsers should use Desktop for local project execution. Browser-local conversation and undo history currently live in the open tab; closing it does not undo files already written. The selected folder can be chosen again after reopening.

`tests/browser_local_agent.py` verifies the create, read-back, edit and undo path against Chromium's real Origin Private File System handle while substituting only the native directory picker.
