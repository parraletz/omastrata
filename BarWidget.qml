import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

BarWidget {
  id: root
  moduleName: "io.github.parraletz.omastrata"
  implicitWidth: mark.implicitWidth
  implicitHeight: mark.implicitHeight

  property bool popupOpen: false
  property var snapshot: ({})
  property bool checked: false
  property bool probeFailed: false
  property bool requestPending: false
  property string requestError: ""
  property string pendingAction: ""
  property string pendingModel: ""

  readonly property string home: Quickshell.env("HOME") || ""
  readonly property string helper: Qt.resolvedUrl("backend.py").toString().replace(/^file:\/\//, "")
  readonly property string monitorHelper: Qt.resolvedUrl("monitor_theme.py").toString().replace(/^file:\/\//, "")
  readonly property string stateDir: (Quickshell.env("XDG_STATE_HOME") || home + "/.local/state") + "/omarchy/strata"
  readonly property bool working: requestPending || snapshot.busy === true
  readonly property bool ready: snapshot.ready === true
  readonly property bool occupied: snapshot.occupied === true
  readonly property string current: snapshot.model || ""

  readonly property string statusKey: working
    ? (snapshot.phase === "stopping" ? "stopping" : "starting")
    : !checked ? "checking"
    : probeFailed ? "offline"
    : ready ? "ready"
    : occupied ? "unknown"
    : "stopped"

  Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  function close() {
    popupOpen = false
    pendingAction = ""
    pendingModel = ""
    refresh()
  }
  function toggle() {
    if (popupOpen) close()
    else open()
  }
  function open() {
    popupOpen = true
    refresh()
  }
  function refresh() {
    if (!probe.running) probe.running = true
  }
  function modelName(key) {
    return key === "qwen" ? "Qwen3.6 · 35B Q4" : key === "inkling" ? "Inkling-2-Mini · SQ-15" : "Strata"
  }
  function choose(action, key) {
    if (working) return
    requestError = ""
    if (ready && (action === "stop" || current !== key)) {
      pendingAction = action
      pendingModel = key
    } else {
      perform(action, key, false)
    }
  }
  function perform(action, key, confirmed) {
    if (working) return
    var argv = ["python3", helper, "request", action]
    if (key !== "") argv.push(key)
    if (confirmed) argv.push("--confirmed")
    pendingAction = ""
    pendingModel = ""
    requestError = ""
    requestProcess.command = argv
    requestPending = true
    requestProcess.running = true
  }

  Component.onCompleted: refresh()

  // Poll while open, and keep the bar icon honest when it is closed: every
  // three seconds during an operation, otherwise a slow background check.
  Timer {
    interval: root.popupOpen || root.working ? 3000 : 15000
    repeat: true
    running: true
    onTriggered: root.refresh()
  }
  Process {
    id: probe
    command: ["python3", root.helper, "status"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        try {
          var data = JSON.parse(text)
          if (data && typeof data.ready === "boolean") {
            root.snapshot = data
            root.probeFailed = false
            root.checked = true
          } else {
            root.probeFailed = true
            root.checked = true
          }
        } catch (e) {
          root.probeFailed = true
          root.checked = true
        }
      }
    }
    onExited: {
      if (!root.checked) {
        root.probeFailed = true
        root.checked = true
      }
    }
  }
  Process {
    id: requestProcess
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        try {
          var data = JSON.parse(text)
          if (data.accepted !== true)
            root.requestError = String(data.error || strings.t("error")).slice(0, 1000)
        } catch (e) {
          root.requestError = strings.t("error")
        }
      }
    }
    onExited: {
      root.requestPending = false
      root.refresh()
    }
  }

  Shortcut {
    sequence: "Escape"
    enabled: root.popupOpen
    onActivated: root.close()
  }

  ShellIpc {
    target: "io.github.parraletz.omastrata"

    function open(): void { root.broadcast("open") }
    function close(): void { root.broadcast("close") }
    function toggle(): void { root.broadcast("toggle") }
    function refresh(): void { root.broadcast("refresh") }
  }

  WidgetButton {
    id: mark
    anchors.fill: parent
    bar: root.bar
    text: "󰽘"
    active: root.ready || root.working
    tooltipText: strings.t("tooltip")
    onPressed: function(button) {
      if (root.popupOpen) root.close()
      else root.open()
    }
  }

  PopupCard {
    id: popup
    anchorItem: root
    bar: root.bar
    owner: root
    open: root.popupOpen
    contentWidth: popup.fittedContentWidth(Style.space(390))
    contentHeight: popup.fittedContentHeight(content.implicitHeight)

    Column {
      id: content
      width: parent.width
      spacing: Style.space(10)

      Text {
        textFormat: Text.PlainText
        text: "Strata"
        color: Commons.Color.popups.text
        font.family: Style.font.family
        font.pixelSize: Style.font.subtitle
        font.bold: true
      }
      Text {
        textFormat: Text.PlainText
        width: parent.width
        wrapMode: Text.WordWrap
        text: strings.t("subtitle")
        color: Commons.Color.popups.text
        opacity: 0.65
        font.family: Style.font.family
        font.pixelSize: Style.font.body
      }
      Text {
        textFormat: Text.PlainText
        width: parent.width
        wrapMode: Text.WordWrap
        text: strings.t(root.statusKey) + (root.ready ? " · " + root.modelName(root.current) : "")
        color: Commons.Color.popups.text
        font.family: Style.font.family
        font.pixelSize: Style.font.body
        font.bold: true
      }

      Repeater {
        model: ["qwen", "inkling"]
        delegate: Column {
          required property string modelData
          width: content.width
          spacing: Style.space(4)
          Text {
            textFormat: Text.PlainText
            text: root.modelName(modelData)
            color: Commons.Color.popups.text
            font.family: Style.font.family
            font.pixelSize: Style.font.body
            font.bold: true
          }
          Text {
            textFormat: Text.PlainText
            width: parent.width
            wrapMode: Text.WordWrap
            text: strings.t(modelData)
            color: Commons.Color.popups.text
            opacity: 0.65
            font.family: Style.font.family
            font.pixelSize: Style.font.body
          }
          Button {
            width: parent.width
            text: root.ready && root.current === modelData ? strings.t("loaded") : strings.t("load")
            selected: root.ready && root.current === modelData
            focusable: true
            enabled: !root.working && !(root.ready && root.current === modelData)
            onClicked: root.choose("start", modelData)
          }
        }
      }

      Column {
        width: parent.width
        spacing: Style.space(6)
        visible: root.pendingAction !== ""
        Text {
          textFormat: Text.PlainText
          width: parent.width
          wrapMode: Text.WordWrap
          text: strings.t("confirm")
          color: Commons.Color.popups.text
          font.family: Style.font.family
          font.pixelSize: Style.font.body
        }
        Row {
          spacing: Style.space(6)
          Button {
            text: strings.t("continue")
            focusable: true
            onClicked: root.perform(root.pendingAction, root.pendingModel, true)
          }
          Button {
            text: strings.t("cancel")
            focusable: true
            onClicked: {
              root.pendingAction = ""
              root.pendingModel = ""
            }
          }
        }
      }

      Text {
        textFormat: Text.PlainText
        width: parent.width
        wrapMode: Text.WordWrap
        visible: root.requestError !== "" || root.snapshot.failed === true
        text: root.requestError || strings.t("error")
        color: Commons.Color.popups.text
        font.family: Style.font.family
        font.pixelSize: Style.font.body
      }
      Text {
        textFormat: Text.PlainText
        visible: root.snapshot.gpuTotal !== undefined
        text: strings.t("gpu").arg(Commons.I18n.formatNumber(root.snapshot.gpuUsed || 0, 1))
          .arg(Commons.I18n.formatNumber(root.snapshot.gpuTotal || 0, 1))
        color: Commons.Color.popups.text
        font.family: Style.font.family
        font.pixelSize: Style.font.body
      }
      Text {
        textFormat: Text.PlainText
        visible: root.snapshot.ramFree !== undefined
        text: strings.t("ram").arg(Commons.I18n.formatNumber(root.snapshot.ramFree || 0, 1))
        color: Commons.Color.popups.text
        font.family: Style.font.family
        font.pixelSize: Style.font.body
      }

      // Actions that only make sense with a model loaded disappear when the
      // server is stopped, so the panel reflects the real state at a glance.
      Row {
        spacing: Style.space(6)
        visible: root.ready
        Button {
          text: strings.t("chat")
          focusable: true
          enabled: !root.working
          onClicked: {
            Util.execArgv(["omarchy-launch-browser", "http://127.0.0.1:8080/"])
            root.close()
          }
        }
        Button {
          text: strings.t("monitor")
          focusable: true
          enabled: !root.working
          onClicked: {
            Util.execArgv(["omarchy-launch-terminal", "python3", root.monitorHelper,
                           "--url", "http://127.0.0.1:8080"])
            root.close()
          }
        }
      }
      Row {
        spacing: Style.space(6)
        Button {
          text: strings.t("stop")
          focusable: true
          visible: root.ready
          enabled: !root.working
          onClicked: root.choose("stop", "")
        }
        Button {
          text: strings.t("refresh")
          focusable: true
          enabled: !root.working && !probe.running
          onClicked: root.refresh()
        }
      }
      Button {
        text: strings.t("log")
        focusable: true
        onClicked: {
          Util.execArgv(["omarchy-launch-terminal", "less", "+G", root.stateDir + "/operation.log"])
          root.close()
        }
      }
      Text {
        textFormat: Text.PlainText
        width: parent.width
        wrapMode: Text.WordWrap
        text: strings.t("refreshHint")
        color: Commons.Color.popups.text
        opacity: 0.5
        font.family: Style.font.family
        font.pixelSize: Style.font.body
      }
    }
  }
}
