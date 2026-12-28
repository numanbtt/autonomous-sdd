# Batch progress

Optional companion of the `sdd` plugin. While `/sdd:autopilot` works on several tickets at once, it shows a pane with one block per task: its step, latest message, decisions and pull request, and how to take it over if it stopped. A status line sums it up, and `/batch-status` opens the pane at any time.

```
/plugin install sdd-progress@autonomous-sdd
```

It only reads `.sdd/batches/<id>/status.json` and never touches a run. Without it, `sdd batch status` prints the same facts.
