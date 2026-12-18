# Third-party notices

## DS-Bot icons and shell geometry

`frontend/src/components/icons.tsx` is a modified derivative of
https://github.com/Fei2411/DS-Bot `ds-bot/src/client/icons.js`
at commit `71d344bf193f3f18185f25de3d8e5c483046910a`.

The sidebar, header pill, message bubbles, composer, footer connect pill, and
settings window in `frontend/src/styles.css` adapt layout geometry from
`ds-bot/src/client/styles.js` at that commit. The settings window also follows
the left navigation, section cards, and form rows in
`ds-bot/src/client/settings.js`. The connect-pill rule
(`.bt-connect`) was removed upstream in commit `2a3f46fe9`; this port uses the
rule as it stood in the parent of that commit, which is the footer shown in
`docs/images/team.zh.png`.

Copyright 2026 Fei2411 and the DS Bot contributors

Licensed under the Apache License, Version 2.0. See `frontend/third_party/Apache-2.0.txt`.

This port has been modified: icons are TSX, unused icons are dropped, upstream
class names are not copied, Omni-Butler keeps its own name and bell mark,
the settings window uses Omni-Butler sections and APIs, and
the shell stays light-only without `backdrop-filter`.
