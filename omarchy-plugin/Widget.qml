import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Ui

// Call note-taking control: recording dot, live transcript, action items.
Panel {
  id: root

  moduleName: "achagani.zoom-notes"
  implicitWidth: barBtn.implicitWidth
  implicitHeight: barBtn.implicitHeight

  readonly property string build: "1.0.4"
  property var state: ({})
  property bool blink: false

  readonly property string base: Quickshell.env("HOME") + "/openclaw-asr"
  readonly property bool recording: !!state.capturing
  readonly property bool transcribing: !!state.transcribing
  readonly property bool armed: !!state.running
  readonly property bool forced: !!state.force
  readonly property string session: state.session || ""
  readonly property string lastTranscript: state.last_transcript || ""
  readonly property string lastSession: state.last_session || ""
  readonly property real lastTs: state.last_transcript_ts || 0
  readonly property int liveWords: state.live_words || 0
  readonly property string livePath: state.live_path || ""
  readonly property string liveText: state.live_text || ""
  readonly property var liveBlocks: state.live_blocks || []
  readonly property var pastMeetings: state.meetings_list || []
  readonly property var view: state.meeting_view || ({})
  readonly property bool viewing: !!(view && view.id)
  property int threadTab: 0
  property string pendingMeeting: ""
  property string meetingError: ""
  property bool clearingMeeting: false
  readonly property int effectiveTab: (root.effectiveTab === 0 && root.view.has_notes === false) ? 2 : root.threadTab
  readonly property var actionItems: state.actions || []

  readonly property color idleColor: Color.muted
  readonly property color armedColor: Color.muted
  readonly property color recColor: transcribing ? Color.urgent
              : (blink ? Color.urgent : Qt.rgba(Color.urgent.r, Color.urgent.g, Color.urgent.b, 0.45))

  function run(cmd) {
    Quickshell.execDetached(["/bin/bash", root.base + "/zoom-watch.sh", cmd])
    refreshSoon.restart()
  }
  function selectMeeting(id) {
    root.clearingMeeting = false
    root.pendingMeeting = id
    root.meetingError = ""
    root.threadTab = 0
    loadingTimeout.restart()
    Quickshell.execDetached(["/bin/sh", "-c",
      'printf "%s" "' + id + '" > "$HOME/.cache/omarchy-zoom-notes/selected"'])
    refreshSoon.restart()
  }
  function backToThreads() {
    root.pendingMeeting = ""
    root.meetingError = ""
    root.clearingMeeting = true
    loadingTimeout.stop()
    var next = Object.assign({}, root.state)
    next.meeting_view = ({})
    root.state = next
    Quickshell.execDetached(["/bin/sh", "-c",
      'rm -f "$HOME/.cache/omarchy-zoom-notes/selected"'])
    refreshSoon.restart()
  }
  function openPath(p) {
    if (!p) return
    Quickshell.execDetached(["xdg-open", p])
    root.close()
  }
  function ago(ts) {
    if (!ts) return "none yet"
    var s = Math.max(0, Math.round(Date.now() / 1000 - ts))
    if (s < 60) return s + "s ago"
    if (s < 3600) return Math.round(s / 60) + "m ago"
    if (s < 86400) return Math.round(s / 3600) + "h ago"
    return Math.round(s / 86400) + "d ago"
  }
  function statusText() {
    if (root.transcribing) return "Transcribing" + (root.liveWords > 0 ? " · " + root.liveWords + " words" : "")
    if (root.recording) return "Recording" + (root.liveWords > 0 ? " · " + root.liveWords + " words" : " · listening")
    if (root.armed) return "Armed — waiting for a call"
    return "Watcher off"
  }

  Component.onCompleted: {
    if (!daemon.running) daemon.running = true
    Quickshell.execDetached(["/bin/sh", "-c",
      "echo " + root.build + " > \"$HOME/.cache/omarchy-zoom-notes/widget-build\""])
  }

  Process {
    id: daemon
    command: ["python3", Quickshell.env("HOME") + "/.config/omarchy/plugins/achagani.zoom-notes/bin/zoomstate.py"]
  }
  Timer { interval: 10000; running: true; repeat: true; onTriggered: if (!daemon.running) daemon.running = true }

  FileView {
    id: stateFile
    path: Quickshell.env("HOME") + "/.cache/omarchy-zoom-notes/state.json"
    watchChanges: true
    printErrors: false
    onFileChanged: reload()
    onLoaded: {
      try {
        var next = JSON.parse(text())
        if (root.clearingMeeting) {
          if (next.meeting_view && next.meeting_view.id) next.meeting_view = ({})
          else root.clearingMeeting = false
        }
        root.state = next
        if (root.pendingMeeting && next.meeting_view && next.meeting_view.id === root.pendingMeeting) {
          root.pendingMeeting = ""
          root.meetingError = ""
          loadingTimeout.stop()
        }
      } catch (e) { root.state = ({}) }
    }
    onLoadFailed: root.state = ({})
  }
  Timer {
    interval: 1000; running: true; repeat: true; triggeredOnStart: true
    onTriggered: {
      stateFile.reload()
      Quickshell.execDetached(["/bin/sh", "-c",
        "printf '%s|%s|%s' \"" + root.statusText() + "\" \"" + root.recording + "\" \"" + root.liveBlocks.length + "\" > \"$HOME/.cache/omarchy-zoom-notes/widget-selfcheck\""])
    }
  }
  Timer { id: refreshSoon; interval: 800; onTriggered: stateFile.reload() }
  Timer {
    id: loadingTimeout
    interval: 5000
    onTriggered: {
      if (root.pendingMeeting !== "") {
        root.pendingMeeting = ""
        root.meetingError = "This meeting took too long to open. Click it again to retry."
      }
    }
  }
  Timer { interval: 850; running: root.recording && !root.transcribing; repeat: true; onTriggered: root.blink = !root.blink }

  property var actions: [
    { label: root.armed ? "Re-arm" : "Arm", icon: "▶", danger: false, enabled: true,
      run: function() { root.run("start") } },
    { label: "Stop", icon: "■", danger: true, enabled: root.armed,
      run: function() { root.run("stop") } },
    { label: root.forced ? "Stop force" : "Record now", icon: "●", danger: root.forced, enabled: true,
      run: function() { root.run(root.forced ? "unforce" : "force") } },
    { label: "Live text", icon: "≡", danger: false, enabled: root.livePath !== "",
      run: function() { root.openPath(root.livePath) } },
    { label: "Last text", icon: "↧", danger: false, enabled: root.lastTranscript !== "",
      run: function() { root.openPath(root.lastTranscript) } },
    { label: "Name speakers", icon: "✎", danger: false,
      enabled: root.viewing && root.view.awaiting_names === true,
      run: function() { root.openPath(root.view.meta || "") } },
    { label: "Send without names", icon: "➤", danger: false,
      enabled: root.viewing && root.view.awaiting_names === true,
      run: function() {
        Quickshell.execDetached(["/bin/sh", "-c",
          "bash \"$HOME/openclaw-asr/publish_session.sh\" \"$HOME/Documents/Obsidian Vault/3000 - Work Notes/Meetings/" + root.view.id + "\" && rm -f \"$HOME/Documents/Obsidian Vault/3000 - Work Notes/Meetings/" + root.view.id + "/AWAITING-NAMES\""])
        refreshSoon.restart()
      } },
    { label: "Meetings", icon: "▤", danger: false, enabled: true,
      run: function() { root.backToThreads() } }
  ]

  WidgetButton {
    id: barBtn
    anchors.fill: parent
    bar: root.bar
    text: root.recording ? "●" : "○"
    fontSize: Style.font.body
    foreground: root.recording ? root.recColor : root.idleColor
    useActiveColor: false
    horizontalMargin: 8
    tooltipText: "Call notes\n" + root.statusText()
                 + (root.session ? "\nSession: " + root.session : "")
                 + (root.liveWords > 0 ? "\nLive words: " + root.liveWords : "")
                 + (root.actionItems.length > 0 ? "\nAction items: " + root.actionItems.length : "")
    onPressed: function(btn) { root.toggle() }
  }

  KeyboardPanel {
    id: popup
    anchorItem: barBtn
    owner: root
    bar: root.bar
    open: root.opened
    contentWidth: popup.fittedContentWidth(Style.space(600))
    contentHeight: popup.fittedContentHeight(rowLayout.implicitHeight)

    Row {
      id: rowLayout
      spacing: Style.space(14)

      // ── left: controls ──
      Column {
        id: leftCol
        width: Style.space(176)
        clip: true
        spacing: Style.space(8)

        Row {
          width: leftCol.width
          spacing: Style.space(8)
          Text {
            text: root.recording ? "●" : "○"
            color: root.recording ? Color.urgent : (root.armed ? Color.accent : Color.muted)
            opacity: root.transcribing ? 1.0 : (root.recording ? 0.85 : 1.0)
            font.pixelSize: Style.font.body
            font.family: Style.font.family
          }
          Text {
            width: leftCol.width - Style.space(20)
            text: root.statusText()
            color: Color.foreground
            font.pixelSize: Style.font.body
            font.family: Style.font.family
            font.bold: root.transcribing
            wrapMode: Text.NoWrap
            maximumLineCount: 1
            elide: Text.ElideRight
          }
        }

        Text {
          width: leftCol.width
          color: Color.muted
          font.pixelSize: Style.font.body - 3
          font.family: Style.font.family
          wrapMode: Text.WordWrap
          text: (root.session ? "session " + root.session : "no session")
                + "\nlast transcript: " + (root.lastSession || "none")
                + (root.lastTs ? " (" + root.ago(root.lastTs) + ")" : "")
        }

        Column {
          id: actCol
          visible: root.actionItems.length > 0
          width: leftCol.width
          spacing: Style.space(3)
          Text {
            text: "ACTION ITEMS"
            color: Color.accent
            font.pixelSize: Style.font.body - 4
            font.family: Style.font.family
            font.bold: true
          }
          Repeater {
            model: root.actionItems
            delegate: Text {
              width: actCol.width
              text: "• " + modelData
              color: Color.foreground
              opacity: 0.9
              wrapMode: Text.WordWrap
              maximumLineCount: 2
              elide: Text.ElideRight
              font.pixelSize: Style.font.body - 2
              font.family: Style.font.family
            }
          }
        }

        Rectangle {
          width: leftCol.width
          height: 1
          color: Qt.rgba(Color.foreground.r, Color.foreground.g, Color.foreground.b, 0.12)
        }

        Repeater {
          model: root.actions
          delegate: Rectangle {
            width: leftCol.width
            height: Style.space(30)
            radius: Style.space(8)
            opacity: modelData.enabled ? 1.0 : 0.4
            color: ma.containsMouse && modelData.enabled
                   ? Qt.rgba(Color.foreground.r, Color.foreground.g, Color.foreground.b, 0.12)
                   : Qt.rgba(Color.foreground.r, Color.foreground.g, Color.foreground.b, 0.05)

            Row {
              anchors.verticalCenter: parent.verticalCenter
              anchors.left: parent.left
              anchors.leftMargin: Style.space(8)
              spacing: Style.space(7)
              Text {
                text: modelData.icon || "·"
                color: modelData.danger ? Color.urgent : Color.accent
                font.pixelSize: Style.font.body - 2
                font.family: Style.font.family
                width: Style.space(12)
              }
              Text {
                text: modelData.label
                color: modelData.danger ? Color.urgent : Color.foreground
                font.pixelSize: Style.font.body - 2
                font.family: Style.font.family
              }
            }

            MouseArea {
              id: ma
              anchors.fill: parent
              hoverEnabled: true
              enabled: modelData.enabled
              cursorShape: modelData.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
              onClicked: modelData.run()
            }
          }
        }
      }

      // ── right: live transcript, thread list, or a thread's notes ──
      Column {
        id: rightCol
        width: popup.contentWidth - popup.padding * 2 - leftCol.width - rowLayout.spacing
        spacing: Style.space(6)

        Row {
          width: rightCol.width
          spacing: Style.space(8)

          Rectangle {
            visible: root.viewing && !root.recording
            width: Style.space(22)
            height: Style.space(20)
            radius: Style.space(6)
            color: backMa.containsMouse ? Qt.rgba(Color.foreground.r, Color.foreground.g, Color.foreground.b, 0.12)
                                        : "transparent"
            Text {
              anchors.centerIn: parent
              text: "\u2039"
              color: Color.accent
              font.pixelSize: Style.font.body
              font.family: Style.font.family
            }
            MouseArea {
              id: backMa
              anchors.fill: parent
              hoverEnabled: true
              cursorShape: Qt.PointingHandCursor
              onClicked: root.backToThreads()
            }
          }

          Text {
            width: rightCol.width - Style.space(30)
            elide: Text.ElideRight
            text: root.recording
                  ? (root.liveWords > 0 ? "LIVE · " + root.liveWords + " words" : "LIVE · waiting for speech")
                  : root.pendingMeeting !== "" ? "Opening meeting…"
                  : (root.viewing ? (root.view.title || "Meeting")
                                  : "PAST MEETINGS · " + root.pastMeetings.length)
            color: root.recording ? Color.urgent : Color.accent
            font.pixelSize: Style.font.body - 3
            font.family: Style.font.family
            font.bold: true
          }
        }

        Flickable {
          id: flick
          visible: root.recording
          width: rightCol.width
          height: Style.space(360)
          contentWidth: width
          contentHeight: chatCol.implicitHeight
          clip: true
          boundsBehavior: Flickable.StopAtBounds
          flickableDirection: Flickable.VerticalFlick

          property bool follow: true
          onDraggingChanged: if (!dragging) follow = atYEnd
          onContentHeightChanged: if (follow) contentY = Math.max(0, contentHeight - height)
          Component.onCompleted: contentY = Math.max(0, contentHeight - height)

          Column {
            id: chatCol
            width: flick.width
            spacing: Style.space(5)

            Repeater {
              model: root.liveBlocks
              delegate: Item {
                width: chatCol.width
                height: bubble.height + Style.space(3)

                Rectangle {
                  id: bubble
                  readonly property bool mine: modelData.who === "Aslam"
                  width: chatCol.width * 0.92
                  x: mine ? chatCol.width - width : 0
                  height: bubbleCol.implicitHeight + Style.space(10)
                  radius: Style.space(9)
                  color: mine ? Qt.rgba(Color.accent.r, Color.accent.g, Color.accent.b, 0.16)
                              : Qt.rgba(Color.foreground.r, Color.foreground.g, Color.foreground.b, 0.07)
                  border.width: 1
                  border.color: mine ? Qt.rgba(Color.accent.r, Color.accent.g, Color.accent.b, 0.25)
                                     : Qt.rgba(Color.foreground.r, Color.foreground.g, Color.foreground.b, 0.08)

                  Column {
                    id: bubbleCol
                    x: Style.space(8)
                    y: Style.space(5)
                    width: bubble.width - Style.space(16)
                    spacing: 1

                    Text {
                      text: (modelData.who ? modelData.who : "Speaker") + "  ·  " + (modelData.t || "")
                      color: bubble.mine ? Color.accent : Color.muted
                      font.pixelSize: Style.font.body - 5
                      font.family: Style.font.family
                      font.bold: bubble.mine
                    }
                    Text {
                      width: bubbleCol.width
                      text: modelData.text
                      color: Color.foreground
                      wrapMode: Text.WordWrap
                      lineHeight: 1.1
                      font.pixelSize: Style.font.body - 2
                      font.family: Style.font.family
                    }
                  }
                }
              }
            }

            Text {
              visible: root.liveBlocks.length === 0
              width: chatCol.width
              text: "Nothing transcribed yet. Your voice and the other participants are both captured; text appears about 8 s after each segment closes."
              color: Color.foreground
              opacity: 0.8
              wrapMode: Text.WordWrap
              font.pixelSize: Style.font.body - 2
              font.family: Style.font.family
            }
          }
        }

        Flickable {
          id: pastFlick
          visible: !root.recording && !root.viewing
          width: rightCol.width
          height: Style.space(360)
          contentWidth: width
          contentHeight: pastCol.implicitHeight
          clip: true
          boundsBehavior: Flickable.StopAtBounds
          flickableDirection: Flickable.VerticalFlick

          Column {
            id: pastCol
            width: pastFlick.width
            spacing: Style.space(4)

            Repeater {
              model: root.pastMeetings
              delegate: Rectangle {
                width: pastCol.width
                height: Style.space(46)
                radius: Style.space(8)
                color: pm.containsMouse ? Qt.rgba(Color.foreground.r, Color.foreground.g, Color.foreground.b, 0.12)
                                        : Qt.rgba(Color.foreground.r, Color.foreground.g, Color.foreground.b, 0.05)

                Column {
                  anchors.verticalCenter: parent.verticalCenter
                  anchors.left: parent.left
                  anchors.right: parent.right
                  anchors.leftMargin: Style.space(10)
                  anchors.rightMargin: Style.space(10)
                  spacing: 1

                  Text {
                    width: parent.width
                    elide: Text.ElideRight
                    text: modelData.title && modelData.title !== "" ? modelData.title : modelData.when
                    color: Color.foreground
                    font.pixelSize: Style.font.body - 3
                    font.family: Style.font.family
                  }
                  Text {
                    text: modelData.when + "  ·  " + modelData.words + " words"
                          + (modelData.has_notes ? "  ·  notes" : "")
                    color: Color.muted
                    font.pixelSize: Style.font.body - 5
                    font.family: Style.font.family
                  }
                }

                MouseArea {
                  id: pm
                  anchors.fill: parent
                  hoverEnabled: true
                  cursorShape: Qt.PointingHandCursor
                  onClicked: root.selectMeeting(modelData.id)
                }
              }
            }

            Text {
              visible: root.pastMeetings.length === 0
              width: pastCol.width
              text: "No meetings recorded yet."
              color: Color.muted
              font.pixelSize: Style.font.body - 2
              font.family: Style.font.family
            }
          }
        }

        Column {
          visible: !root.recording && (root.pendingMeeting !== "" || root.meetingError !== "")
          width: rightCol.width
          spacing: Style.space(8)

          Text {
            width: rightCol.width
            text: root.meetingError !== "" ? root.meetingError : "Loading meeting…"
            color: root.meetingError !== "" ? Color.urgent : Color.muted
            wrapMode: Text.WordWrap
            font.pixelSize: Style.font.body - 2
            font.family: Style.font.family
          }
          Text {
            visible: root.meetingError === ""
            text: "Reading notes and transcript. The panel will update automatically."
            color: Color.muted
            wrapMode: Text.WordWrap
            width: rightCol.width
            font.pixelSize: Style.font.body - 4
            font.family: Style.font.family
          }
        }

        Column {
          visible: !root.recording && root.viewing && root.pendingMeeting === ""
          width: rightCol.width
          spacing: Style.space(6)

          Row {
            spacing: Style.space(4)
            Repeater {
              model: ["Notes", "Actions", "Transcript"]
              delegate: Rectangle {
                width: Style.space(88)
                height: Style.space(24)
                radius: Style.space(6)
                color: root.effectiveTab === index
                       ? Qt.rgba(Color.accent.r, Color.accent.g, Color.accent.b, 0.20)
                       : Qt.rgba(Color.foreground.r, Color.foreground.g, Color.foreground.b, 0.05)
                Text {
                  anchors.centerIn: parent
                  text: modelData + (index === 1 && (root.view.actions || []).length > 0
                                     ? " " + (root.view.actions || []).length : "")
                  color: root.effectiveTab === index ? Color.accent : Color.muted
                  font.pixelSize: Style.font.body - 4
                  font.family: Style.font.family
                  font.bold: root.effectiveTab === index
                }
                MouseArea {
                  anchors.fill: parent
                  cursorShape: Qt.PointingHandCursor
                  onClicked: root.threadTab = index
                }
              }
            }
          }

          Text {
            visible: root.view.awaiting_names === true
            width: rightCol.width
            wrapMode: Text.WordWrap
            color: Color.urgent
            font.pixelSize: Style.font.body - 4
            font.family: Style.font.family
            text: "Speakers are unnamed. Name them with \u270e, or send as is \u2014 the summary waits either way."
          }

          Flickable {
            id: threadFlick
            width: rightCol.width
            height: Style.space(330)
            contentWidth: width
            contentHeight: threadText.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            flickableDirection: Flickable.VerticalFlick

            Text {
              id: threadText
              width: threadFlick.width
              text: root.effectiveTab === 0
                    ? (root.view.notes || "Summary is being generated \u2014 usually under a minute after the call. The Transcript tab is ready now.")
                    : root.effectiveTab === 1
                      ? ((root.view.actions || []).length > 0
                          ? (root.view.actions || []).map(function (a) { return "\u2610  " + a }).join("\n\n")
                          : "No action items were captured in this meeting.")
                      : (root.view.transcript || "Transcript not available.")
              color: Color.foreground
              wrapMode: Text.WordWrap
              lineHeight: 1.15
              font.pixelSize: Style.font.body - 2
              font.family: Style.font.family
            }
          }
        }
      }
    }
  }
}
