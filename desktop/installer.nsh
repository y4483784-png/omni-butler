; Adapted from Goose installer and ZIP channel split. See desktop/THIRD_PARTY_NOTICES.md.
!macro customInstall
  FileOpen $0 "$INSTDIR\.installer-channel" w
  FileWrite $0 "nsis"
  FileClose $0
!macroend
