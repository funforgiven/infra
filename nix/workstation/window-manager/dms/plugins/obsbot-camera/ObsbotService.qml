pragma ComponentBehavior: Bound

import QtQuick
import Quickshell.Io
import qs.Common

QtObject {
    id: root

    property string pluginId: ""
    property var pluginService: null
    property string cameraController: ""
    property var activeWatchers: ({})
    property var state: ({
            connected: false,
            awake: false,
            controls: {},
            presets: []
        })
    property string error: ""
    property int pendingId: 0
    property string pendingAction: ""
    property int nextId: 1
    property var queue: []

    readonly property bool watching: Object.keys(activeWatchers).length > 0
    readonly property bool busy: pendingId !== 0
    // Keep PTZ responsive while nudges/centering are in flight; only block
    // buttons during lifecycle or preset transitions.
    readonly property bool modalBusy: pendingId !== 0 && pendingAction !== "nudge" && pendingAction !== "center" && pendingAction !== "set"
    readonly property bool awake: state.connected === true && state.awake === true
    readonly property bool privateAudio: state.connected === true && state.voiceMask === 0 && state.microphoneEnabled === false

    function loadSettings() {
        if (!pluginId)
            return;
        const data = SettingsData.getPluginSettingsForPlugin(pluginId) || {};
        const next = String(data.cameraController || "obsbot-control");
        if (next !== cameraController) {
            cameraController = next;
            if (helper.running)
                helper.running = false;
        }
    }

    function setWatching(watcherKey, active) {
        const key = String(watcherKey || "");
        if (!key)
            return;
        const next = Object.assign({}, activeWatchers);
        if (active)
            next[key] = true;
        else
            delete next[key];
        activeWatchers = next;
    }

    function request(action, parameters) {
        const command = Object.assign({}, parameters || {}, {
            action: action,
            id: nextId++
        });
        let next = queue.slice();
        if (action === "set") {
            next = next.filter(item => item.action !== "set" || item.control !== command.control);
        } else if (action === "watch") {
            next = next.filter(item => item.action !== "watch");
        }
        next.push(command);
        queue = next;
        flush();
    }

    function flush() {
        if (pendingId !== 0 || !helper.running || queue.length === 0)
            return;
        const command = queue[0];
        queue = queue.slice(1);
        pendingId = command.id;
        pendingAction = String(command.action || "");
        helper.write(JSON.stringify(command) + "\n");
        timeout.restart();
    }

    function receive(line) {
        try {
            const message = JSON.parse(line);
            if (message.state !== undefined)
                state = message.state;
            if (message.id !== null && message.id === pendingId) {
                error = message.ok === true ? "" : String(message.error || "Camera action failed");
                pendingId = 0;
                pendingAction = "";
                timeout.stop();
                flush();
            }
        } catch (failure) {
            error = "Invalid camera helper response: " + String(failure);
        }
    }

    Component.onCompleted: loadSettings()
    onPluginIdChanged: loadSettings()
    onPluginServiceChanged: loadSettings()

    onWatchingChanged: request("watch", {
        value: watching
    })

    property Connections pluginDataConnections: Connections {
        target: root.pluginService
        function onPluginDataChanged(changedPluginId) {
            if (changedPluginId === root.pluginId)
                root.loadSettings();
        }
    }

    property Process helper: Process {
        command: [root.cameraController, "serve"]
        running: root.cameraController.length > 0
        stdinEnabled: true
        stdout: SplitParser {
            onRead: line => root.receive(line)
        }
        stderr: SplitParser {
            onRead: line => console.warn("Camera helper: " + line)
        }
        onStarted: root.request("watch", {
            value: root.watching
        })
        onExited: {
            root.state = {
                connected: false,
                awake: false,
                controls: {},
                presets: []
            };
            root.pendingId = 0;
            root.pendingAction = "";
            root.queue = [];
            root.error = "Camera helper stopped";
            root.timeout.stop();
        }
    }

    property Timer restart: Timer {
        interval: 2000
        running: !root.helper.running && root.cameraController.length > 0
        onTriggered: root.helper.running = true
    }

    property Timer timeout: Timer {
        interval: 25000
        onTriggered: {
            root.error = "Camera did not answer in time";
            root.helper.running = false;
        }
    }
}
