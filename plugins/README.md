# Terminal9 Bash Plugins

Terminal9 sources regular `*.bash` files in these locations for interactive
Bash panes, in this order:

1. `$TERMINAL9_RESOURCE_ROOT/plugins` (bundled/system plugins)
2. `$TERMINAL9_SOURCE_ROOT/plugins` (build-tree plugins)
3. `$TERMINAL9_PLUGIN_DIR` (an optional extra plugin directory)
4. `${XDG_CONFIG_HOME:-$HOME/.config}/terminal9/plugins` (user plugins)

Files load alphabetically within each directory. If two directories contain
the same filename, the later directory's copy replaces the earlier one;
different filenames all load. A plugin is a Bash script; for example:

```bash
terminal9_hello() {
    printf 'Hello from a Terminal9 plugin.\n'
}
```

The bundled `example.bash` defines `terminal9_hello`. After installing a plugin,
open a new Terminal9 pane and run `terminal9_hello`.

From a Terminal9 Bash pane, install and load a plugin in one command:

```sh
plugin /path/to/my-plugin.bash
```

This copies the file into the user plugin directory and sources it in the
current pane; the copy loads automatically in later panes. `list plugins`
shows plugins loaded in the current pane. `delete plugins` presents the
persistent user plugins for selection and confirmation. Deleting a file
removes only the user-installed copy. A same-named project or system plugin
may still load from its own directory. Definitions already loaded in the
current pane remain until that pane closes.

Plugins are trusted shell code and run with the same permissions and isolation
as the pane. Do not install plugins you do not trust. Plugins are not loaded
inside the separate `9vm` guest.
