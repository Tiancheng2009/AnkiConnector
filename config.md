**port** – Local port the Claude connector listens on (default `8767`). Restart Anki after changing it.

**macos_power_saving** – macOS only; ignored on Windows and Linux.

- `true` (default): normal macOS behaviour. To save power, macOS puts apps you aren't looking at to sleep
  ("App Nap"). While Anki sits in the background, Claude's Anki actions can then be slow or time out.
- `false`: Anki stays responsive in the background, so Claude's actions run at full speed. This uses a little
  more battery, but your Mac can still sleep as usual. It applies as soon as you save, needs no restart,
  and lasts only while Anki is open.

Turn power saving off if Claude's Anki actions are slow while Anki isn't the front window.
