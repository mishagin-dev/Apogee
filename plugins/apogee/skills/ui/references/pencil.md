# Reading a design through the Pencil MCP server

Names as of 2026-12. The server renames tools between versions; what
`read_skill()` and the tool list of this session say wins over this file.

## Rules

- **Read only.** The owner designs; the agent never edits the canvas. In `execute`, use only
  `Pages`, `Selection`, `Get`, `GetVariables`, `Print`, `TakeScreenshot`, `Export`. Never `Insert`,
  `Copy`, `Update`, `Replace`, `Move`, `Delete`, `Generate`, `SetVariables`, `WriteAsset`,
  `EditAsset`; never the `save` tool; never `get_style` (style presets for new designs, not this
  project's system).
- **The main session only.** pen.dev is one app showing one focused document, and `execute` can
  write; workers get a snapshot instead.
- **Name the document.** Every `execute` and `comments` call takes the document's `uri`; take it
  from `get_app_state`, which lists the open documents, most recently focused first. A .pen the
  map names that is not open: ask the owner to open it.
- **The document is live.** The owner may change it while you read: re-read a node rather than
  trusting an earlier read, and snapshot once per build.
- **Comments are not in the file.** They live on pen.dev and post under the owner's name with an
  `[AI]` prefix: `comments` `list` is fine to read; `create` and `reply` only when the owner
  agreed; never `resolve` or `reopen`.

## Calls

All inside `execute({uri, description, input})`; results come back through `Print`.

| Need | Snippet |
|---|---|
| Pages, the active one | `Print(Pages())` |
| Top-level frames of a page | `Get(pageId, (n, c) => { if (c.depth === 1) { c.skipChildren(); Print(n.id, n.name) } })` |
| Components | `Get(n => n.reusable && Print(n.id, n.name))` |
| Variables and themes | `Print(GetVariables())` |
| A frame's tree with variable references | `Print(Get(frameId, {depth: 10}))` |
| The same with instances expanded | `Print(Get(frameId, {depth: 10, resolveInstances: true}))` |
| One component in full | `Print(Get(componentId, {depth: 5}))` |
| Resolved values (what the screen shows) | `Print(Get(frameId, {depth: 10, resolveVariables: true}))` |
| Sizes and clipping | `Get(frameId, (n, c) => Print(n.name, c.bounds.width, c.bounds.height, c.problems ?? ""), {resolveInstances: true})` |
| What the owner selected | `for (const {id} of Selection()) Print(Get(id, {depth: 2}))` |
| A picture to look at | `TakeScreenshot([frameId])`: returned inline, costly in tokens; the smallest node that answers the question |
| A picture on disk | `Export([frameId], "png", "<absolute dir>")`: writes `<nodeId>.png` at 2x |

`Get` without a visitor returns schema data: a property bound to a variable shows `$name`;
properties at their default are left out (a frame without `layout` is horizontal). Sizes are a
number, `fit_content` or `fill_container`. A `ref` node is an instance of a component; its
`descendants` map holds per-instance overrides; a value set directly on an instance overrides the
variable and is a literal for this skill's purposes.

## Snapshot

For `build`, once per frame, into `.scratch/ui-<frame>/` (`<frame>` as a slug):

1. `get_app_state` → the `uri` of the document the map names.
2. **Size first**: count the nodes (`let k = 0; Get(frameId, () => { k++ }, {resolveInstances:
   true}); Print(k)`) and list the direct children with their `y` and height, names only. A
   landing page can hold thousands of nodes; a dump of that size is not read. Over about 300
   nodes, snapshot per section: the frame's section frames when it has them; a flat frame
   (common after an import from another tool: "Group 52", "Rectangle 240648156") by vertical
   bands, one per section of the code (header, hero, each block), each band the children whose
   `y` falls in it.
3. `frame.json` (or one file per section): `Get(id, {depth: 10, resolveInstances: true})` of the
   frame or of each child in the band, `GetVariables()`, and the component definitions used
   (`Get(componentId, {depth: 5})` for each `ref` target), printed and saved with the Write tool.
4. `reference.png`: `Export([frameId], "png", "<absolute path of .scratch/ui-<frame>>")`, then
   rename `<frameId>.png` to `reference.png`. A project that keeps its own exports of the frames
   (a `previews/` directory) uses those.
5. **Design notes**, into `notes.md` next to the snapshot: open `comments` threads on the frame
   (`list` with its `nodeId`), and text nodes placed on the page outside any screen frame near
   it (designers write behaviour there: "on scroll the text fades from #D0D3D9 to #252525").
   Notes are requirements; one that is unclear is a question for the owner.

Delete the directory by name when the unit is finished.

## Pitfalls

- A document opened from a cloud link has no folder on disk; `Export` to an absolute path in the
  project still works.
- Unsaved canvas changes are in what `execute` reads but not in the .pen on disk.
- Ids are unique; names repeat. Address nodes by id.
- `Get` does not enter instances without `resolveInstances: true`, so a visitor over a
  component-built frame misses most of it.
