# Windows desktop diagrams

Drawn from `release` `9c2e3ac81c30e97de77630f650623727ff517c6f`.

The PNG, SVG, and Mermaid files beside this folder are operator flowcharts. Each has one downward main path. Refusals, crashes, and fallbacks sit to the side. Labels are short Chinese.

The files in each subdirectory are the TLA+ model, the TLC config, the plain-language view, TLC's log, the statechart report, and the state diagram Mermaid that `statechart` wrote. Those state diagrams keep the cycles TLC found. They are not the pictures above.

## TLC

Distinct states, all at or under 500. Every config invariant held, and `NoDeadlock` held.

| Chart | Distinct states | Invariants |
| --- | ---: | --- |
| overall | 39 | TypeOK, RefusedNeverBoots, TrayKeepsChildren, QuitStopsChildren |
| startup-and-guard | 21 | TypeOK, RefusedNeverStarts, TrayKeepsBackend, ParentLossStopsChildren |
| zero-docker-backend | 49 | TypeOK, PriorDeliveryClosedBeforeServe |
| local-device-and-rebind | 19 | TypeOK, NoWorkBeforeEnroll, RevokedClosesWork, ActiveHasOwner |
| confirm-and-worker | 15 | TypeOK, ReadonlyNeedsNoCard, ConfirmNeedsCard, LostOnlyAfterArmCrash |
| frontend-and-tray | 19 | TypeOK, ShellStartsPoll, LoginDefaultOff |
| quiet-auto-update | 23 | TypeOK, NoInstallWithoutChannel, HoldNeedsQuiet |

`Frontend.tla` also contains `NarrowHidesDrawer` and `ZeroDocker.tla` contains `DeferredBlocksImmediate`. Both formulas are `=> TRUE`. They are not in the configs, so TLC did not treat them as rules.

Each view returns no label for the `Done` end-state no-op. The reports count those occurrences as hidden steps: overall 4, startup 5, backend 12, device 14, confirm 8, frontend 17, update 10. No other action is unlabeled.

The models leave out clocks, HTTP status numbers, the 4 second backoff slot that the supervisor never waits, and the 30 second HMAC replay. The flowcharts carry those facts where a reader needs them. The update model names the 60 second hold and the 30 minute waiting-card ceiling. It does not tick a clock.

Regenerate one model into an empty directory:

```sh
TLA2TOOLS=verification/tlc/tla2tools.jar JAVA=/usr/bin/java \
  node <statechart>/scripts/statechart.ts sources/<chart>/<Module>.tla \
  --config sources/<chart>/<Module>.cfg \
  --view sources/<chart>/view.mjs \
  --out /tmp/win-diagrams-out
```

`sources/render-flowcharts.mjs` redraws the operator pictures with Pele 1.9.0 and headless Chrome. It expects the Mermaid sources in `/tmp/win-diagrams/charts` and `pele` importable from `/tmp/pele-render/node_modules/pele/dist/pele.js`.
